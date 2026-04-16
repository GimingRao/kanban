from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from fastapi import APIRouter, Header, HTTPException, Request, status

from git_webhook_gateway.app.core.config import GatewaySettings, RepoSettings
from git_webhook_gateway.app.core.error_archive import archive_webhook_error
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


@dataclass(frozen=True)
class MatchedRepoContext:
    """保存仓库匹配结果以及本次请求应使用的仓库标识。"""

    settings: RepoSettings
    repo_key: str
    repo_url: str


def _build_error_log_context(request: Request, payload: object | None = None) -> dict[str, object]:
    """构建 webhook 异常日志上下文，便于排查容器内外的请求问题。"""
    return {
        "path": str(request.url.path),
        "method": request.method,
        "client": request.client.host if request.client else "",
        "payload": payload,
    }


def _match_repo_context(project_web_url: str, repo_by_url: dict[str, RepoSettings], repos: list[RepoSettings]) -> MatchedRepoContext | None:
    """先按精确 URL 匹配仓库，未命中时再使用正则规则兜底。"""
    normalized_project_url = Normalizer.repo_url(project_web_url) or ""
    if not normalized_project_url:
        return None

    exact_repo = repo_by_url.get(normalized_project_url)
    if exact_repo is not None:
        return MatchedRepoContext(
            settings=exact_repo,
            repo_key=exact_repo.key,
            repo_url=Normalizer.repo_url(exact_repo.web_url) or exact_repo.web_url,
        )

    for repo in repos:
        pattern = Normalizer.optional_string(repo.web_url_pattern)
        if not pattern:
            continue
        if re.fullmatch(pattern, normalized_project_url):
            fallback_repo_key = Normalizer.repo_key_from_url(normalized_project_url)
            if not fallback_repo_key:
                continue
            return MatchedRepoContext(
                settings=repo,
                repo_key=fallback_repo_key,
                repo_url=normalized_project_url,
            )

    return None


def build_router() -> APIRouter:
    """根据运行时配置构建 GitLab Webhook 路由。"""
    router = APIRouter(prefix="/webhooks/gitlab", tags=["gitlab-webhook-gateway"])

    @router.post("/push", status_code=status.HTTP_202_ACCEPTED)
    async def receive_push(
        request: Request,
        x_gitlab_event: str = Header(default="", alias="X-Gitlab-Event"),
        x_gitlab_token: str = Header(default="", alias="X-Gitlab-Token"),
    ) -> dict[str, int]:
        """接收 GitLab Push Hook，并按 commit 单条投递到共享 Kafka Topic。"""
        payload: object | None = None

        try:
            settings: GatewaySettings = request.app.state.gateway_settings
            repo_by_url: dict[str, RepoSettings] = request.app.state.repo_by_url
            producer = KafkaEventProducer(settings.kafka)
            main_service_client = MainServiceClient(settings.main_service)

            if x_gitlab_event != "Push Hook":
                raise HTTPException(status_code=400, detail="Only Push Hook is supported")
            if x_gitlab_token != settings.gitlab.webhook_token:
                raise HTTPException(status_code=401, detail="Invalid webhook token")

            payload = await request.json()
            if not isinstance(payload, dict):
                raise HTTPException(status_code=400, detail="Invalid webhook payload")

            headers = {key: value for key, value in request.headers.items()}
            context = extract_push_context(headers, payload)
            matched_repo = _match_repo_context(context.project_web_url, repo_by_url, settings.repos)
            if matched_repo is None:
                raise HTTPException(status_code=404, detail="Repo not configured")

            repo_settings = matched_repo.settings
            gitlab_service = GitLabService(repo_web_url=matched_repo.repo_url, token=repo_settings.token)
            project_name: str | None = None
            try:
                project_name = gitlab_service.resolve_project_name()
            except Exception:
                logger.warning(
                    "Failed to resolve project name from GitLab, continue without project_name repo=%s delivery_id=%s",
                    matched_repo.repo_key,
                    context.delivery_id,
                    exc_info=True,
                )
            commit_shas = resolve_commit_shas(context, gitlab_service)
            if not commit_shas:
                return {"received": 0, "queued": 0, "skipped": 0}

            commit_urls = [build_commit_url(matched_repo.repo_url, commit_sha) for commit_sha in commit_shas]
            existing_commit_urls: set[str] = set()
            try:
                existing_commit_urls = main_service_client.check_existing_commit_urls(commit_urls)
            except MainServiceError:
                logger.warning(
                    "Main service exists api is unavailable, continue without pre-dedup repo=%s delivery_id=%s",
                    matched_repo.repo_key,
                    context.delivery_id,
                )

            filtered_commit_shas = filter_existing_commit_shas(
                repo_url=matched_repo.repo_url,
                commit_shas=commit_shas,
                existing_commit_urls=existing_commit_urls,
            )
            if not filtered_commit_shas:
                return {"received": len(commit_shas), "queued": 0, "skipped": len(commit_shas)}

            events = build_commit_events(
                repo_key=matched_repo.repo_key,
                repo_url=matched_repo.repo_url,
                project_name=project_name,
                delivery_id=context.delivery_id,
                commit_shas=filtered_commit_shas,
                gitlab_service=gitlab_service,
                global_ignore_patterns=settings.ignore,
                repo_ignore_patterns=repo_settings.ignore,
            )
            if not events:
                return {"received": len(commit_shas), "queued": 0, "skipped": len(commit_shas)}

            try:
                result = producer.publish_commit_events(events)
            except KafkaDeliveryError as exc:
                logger.exception(
                    "GitLab webhook Kafka delivery failed",
                    extra=_build_error_log_context(request, payload),
                )
                raise HTTPException(
                    status_code=503,
                    detail="Kafka delivery is unavailable",
                ) from exc

            return {
                "received": len(commit_shas),
                "queued": result["queued"],
                "skipped": max(len(commit_shas) - result["queued"], 0),
            }
        except HTTPException as exc:
            archive_webhook_error(
                request,
                error_type="http_exception",
                status_code=exc.status_code,
                detail=exc.detail,
                payload=payload,
            )
            logger.warning(
                "GitLab webhook request rejected status=%s detail=%s",
                exc.status_code,
                exc.detail,
                extra=_build_error_log_context(request, payload),
            )
            raise
        except Exception:
            archive_webhook_error(
                request,
                error_type="unexpected_exception",
                status_code=500,
                detail="Internal webhook processing error",
                payload=payload,
            )
            logger.exception(
                "GitLab webhook request failed unexpectedly",
                extra=_build_error_log_context(request, payload),
            )
            raise HTTPException(status_code=500, detail="Internal webhook processing error") from None

    return router
