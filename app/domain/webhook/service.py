from __future__ import annotations

import logging
import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from threading import Lock
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import RepoConfig, get_settings
from app.core.models import JobState, Repo
from app.domain.collector.gitlab import GitLabClient
from app.domain.collector.service import collect_commits_by_shas
from app.domain.processor.service import process_commit_stats

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WebhookOutcome:
    status_code: int
    status: str
    message: str
    processed_commits: int = 0


class _InMemoryIdempotencyStore:
    def __init__(self, ttl_minutes: int = 60) -> None:
        self._ttl = timedelta(minutes=ttl_minutes)
        self._data: dict[str, datetime] = {}
        self._lock = Lock()

    def seen_or_add(self, key: str) -> bool:
        now = datetime.utcnow()
        with self._lock:
            self._gc(now)
            if key in self._data:
                return True
            self._data[key] = now
            return False

    def _gc(self, now: datetime) -> None:
        expired = [k for k, ts in self._data.items() if now - ts > self._ttl]
        for key in expired:
            self._data.pop(key, None)


_IDEMPOTENCY = _InMemoryIdempotencyStore()


def _normalize_web_url(web_url: str) -> str:
    return (web_url or "").strip().rstrip("/").removesuffix(".git")


def _extract_branch(ref: str) -> str:
    prefix = "refs/heads/"
    value = (ref or "").strip()
    if value.startswith(prefix):
        return value[len(prefix):]
    return value.rsplit("/", 1)[-1]


def _find_repo_config_by_url(repo_web_url: str) -> RepoConfig | None:
    normalized = _normalize_web_url(repo_web_url)
    settings = get_settings()
    for repo in settings.repos:
        if _normalize_web_url(repo.web_url) == normalized:
            return repo
    return None


def _get_or_create_repo(session: Session, repo_config: RepoConfig) -> Repo:
    stmt = select(Repo).where(Repo.repo_key == repo_config.name)
    repo = session.execute(stmt).scalars().first()
    if repo:
        if repo.web_url != repo_config.web_url:
            repo.web_url = repo_config.web_url
        return repo

    repo = Repo(
        repo_key=repo_config.name,
        name=repo_config.name,
        web_url=repo_config.web_url,
    )
    session.add(repo)
    session.flush()
    return repo


def _get_or_create_state(session: Session, repo_id: int, branch: str) -> JobState:
    stmt = select(JobState).where(
        JobState.repo_id == repo_id,
        JobState.branch == branch,
    )
    state = session.execute(stmt).scalars().first()
    if state:
        return state

    state = JobState(repo_id=repo_id, branch=branch)
    session.add(state)
    session.flush()
    return state


def _extract_idempotency_key(headers: dict[str, str], payload: dict[str, Any]) -> str | None:
    key = headers.get("idempotency-key")
    if key:
        return key.strip()
    event_uuid = headers.get("x-gitlab-event-uuid")
    if event_uuid:
        return event_uuid.strip()
    # Compatibility fallback: some GitLab deployments do not send
    # Idempotency-Key/X-Gitlab-Event-UUID. Use a deterministic payload hash.
    webhook_uuid = headers.get("x-gitlab-webhook-uuid")
    if webhook_uuid:
        return webhook_uuid.strip()
    request_id = headers.get("x-request-id")
    if request_id:
        return request_id.strip()

    project = payload.get("project") if isinstance(payload, dict) else {}
    project_web_url = (project or {}).get("web_url") or ""
    ref = payload.get("ref") or ""
    before = payload.get("before") or ""
    after = payload.get("after") or ""
    total_commits_count = payload.get("total_commits_count") or 0
    commits = payload.get("commits") or []
    commit_ids: list[str] = []
    for item in commits:
        if not isinstance(item, dict):
            continue
        sha = (item.get("id") or "").strip()
        if sha:
            commit_ids.append(sha)

    material = "|".join(
        [
            str(project_web_url),
            str(ref),
            str(before),
            str(after),
            str(total_commits_count),
            ",".join(commit_ids),
        ]
    )
    if not material.replace("|", "").strip():
        return None
    return "payload-sha256:" + hashlib.sha256(material.encode("utf-8")).hexdigest()


