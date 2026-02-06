from __future__ import annotations

from collections import Counter
from datetime import datetime
import logging
import re
import zlib
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from tqdm import tqdm

from app.core.models import User
from app.domain.collector.gitlab import GitLabClient
from app.domain.collector.filters import CommitContext, DiffContext, FilterProcessor
from app.domain.collector.utils import build_moved_files_index, commit_exists
from app.domain.processor.filters import filter_lines

logger = logging.getLogger(__name__)


def _get_or_create_user(
    session: Session,
    author_email: str | None,
    author_name: str | None,
) -> User:
    email = (author_email or "").strip().lower()
    name = (author_name or "").strip() or email
    user_key_source = email or name or "unknown"
    gitlab_user_id = zlib.adler32(user_key_source.encode("utf-8"))

    stmt = select(User).where(User.gitlab_user_id == gitlab_user_id)
    user = session.execute(stmt).scalars().first()
    if user:
        return user

    username = email.split("@", 1)[0] if email else name
    user = User(
        gitlab_user_id=gitlab_user_id,
        username=username or "unknown",
        name=name or None,
        email=email or None,
    )
    session.add(user)
    session.flush()
    return user


def _extract_added_lines(ext: str | None, diff_text: str) -> list[str]:
    added_lines: list[str] = []
    for raw_line in diff_text.splitlines():
        if raw_line.startswith("+++ ") or raw_line.startswith("--- "):
            continue
        if raw_line.startswith("+"):
            added_lines.append(raw_line[1:])
    return filter_lines(ext, added_lines)


def _build_added_content(diff: dict[str, Any], added_lines: list[str]) -> str:
    if not added_lines:
        return ""
    old_path = diff.get("old_path") or diff.get("new_path") or ""
    new_path = diff.get("new_path") or diff.get("old_path") or ""
    lines = [f"--- a/{old_path}", f"+++ b/{new_path}"]
    lines.extend(f"+{line}" for line in added_lines)
    return "\n".join(lines)


def _count_added_lines(ext: str | None, diff_text: str) -> int:
    filtered_added = _extract_added_lines(ext, diff_text)

    def _normalize_whitespace(line: str) -> str:
        return re.sub(r"\s+", "", line)

    return sum(
        Counter(
            normalized
            for line in filtered_added
            if (normalized := _normalize_whitespace(line))
        ).values()
    )


def _is_revert_commit(commit) -> bool:
    title = (commit.title or "").strip()
    return title.lower().startswith("revert \"")


def _extract_reverted_sha_from_message(message: str | None) -> str | None:
    if not message:
        return None

    patterns = [
        r"This reverts commit ([0-9a-fA-F]{7,40})\b",
        r"This reverts ([0-9a-fA-F]{7,40})\b",
        r"Revert ([0-9a-fA-F]{7,40})\b",
    ]

    for pattern in patterns:
        match = re.search(pattern, message, re.IGNORECASE)
        if match:
            return match.group(1).lower()

    return None


class PreprocessingPass:
    """预处理阶段：识别被 revert 的 commits。"""

    @staticmethod
    def build(commits: list, session: Session) -> set[str]:
        reverted_shas: set[str] = set()

        for commit in commits:
            commit_sha = commit.id or commit.short_id
            if not commit_sha:
                continue
            if commit_exists(session, commit_sha):
                continue

            parents = commit.parent_ids or []
            if len(parents) > 1:
                continue

            if _is_revert_commit(commit):
                reverted_sha = _extract_reverted_sha_from_message(commit.message)
                if reverted_sha:
                    reverted_shas.add(reverted_sha)

        return reverted_shas


