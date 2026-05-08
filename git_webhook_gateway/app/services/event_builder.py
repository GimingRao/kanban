from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from uuid import uuid4

from git_webhook_gateway.app.schemas import CommitAuthorEvent, CommitDiffEvent, CommitEvent, CommitInfoEvent, GitLabPushContext, RepoEvent
from git_webhook_gateway.app.services.gitlab_client import GitLabService
from git_webhook_gateway.app.services.path_filter import should_ignore_path
from git_webhook_gateway.app.utils import Normalizer

_MESSAGE_SKIP_KEYWORDS = ("Merge", "merge", "合并", "cherry pick", "cherry-pick", "skip_ai_ratio")


def _is_zero_sha(sha: str | None) -> bool:
    """判断 SHA 是否为 GitLab 使用的全 0 占位值。"""
    return bool(sha) and set(sha) == {"0"}


def extract_push_context(headers: dict[str, str], payload: dict[str, object]) -> GitLabPushContext:
    """从 GitLab Push Hook 中提取标准上下文。"""
    project = payload.get("project") or {}
    commits = payload.get("commits") or []
    project_web_url = Normalizer.optional_string((project or {}).get("web_url")) or ""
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
    # 删除分支场景：after 为全 0，没有可处理提交。
    if _is_zero_sha(context.after):
        return []
    # 新分支首次推送场景：before 为全 0，compare API 会返回 404。
    if _is_zero_sha(context.before):
        return commit_shas

    compared_shas = gitlab_service.list_compare_commit_shas(context.before, context.after)
    return compared_shas or commit_shas


def _is_merge_commit(commit: object) -> bool:
    """判断当前提交是否为 merge commit。"""
    parent_ids = getattr(commit, "parent_ids", None) or []
    return len(parent_ids) > 1


def _should_skip_commit_by_message(commit: object) -> bool:
    """根据提交信息中的关键字判断是否应直接忽略该提交。"""
    message = Normalizer.optional_string(getattr(commit, "message", None))
    if not message:
        return False
    normalized_message = message.casefold()
    return any(keyword in normalized_message for keyword in _MESSAGE_SKIP_KEYWORDS)


def build_commit_url(repo_url: str, commit_sha: str) -> str:
    """根据仓库地址和 commit SHA 生成主服务侧使用的 commit URL。"""
    normalized_repo_url = Normalizer.repo_url(repo_url) or ""
    return f"{normalized_repo_url}/-/commit/{commit_sha}"


def filter_existing_commit_shas(
    *,
    repo_url: str,
    commit_shas: Iterable[str],
    existing_commit_urls: set[str],
) -> list[str]:
    """根据主服务返回的已存在 commit_url 过滤掉重复提交。"""
    filtered_commit_shas: list[str] = []
    for commit_sha in commit_shas:
        commit_url = build_commit_url(repo_url, commit_sha)
        if commit_url in existing_commit_urls:
            continue
        filtered_commit_shas.append(commit_sha)
    return filtered_commit_shas


def build_commit_events(
    *,
    repo_key: str,
    repo_url: str,
    project_name: str | None,
    delivery_id: str,
    commit_shas: Iterable[str],
    gitlab_service: GitLabService,
    global_ignore_patterns: Iterable[str] | None = None,
    repo_ignore_patterns: Iterable[str] | None = None,
) -> list[CommitEvent]:
    """拉取 commit 详情和 diff，构造成标准事件。"""
    events: list[CommitEvent] = []
    for commit_sha in commit_shas:
        commit = gitlab_service.get_commit(commit_sha)
        # merge commit 不下发到中心，避免把合并提交当成普通代码提交统计。
        if _is_merge_commit(commit):
            continue
        # 含 merge/cherry-pick 等关键字的提交信息也直接忽略，避免误计入普通代码提交。
        if _should_skip_commit_by_message(commit):
            continue
        diff_items = gitlab_service.get_commit_diff(commit_sha)
        # 空 diff 提交直接跳过，避免触发 CommitEvent 对 diffs 的非空校验导致 500。
        commit_diffs = _build_filtered_commit_diffs(
            diff_items,
            global_ignore_patterns=global_ignore_patterns,
            repo_ignore_patterns=repo_ignore_patterns,
        )
        if not commit_diffs:
            continue

        committed_at = _parse_datetime(
            getattr(commit, "authored_date", None)
            or getattr(commit, "committed_date", None)
            or getattr(commit, "created_at", None)
        )
        commit_url = str(getattr(commit, "web_url", "") or build_commit_url(repo_url, commit_sha))
        events.append(
            CommitEvent(
                event_id=f"{delivery_id}:{len(events) + 1}",
                repo=RepoEvent(key=repo_key, url=repo_url, project_name=project_name),
                commit=CommitInfoEvent(url=commit_url, message=getattr(commit, "message", None), committed_at=committed_at),
                author=CommitAuthorEvent(name=getattr(commit, "author_name", None), email=getattr(commit, "author_email", None)),
                diffs=commit_diffs,
            )
        )
    return events


def _build_filtered_commit_diffs(
    diff_items: Iterable[dict[str, object]],
    *,
    global_ignore_patterns: Iterable[str] | None = None,
    repo_ignore_patterns: Iterable[str] | None = None,
) -> list[CommitDiffEvent]:
    """按忽略规则过滤 diff 文件，避免把不需要的内容投递给主服务。"""
    commit_diffs: list[CommitDiffEvent] = []
    for item in diff_items:
        file_path = str(item.get("new_path") or item.get("old_path") or "")
        if not file_path:
            continue
        normalized_path = Normalizer.file_path(file_path)
        if should_ignore_path(
            normalized_path,
            global_patterns=global_ignore_patterns,
            repo_patterns=repo_ignore_patterns,
        ):
            continue
        commit_diffs.append(
            CommitDiffEvent(
                file_path=normalized_path,
                old_path=item.get("old_path"),
                new_path=item.get("new_path"),
                diff=str(item.get("diff") or ""),
            )
        )
    return commit_diffs


def _parse_datetime(value: str | None) -> datetime:
    """解析 GitLab 返回的时间字符串。"""
    if not value:
        return datetime.utcnow()
    return datetime.fromisoformat(value.replace("Z", "+00:00"))