def _validate_payload(payload: dict[str, Any]) -> str | None:
    required_top_level = ["object_kind", "ref", "before", "after", "commits", "total_commits_count"]
    for field in required_top_level:
        if field not in payload:
            return f"missing field: {field}"

    project = payload.get("project")
    if not isinstance(project, dict):
        return "missing field: project"
    if not project.get("web_url"):
        return "missing field: project.web_url"
    if not isinstance(payload.get("commits"), list):
        return "field commits must be an array"
    return None


def _extract_commit_shas(payload: dict[str, Any]) -> list[str]:
    commits = payload.get("commits") or []
    shas: list[str] = []
    seen: set[str] = set()
    for item in commits:
        if not isinstance(item, dict):
            continue
        sha = (item.get("id") or "").strip()
        if not sha or sha in seen:
            continue
        seen.add(sha)
        shas.append(sha)
    return shas


def _enrich_commit_shas_when_truncated(
    client: GitLabClient,
    project_id: int,
    before_sha: str,
    after_sha: str,
    current_shas: list[str],
    total_commits_count: int,
) -> list[str]:
    """当 GitLab webhook 的 commits 数据被截断时，补充完整的 commit SHA 列表。

    GitLab Push webhook 在提交数量较多时，payload 中的 commits 数组会被截断。
    此方法通过调用 GitLab Compare API 获取两个 ref 间的完整 commit 列表。

    Args:
        client: GitLab API 客户端
        project_id: GitLab 项目 ID
        before_sha: 推送前的 commit SHA
        after_sha: 推送后的 commit SHA
        current_shas: webhook payload 中已包含的 commit SHA 列表
        total_commits_count: webhook 报告的总提交数量

    Returns:
        完整的、去重后的 commit SHA 列表
    """
    # 删除分支事件或缺少有效 ref 时，不调用 compare API
    if not before_sha or not after_sha or after_sha == "0" * len(after_sha):
        return current_shas

    need_backfill = total_commits_count > len(current_shas) or not current_shas
    if not need_backfill:
        return current_shas

    compare_shas = client.list_compare_commit_shas(project_id, before_sha, after_sha)
    merged: list[str] = []
    seen: set[str] = set()
    for sha in [*current_shas, *compare_shas]:
        if not sha or sha in seen:
            continue
        seen.add(sha)
        merged.append(sha)

    if not merged and after_sha and after_sha != "0" * len(after_sha):
        merged.append(after_sha)
    return merged


