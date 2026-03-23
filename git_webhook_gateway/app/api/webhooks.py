from __future__ import annotations

import logging

from fastapi import APIRouter, Header, HTTPException, Request, status

from git_webhook_gateway.app.core.config import GatewaySettings
from git_webhook_gateway.app.services.delivery import KafkaDeliveryError, KafkaEventProducer
from git_webhook_gateway.app.services.event_builder import (
    build_commit_events,
    build_commit_url,
    extract_push_context,
    filter_existing_commit_shas,
    resolve_commit_shas,
)
from git_webhook_gateway.app.services.gitlab_client import GitLabService
from git_webhook_gateway.app.services.main_service_client import MainServiceClient, MainServiceError
from git_webhook_gateway.app.utils import Normalizer

logger = logging.getLogger(__name__)


def build_router(settings: GatewaySettings) -> APIRouter:
    """根据配置构建 GitLab Webhook 路由。"""
    router = APIRouter(prefix="/webhooks/gitlab", tags=["gitlab-webhook-gateway"])
    repo_by_url = {(Normalizer.repo_url(item.web_url) or ""): item for item in settings.repos}
    producer = KafkaEventProducer(settings.kafka)
    main_service_client = MainServiceClient(settings.main_service)

    @router.post("/push", status_code=status.HTTP_202_ACCEPTED)
    async def receive_push(
        request: Request,
        x_gitlab_event: str = Header(default="", alias="X-Gitlab-Event"),
        x_gitlab_token: str = Header(default="", alias="X-Gitlab-Token"),
    ) -> dict[str, int]:
        """接收 GitLab Push Hook，并按 commit 单条投递到共享 Kafka Topic。"""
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
            return {"received": 0, "queued": 0, "skipped": 0}

        # 先用主服务的 exists 接口做批量查重，避免重复拉取 diff 和重复入库。
        commit_urls = [build_commit_url(repo_settings.web_url, commit_sha) for commit_sha in commit_shas]
        existing_commit_urls: set[str] = set()
        try:
            existing_commit_urls = main_service_client.check_existing_commit_urls(commit_urls)
        except MainServiceError:
            logger.warning(
                "Main service exists api is unavailable, continue without pre-dedup repo=%s delivery_id=%s",
                repo_settings.key,
                context.delivery_id,
            )

        filtered_commit_shas = filter_existing_commit_shas(
            repo_url=repo_settings.web_url,
            commit_shas=commit_shas,
            existing_commit_urls=existing_commit_urls,
        )
        if not filtered_commit_shas:
            return {"received": len(commit_shas), "queued": 0, "skipped": len(commit_shas)}

        events = build_commit_events(
            repo_key=repo_settings.key,
            repo_url=repo_settings.web_url,
            delivery_id=context.delivery_id,
            commit_shas=filtered_commit_shas,
            gitlab_service=gitlab_service,
        )
        if not events:
            return {"received": len(commit_shas), "queued": 0, "skipped": len(commit_shas)}

        try:
            result = producer.publish_commit_events(events)
        except KafkaDeliveryError as exc:
            raise HTTPException(
                status_code=503,
                detail="Kafka delivery is unavailable",
            ) from exc

        return {
            "received": len(commit_shas),
            "queued": result["queued"],
            "skipped": max(len(commit_shas) - result["queued"], 0),
        }

    return router