class CommitStatsBuilder:
    """Commit 统计构建器。"""

    def __init__(self, repo_id: int, session: Session, processor: FilterProcessor) -> None:
        self._repo_id = repo_id
        self._session = session
        self._processor = processor

    def build(self, commit, diff_items: list[dict]) -> dict[str, Any]:
        moved_new_paths, moved_old_paths = build_moved_files_index(diff_items)
        diff_ctx = DiffContext(moved_new_paths, moved_old_paths)

        additions = 0
        files_changed = 0

        # 收集新增内容用于 AI 匹配
        diff_parts: list[str] = []

        for diff in diff_items:
            new_path = diff.get("new_path") or diff.get("old_path") or ""
            ext = f".{new_path.rsplit('.', 1)[-1]}" if "." in new_path else None

            diff_text = diff.get("diff") or ""
            added = _count_added_lines(ext, diff_text)
            diff_ctx.set_stats(added, 0)

            if self._processor.should_skip_diff(diff, diff_ctx):
                continue

            if added:
                files_changed += 1
                additions += added

            added_lines = _extract_added_lines(ext, diff_text)
            added_content = _build_added_content(diff, added_lines)
            if added_content:
                diff_parts.append(added_content)

        authored_date_raw = commit.authored_date or commit.committed_date or commit.created_at
        committed_at = (
            datetime.fromisoformat(authored_date_raw.replace("Z", "+00:00"))
            if authored_date_raw
            else datetime.utcnow()
        )

        user = _get_or_create_user(
            self._session,
            commit.author_email,
            commit.author_name,
        )

        commit_sha = commit.id or commit.short_id
        return {
            "repo_id": self._repo_id,
            "user_id": user.id,
            "commit_sha": commit_sha,
            "committed_at": committed_at,
            "additions": additions,
            "files_changed": files_changed,
            "message": commit.message,
            "diff": "\n".join(diff_parts),  # 保留新增内容用于 AI 匹配
        }


def collect_commits(
    project_id: int,
    repo_id: int,
    since: str | None,
    branch: str,
    client: GitLabClient,
    session: Session,
) -> list[dict[str, Any]]:
    stats: list[dict[str, Any]] = []
    commits = list(client.list_commits(project_id, since, ref_name=branch))

    reverted_shas = PreprocessingPass.build(commits, session)
    processor = FilterProcessor()
    commit_ctx = CommitContext(repo_id, session, reverted_shas)
    stats_builder = CommitStatsBuilder(repo_id, session, processor)

    for commit in tqdm(commits, desc=f"Project {project_id}", unit="commit"):
        if processor.should_skip_commit(commit, commit_ctx):
            continue

        commit_sha = commit.id or commit.short_id
        diff_items = client.get_commit_diff(project_id, commit_sha)
        stats.append(stats_builder.build(commit, diff_items))

    return stats


def collect_commits_for_branches(
    project_id: int,
    repo_id: int,
    since_by_branch: dict[str, str | None],
    branches: list[str],
    client: GitLabClient,
    session: Session,
) -> dict[str, list[dict[str, Any]]]:
    stats_by_branch: dict[str, list[dict[str, Any]]] = {}
    for branch in branches:
        stats_by_branch[branch] = collect_commits(
            project_id,
            repo_id,
            since_by_branch.get(branch),
            branch,
            client,
            session,
        )
    return stats_by_branch


def collect_commits_by_shas(
    project_id: int,
    repo_id: int,
    branch: str,
    commit_shas: list[str],
    client: GitLabClient,
    session: Session,
) -> list[dict[str, Any]]:
    stats: list[dict[str, Any]] = []
    _ = branch
    commits = []
    input_count = len(commit_shas)
    fetched_count = 0
    skipped_by_filter = 0
    processed_count = 0
    for sha in commit_shas:
        commit = client.get_commit(project_id, sha)
        if commit:
            commits.append(commit)
            fetched_count += 1

    reverted_shas = PreprocessingPass.build(commits, session)
    processor = FilterProcessor()
    commit_ctx = CommitContext(repo_id, session, reverted_shas)
    stats_builder = CommitStatsBuilder(repo_id, session, processor)

    for commit in commits:
        if processor.should_skip_commit(commit, commit_ctx):
            skipped_by_filter += 1
            continue

        commit_sha = commit.id or commit.short_id
        diff_items = client.get_commit_diff(project_id, commit_sha)
        stats.append(stats_builder.build(commit, diff_items))
        processed_count += 1

    logger.info(
        "collect_commits_by_shas finished input=%s fetched=%s processed=%s skipped=%s repo_id=%s project_id=%s",
        input_count,
        fetched_count,
        processed_count,
        skipped_by_filter,
        repo_id,
        project_id,
    )

    return stats


def merge_branch_stats(
    stats_by_branch: dict[str, list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()

    for branch_stats in stats_by_branch.values():
        for item in branch_stats:
            commit_sha = item.get("commit_sha")
            if not commit_sha or commit_sha in seen:
                continue
            seen.add(commit_sha)
            merged.append(item)

    return merged


def _commit_exists(session: Session, commit_sha: str) -> bool:
    return commit_exists(session, commit_sha)
