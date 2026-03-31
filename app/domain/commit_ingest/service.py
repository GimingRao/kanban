from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.domain.commit_ingest.diff_processing import (
    DiffContext,
    build_added_content,
    build_diff_patch_signature,
    build_effective_added_lines,
    build_moved_files_index,
    build_patch_fingerprint,
    count_normalized_added_lines,
    extract_added_lines,
    extract_deleted_lines,
    should_skip_diff,
)
from app.domain.processor.service import process_commit_stats
from app.domain.users import resolve_repo, resolve_user
from app.utils import normalize_datetime

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IngestResult:
    received: int
    processed: int
    duplicates: int
    failed: int


@dataclass(frozen=True)
class CommitDiffPayload:
    file_path: str
    old_path: str | None
    new_path: str | None
    diff: str


@dataclass(frozen=True)
class CommitEventPayload:
    event_id: str
    repo_key: str
    repo_url: str | None
    project_name: str | None
    commit_url: str
    message: str | None
    committed_at: datetime
    author_name: str | None
    author_email: str | None
    diffs: list[CommitDiffPayload]


def ingest_commit_events(session: Session, events: list[CommitEventPayload]) -> IngestResult:
    """接收标准化 commit 事件并写入当前统计链路。"""
    stats: list[dict[str, Any]] = []
    failed = 0

    for event in events:
        try:
            stat = _build_commit_stat_from_event(session, event)
        except Exception:
            logger.exception("failed to build commit stat from event_id=%s", event.event_id)
            failed += 1
            continue
        if stat is None:
            continue
        stats.append(stat)

    before_count = len(stats)
    process_commit_stats(session, stats)
    return IngestResult(
        received=len(events),
        processed=before_count,
        duplicates=max(len(events) - before_count - failed, 0),
        failed=failed,
    )


def _build_commit_stat_from_event(
    session: Session,
    event: CommitEventPayload,
) -> dict[str, Any] | None:
    """将标准化 commit 事件转换为内部统计对象。"""
    repo = resolve_repo(
        session,
        repo_key=event.repo_key,
        repo_url=event.repo_url,
        project_name=event.project_name,
    )
    if repo is None:
        logger.warning("skip commit event with empty repo_key event_id=%s", event.event_id)
        return None

    user = resolve_user(
        session,
        git_name=event.author_name,
        email=event.author_email,
    )

    diff_items = [
        {
            "old_path": diff.old_path or diff.file_path,
            "new_path": diff.new_path or diff.file_path,
            "diff": diff.diff,
            "renamed_file": bool(
                diff.old_path
                and diff.new_path
                and diff.old_path != diff.new_path
                and not (diff.diff or "").strip()
            ),
        }
        for diff in event.diffs
    ]

    moved_new_paths, moved_old_paths = build_moved_files_index(diff_items)
    diff_ctx = DiffContext(moved_new_paths, moved_old_paths)

    additions = 0
    files_changed = 0
    diff_signatures: list[str] = []
    diff_parts: list[str] = []

    for diff in diff_items:
        new_path = diff.get("new_path") or diff.get("old_path") or ""
        ext = f".{new_path.rsplit('.', 1)[-1]}" if "." in new_path else None
        diff_text = diff.get("diff") or ""
        added_lines = extract_added_lines(ext, diff_text)
        deleted_lines = extract_deleted_lines(ext, diff_text)
        effective_added_lines = build_effective_added_lines(added_lines, deleted_lines)
        added = count_normalized_added_lines(effective_added_lines)
        deleted = count_normalized_added_lines(deleted_lines)
        diff_ctx.set_stats(added, deleted)

        if should_skip_diff(diff, diff_ctx):
            continue

        diff_signatures.append(build_diff_patch_signature(diff, effective_added_lines))
        if added:
            additions += added
            files_changed += 1

        added_content = build_added_content(diff, effective_added_lines)
        if added_content:
            diff_parts.append(added_content)

    patch_fingerprint = build_patch_fingerprint(
        repo_id=repo.id,
        additions=additions,
        files_changed=files_changed,
        diff_signatures=diff_signatures,
        message=event.message,
    )
    committed_at = normalize_datetime(event.committed_at)
    if committed_at is None:
        raise ValueError("committed_at is required")

    return {
        "repo_id": repo.id,
        "user_id": user.id,
        "commit_url": event.commit_url,
        "patch_fingerprint": patch_fingerprint,
        "committed_at": committed_at,
        "additions": additions,
        "files_changed": files_changed,
        "message": event.message,
        "diff": "\n".join(diff_parts),
    }
