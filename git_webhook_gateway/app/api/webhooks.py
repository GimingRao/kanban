from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, Request, status

from git_webhook_gateway.app.core.config import GatewaySettings
from git_webhook_gateway.app.schemas import CommitEventBatch
from git_webhook_gateway.app.services.delivery import DownstreamClient
from git_webhook_gateway.app.services.event_builder import (
    build_commit_events,
    build_commit_url,
    extract_push_context,
    filter_existing_commit_shas,
    resolve_commit_shas,
)
from git_webhook_gateway.app.services.gitlab_client import GitLabService
from git_webhook_gateway.app.utils import Normalizer

router = APIRouter(prefix="/webhooks/gitlab", tags=["gitlab-webhook-gateway"])


def build_router(settings: GatewaySettings) -> APIRouter:
    """根据配置构建路由。"""
    repo_by_url = {(Normalizer.repo_url(item.web_url) or ""): item for item in settings.repos}
    downstream = DownstreamClient(
        base_url=settings.downstream.base_url,
        ingest_path=settings.downstream.ingest_path,
        exists_path=settings.downstream.exists_path,
        auth_token=settings.downstream.auth_token,
        timeout_seconds=settings.downstream.timeout_seconds,
    )

    @router.post("/push", status_code=status.HTTP_202_ACCEPTED)
    async def receive_push(
        request: Request,
        x_gitlab_event: str = Header(default="", alias="X-Gitlab-Event"),
        x_gitlab_token: str = Header(default="", alias="X-Gitlab-Token"),
    ) -> dict[str, object]:
        """接收 GitLab Push Hook 并转发标准事件。"""
        if x_gitlab_event != "Push Hook":
            raise HTTPException(status_code=400, detail="Only Push Hook is supported")
        if x_gitlab_token != settings.gitlab.webhook_token:
            raise HTTPException(status_code=401, detail="Invalid webhook token")

        payload = await request.json()
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="Invalid webhook payload")

        headers = {key: value for key, value in request.headers.items()}
        context = extract_push_context(headers, payload)
        repo_settings = repo_by_url.get(Normalizer.repo_url(context.project_web_url) or "")
        if repo_settings is None:
            raise HTTPException(status_code=404, detail="Repo not configured")

        gitlab_service = GitLabService(repo_web_url=repo_settings.web_url, token=repo_settings.token)
        commit_shas = resolve_commit_shas(context, gitlab_service)
        if not commit_shas:
            return {"received": 0, "processed": 0, "duplicates": 0, "failed": 0}

        # 先让主服务按 commit_url 做一次批量查重，避免重复拉取 diff 和重复入库。
        candidate_commit_urls = [build_commit_url(repo_settings.web_url, commit_sha) for commit_sha in commit_shas]
        existing_commit_urls = downstream.get_existing_commit_urls(candidate_commit_urls)
        commit_shas = filter_existing_commit_shas(
            repo_url=repo_settings.web_url,
            commit_shas=commit_shas,
            existing_commit_urls=existing_commit_urls,
        )
        if not commit_shas:
            return {"received": 0, "processed": 0, "duplicates": len(candidate_commit_urls), "failed": 0}

        events = build_commit_events(
            repo_key=repo_settings.key,
            repo_url=repo_settings.web_url,
            delivery_id=context.delivery_id,
            commit_shas=commit_shas,
            gitlab_service=gitlab_service,
        )
        if not events:
            return {"received": 0, "processed": 0, "duplicates": len(candidate_commit_urls), "failed": 0}
        result = downstream.send(CommitEventBatch(events=events))
        return result

    return router
