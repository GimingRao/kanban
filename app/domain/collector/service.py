from __future__ import annotations

import os
from collections import Counter
from datetime import datetime
import re
import zlib
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from tqdm import tqdm

from app.core.models import CommitStat, User
from app.domain.collector.gitlab import GitLabClient
from app.domain.processor.filters import filter_lines, is_file_excluded


def _get_or_create_user(
    session: Session,
    repo_id: int,
    author_email: str | None,
    author_name: str | None,
) -> User:
    email = (author_email or "").strip().lower()
    name = (author_name or "").strip() or email
    user_key_source = email or name or "unknown"
    gitlab_user_id = zlib.adler32(user_key_source.encode("utf-8"))

    stmt = select(User).where(
        User.repo_id == repo_id,
        User.gitlab_user_id == gitlab_user_id,
    )
    user = session.execute(stmt).scalars().first()
    if user:
        return user

    username = email.split("@", 1)[0] if email else name
    user = User(
        repo_id=repo_id,
        gitlab_user_id=gitlab_user_id,
        username=username or "unknown",
        name=name or None,
        email=email or None,
    )
    session.add(user)
    session.flush()
    return user


def _commit_exists(session: Session, commit_sha: str) -> bool:
    stmt = select(CommitStat.id).where(CommitStat.commit_sha == commit_sha)
    return session.execute(stmt).first() is not None


def _count_diff_lines(ext: str | None, diff_text: str) -> tuple[int, int]:
    added_lines: list[str] = []
    deleted_lines: list[str] = []

    for raw_line in diff_text.splitlines():
        if raw_line.startswith("+++ ") or raw_line.startswith("--- "):
            continue
        if raw_line.startswith("+"):
            added_lines.append(raw_line[1:])
        elif raw_line.startswith("-"):
            deleted_lines.append(raw_line[1:])

    filtered_added = filter_lines(ext, added_lines)
    filtered_deleted = filter_lines(ext, deleted_lines)

    def _normalize_whitespace(line: str) -> str:
        # Collapse all whitespace differences so that whitespace-only
        # changes (e.g., indentation/spacing) are not counted as edits.
        return re.sub(r"\s+", "", line)

    added_counter = Counter(
        normalized
        for line in filtered_added
        if (normalized := _normalize_whitespace(line))
    )
    deleted_counter = Counter(
        normalized
        for line in filtered_deleted
        if (normalized := _normalize_whitespace(line))
    )

    common = added_counter & deleted_counter
    remaining_added = added_counter - common
    remaining_deleted = deleted_counter - common
    return sum(remaining_added.values()), sum(remaining_deleted.values())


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


def collect_commits(
    project_id: int,
    repo_id: int,
    since: str | None,
    branch: str,
    client: GitLabClient,
    session: Session,
) -> list[dict[str, Any]]:
    stats: list[dict[str, Any]] = []
    commits = client.list_commits(project_id, since, ref_name=branch)

    reverted_shas: set[str] = set()

    for commit in tqdm(commits, desc=f"Project {project_id}", unit="commit"):
        commit_sha = commit.id or commit.short_id
        if not commit_sha:
            continue
        if _commit_exists(session, commit_sha):
            continue

        parents = commit.parent_ids or []
        if len(parents) > 1:
            continue

        if _is_revert_commit(commit):
            reverted_sha = _extract_reverted_sha_from_message(commit.message)
            if reverted_sha:
                reverted_shas.add(reverted_sha)

    for commit in tqdm(commits, desc=f"Project {project_id}", unit="commit"):
        commit_sha = commit.id or commit.short_id
        if not commit_sha:
            continue
        if _commit_exists(session, commit_sha):
            continue

        parents = commit.parent_ids or []
        if len(parents) > 1:
            continue

        if commit_sha in reverted_shas:
            continue

        diff_items = client.get_commit_diff(project_id, commit_sha)

        # 检查同 commit 中是否有同名文件的新增和删除（文件移动）
        deleted_filenames = {
            os.path.basename(diff.get("old_path") or ""): diff.get("old_path")
            for diff in diff_items
            if diff.get("deleted_file") and not diff.get("renamed_file")
        }
        # 找出新增文件中，文件名与删除文件相同的
        moved_new_paths = {
            diff.get("new_path") for diff in diff_items
            if diff.get("new_file") and os.path.basename(
                diff.get("new_path") or ""
            ) in deleted_filenames
        }
        # 找出对应的删除文件路径
        moved_old_paths = set(deleted_filenames.values()) & {
            diff.get("old_path") for diff in diff_items
            if diff.get("new_file") and os.path.basename(
                diff.get("new_path") or ""
            ) in deleted_filenames
        }

        additions = 0
        deletions = 0
        files_changed = 0

        for diff in diff_items:
            # 跳过已识别为文件移动的新增文件
            new_path = diff.get("new_path") or ""
            if new_path in moved_new_paths:
                continue
            # 跳过已识别为文件移动的删除文件
            old_path = diff.get("old_path") or ""
            if old_path in moved_old_paths:
                continue
            if diff.get("renamed_file") and not diff.get("diff"):
                continue

            new_path = diff.get("new_path") or diff.get("old_path") or ""
            ext = f".{new_path.rsplit('.', 1)[-1]}" if "." in new_path else None
            if is_file_excluded(ext):
                continue

            diff_text = diff.get("diff") or ""
            added, deleted = _count_diff_lines(ext, diff_text)
            if added == 0 and deleted == 0 and diff.get("renamed_file"):
                continue

            if added or deleted:
                files_changed += 1
                additions += added
                deletions += deleted

        authored_date_raw = commit.authored_date or commit.committed_date or commit.created_at
        committed_at = (
            datetime.fromisoformat(authored_date_raw.replace("Z", "+00:00"))
            if authored_date_raw
            else datetime.utcnow()
        )

        user = _get_or_create_user(
            session,
            repo_id,
            commit.author_email,
            commit.author_name,
        )

        stats.append(
            {
                "repo_id": repo_id,
                "user_id": user.id,
                "commit_sha": commit_sha,
                "committed_at": committed_at,
                "additions": additions,
                "deletions": deletions,
                "files_changed": files_changed,
                "message": commit.message,
            }
        )

    return stats
