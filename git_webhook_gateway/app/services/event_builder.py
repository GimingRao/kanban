from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from uuid import uuid4

from git_webhook_gateway.app.schemas import CommitAuthorEvent, CommitDiffEvent, CommitEvent, CommitInfoEvent, GitLabPushContext, RepoEvent
from git_webhook_gateway.app.services.gitlab_client import GitLabService


def extract_push_context(headers: dict[str, str], payload: dict[str, object]) -> GitLabPushContext:
    """从 GitLab Push Hook 中提取标准上下文。"""
    project = payload.get("project") or {}
    commits = payload.get("commits") or []
    project_web_url = str((project or {}).get("web_url") or "").strip()
    commit_shas = [str(item.get("id")) for item in commits if isinstance(item, dict) and item.get("id")]
    branch = str(payload.get("ref") or "").rsplit("/", 1)[-1] or None
    delivery_id = headers.get("X-Gitlab-Event-UUID") or headers.get("X-Gitlab-Webhook-UUID") or str(uuid4())
    return GitLabPushContext(
        event_name=str(headers.get("X-Gitlab-Event") or ""),
        delivery_id=delivery_id,
        project_web_url=project_web_url,
        before=str(payload.get("before") or "") or None,
        after=str(payload.get("after") or "") or None,
        branch=branch,
        commit_shas=commit_shas,
        total_commits_count=int(payload.get("total_commits_count") or len(commit_shas)),
    )


def resolve_commit_shas(context: GitLabPushContext, gitlab_service: GitLabService) -> list[str]:
    """解析本次 Push 需要投递的提交列表。"""
    commit_shas = list(context.commit_shas)
    needs_compare = not commit_shas or context.total_commits_count > len(commit_shas)
    if not needs_compare:
        return commit_shas
    if not context.before or not context.after:
        return commit_shas
    if set(context.after) == {"0"}:
        return []
    return gitlab_service.list_compare_commit_shas(context.before, context.after)


def build_commit_events(
    *,
    repo_name: str,
    repo_url: str,
    delivery_id: str,
    commit_shas: Iterable[str],
    gitlab_service: GitLabService,
) -> list[CommitEvent]:
    """拉取 commit 详情与 diff 并构造成标准事件。"""
    events: list[CommitEvent] = []
    for index, commit_sha in enumerate(commit_shas, start=1):
        commit = gitlab_service.get_commit(commit_sha)
        diff_items = gitlab_service.get_commit_diff(commit_sha)
        committed_at = _parse_datetime(
            getattr(commit, "authored_date", None)
            or getattr(commit, "committed_date", None)
            or getattr(commit, "created_at", None)
        )
        commit_url = str(getattr(commit, "web_url", "") or f"{repo_url.rstrip('/')}/-/commit/{commit_sha}")
        events.append(
            CommitEvent(
                event_id=f"{delivery_id}:{index}",
                repo=RepoEvent(name=repo_name, url=repo_url),
                commit=CommitInfoEvent(url=commit_url, message=getattr(commit, "message", None), committed_at=committed_at),
                author=CommitAuthorEvent(name=getattr(commit, "author_name", None), email=getattr(commit, "author_email", None)),
                diffs=[
                    CommitDiffEvent(
                        file_path=str(item.get("new_path") or item.get("old_path") or ""),
                        old_path=item.get("old_path"),
                        new_path=item.get("new_path"),
                        diff=str(item.get("diff") or ""),
                    )
                    for item in diff_items
                    if item.get("new_path") or item.get("old_path")
                ],
            )
        )
    return events


def _parse_datetime(value: str | None) -> datetime:
    """解析 GitLab 返回的时间字符串。"""
    if not value:
        return datetime.utcnow()
    return datetime.fromisoformat(value.replace("Z", "+00:00"))
