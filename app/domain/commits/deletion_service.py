"""Deletion business logic — validate, soft-delete, log, rebuild DailyStat."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import CommitDeletionLog, CommitStat, User
from app.domain.commits.deletion_queries import (
    get_deletion_log_by_submission_id,
    query_deletion_logs,
)
from app.domain.processor.service import rebuild_daily_stats_from_commit_stats

logger = logging.getLogger(__name__)

MAX_BATCH_SIZE = 100
MAX_REASON_LENGTH = 1000


def delete_commits(
    session: Session,
    commit_ids: list[int],
    reason: str,
    admin_user: User,
) -> dict:
    commit_ids = list(dict.fromkeys(commit_ids))

    if not commit_ids:
        raise ValueError("请选择至少一条提交记录。")

    if len(commit_ids) > MAX_BATCH_SIZE:
        raise ValueError(f"单次最多删除 {MAX_BATCH_SIZE} 条记录。")

    reason = reason.strip()
    if not reason:
        raise ValueError("删除原因不能为空。")

    if len(reason) > MAX_REASON_LENGTH:
        raise ValueError(f"删除原因不能超过 {MAX_REASON_LENGTH} 个字符。")

    existing = {
        row.id: row
        for row in session.execute(
            select(CommitStat)
            .where(CommitStat.id.in_(commit_ids))
            .with_for_update()
        )
        .scalars()
        .all()
    }

    deleted_ids: list[int] = []
    already_deleted = 0
    not_found = 0
    errors: list[str] = []
    affected_pairs: set[tuple[int, int]] = set()

    now = datetime.utcnow()

    for cid in commit_ids:
        commit = existing.get(cid)
        if commit is None:
            not_found += 1
            errors.append(f"提交记录 ID={cid} 不存在。")
            continue

        if commit.is_deleted:
            already_deleted += 1
            continue

        try:
            commit.is_deleted = True
            commit.deleted_at = now
            deleted_ids.append(cid)
            affected_pairs.add((commit.repo_id, commit.user_id))
        except Exception as exc:
            errors.append(f"删除提交记录 ID={cid} 失败: {exc}")

    submission_id = uuid.uuid4().hex

    if deleted_ids:
        log_entry = CommitDeletionLog(
            submission_id=submission_id,
            admin_user_id=admin_user.id,
            admin_name=admin_user.name or admin_user.git_name or str(admin_user.id),
            reason=reason,
            commit_ids_json=json.dumps(deleted_ids, ensure_ascii=False),
        )
        session.add(log_entry)
        session.flush()

        for repo_id, user_id in affected_pairs:
            try:
                rebuild_daily_stats_from_commit_stats(
                    session, repo_id=repo_id, user_id=user_id
                )
            except Exception:
                logger.exception(
                    "Failed to rebuild DailyStat for repo_id=%s user_id=%s",
                    repo_id,
                    user_id,
                )
                raise

    return {
        "submission_id": submission_id,
        "deleted_count": len(deleted_ids),
        "already_deleted": already_deleted,
        "not_found": not_found,
        "failed_count": len(errors),
        "errors": errors,
    }


def list_deletion_logs(
    session: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    admin_user_id: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    keyword: str | None = None,
) -> dict:
    page_size = min(page_size, 100)

    # Convert date-only params to datetime range for the query layer.
    dt_start: datetime | None = None
    dt_end: datetime | None = None
    if start_date is not None:
        dt_start = datetime.combine(start_date, datetime.min.time())
    if end_date is not None:
        # The query uses `created_at < end_date`, so add one day to make the
        # user-provided end_date inclusive.
        dt_end = datetime.combine(end_date, datetime.min.time()) + timedelta(days=1)

    return query_deletion_logs(
        session,
        page=page,
        page_size=page_size,
        admin_user_id=admin_user_id,
        start_date=dt_start,
        end_date=dt_end,
        keyword=keyword,
    )


def get_deletion_log_detail(
    session: Session, submission_id: str
) -> dict | None:
    return get_deletion_log_by_submission_id(session, submission_id)