def process_gitlab_push_webhook(
    *,
    headers: dict[str, str],
    payload: dict[str, Any],
    session: Session,
) -> WebhookOutcome:
    settings = get_settings()

    event_header = (headers.get("x-gitlab-event") or "").strip().lower()
    if event_header != "push hook":
        logger.info("webhook rejected invalid event header=%s", event_header)
        return WebhookOutcome(400, "bad_request", "invalid X-Gitlab-Event")

    token = (headers.get("x-gitlab-token") or "").strip()
    if not token:
        logger.info("webhook rejected missing token")
        return WebhookOutcome(401, "unauthorized", "missing X-Gitlab-Token")
    if token != settings.gitlab.webhook_token:
        logger.info("webhook rejected invalid token")
        return WebhookOutcome(403, "forbidden", "invalid webhook token")

    idem_key = _extract_idempotency_key(headers, payload)
    if not idem_key:
        logger.info("webhook rejected unable to build idempotency key")
        return WebhookOutcome(400, "bad_request", "unable to build idempotency key")
    if _IDEMPOTENCY.seen_or_add(idem_key):
        logger.info(
            "gitlab_push_webhook duplicate event",
            extra={"idempotency_key": idem_key},
        )
        return WebhookOutcome(200, "duplicate", "duplicate webhook event")

    payload_error = _validate_payload(payload)
    if payload_error:
        logger.info("webhook rejected bad payload error=%s", payload_error)
        return WebhookOutcome(400, "bad_request", payload_error)

    object_kind = (payload.get("object_kind") or "").strip().lower()
    if object_kind != "push":
        logger.info("webhook ignored object_kind=%s", object_kind)
        return WebhookOutcome(202, "ignored", "object_kind is not push")

    project = payload["project"]
    repo_web_url = project["web_url"]
    branch = _extract_branch(payload["ref"])
    before_sha = str(payload["before"] or "")
    after_sha = str(payload["after"] or "")
    total_commits_count = int(payload.get("total_commits_count") or 0)

    # 删除分支事件：after 全 0，无需采集
    _zero_sha = "0" * len(after_sha) if after_sha else ""
    if after_sha == _zero_sha:
        logger.info(
            "gitlab_push_webhook ignored branch deleted event",
            extra={"repo_web_url": repo_web_url, "branch": branch, "idempotency_key": idem_key},
        )
        return WebhookOutcome(202, "ignored", "branch deleted, nothing to collect")

    repo_config = _find_repo_config_by_url(repo_web_url)
    if repo_config is None:
        logger.info(
            "gitlab_push_webhook ignored unknown repo",
            extra={"repo_web_url": repo_web_url, "branch": branch, "idempotency_key": idem_key},
        )
        return WebhookOutcome(202, "ignored", "repo is not configured")

    blacklisted = repo_config.blacklisted_branches or []
    if branch in blacklisted:
        logger.info(
            "gitlab_push_webhook ignored blacklisted branch",
            extra={
                "repo_web_url": repo_web_url,
                "branch": branch,
                "blacklisted_branches": ",".join(blacklisted),
                "idempotency_key": idem_key,
            },
        )
        return WebhookOutcome(202, "ignored", "branch is blacklisted")

    logger.info(
        "gitlab_push_webhook accepted repo=%s branch=%s commits_in_payload=%s total_commits_count=%s",
        repo_config.name,
        branch,
        len(payload.get("commits") or []),
        total_commits_count,
    )

    client = GitLabClient(settings.gitlab.token, settings.gitlab.base_url)
    project_id = client.get_project_id(repo_web_url)

    commit_shas = _extract_commit_shas(payload)
    commit_shas = _enrich_commit_shas_when_truncated(
        client=client,
        project_id=project_id,
        before_sha=before_sha,
        after_sha=after_sha,
        current_shas=commit_shas,
        total_commits_count=total_commits_count,
    )
    logger.info("gitlab_push_webhook commit_shas count=%s", len(commit_shas))
    if not commit_shas:
        return WebhookOutcome(202, "ignored", "no commits to process")

    repo = _get_or_create_repo(session, repo_config)
    stats = collect_commits_by_shas(
        project_id=project_id,
        repo_id=repo.id,
        branch=branch,
        commit_shas=commit_shas,
        client=client,
        session=session,
    )
    process_commit_stats(session, stats)

    if stats:
        latest_item = max(stats, key=lambda item: item["committed_at"])
        state = _get_or_create_state(session, repo.id, branch)
        state.last_commit_sha = latest_item["commit_sha"]
        state.last_commit_time = latest_item["committed_at"]
        state.updated_at = datetime.utcnow()

    session.commit()

    logger.info(
        "gitlab_push_webhook processed",
        extra={
            "idempotency_key": idem_key,
            "repo": repo.repo_key,
            "branch": branch,
            "total_commits_count": total_commits_count,
            "received_commits_count": len(payload.get("commits") or []),
            "processed_commits_count": len(stats),
            "processed_at": datetime.utcnow().isoformat(),
        },
    )
    return WebhookOutcome(
        200,
        "processed",
        "webhook processed",
        processed_commits=len(stats),
    )
