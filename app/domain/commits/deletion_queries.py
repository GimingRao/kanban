"""Deletion-related database queries."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.models import CommitDeletionLog, CommitStat


def query_deletion_logs(
    session: Session,
    *,
    page: int,
    page_size: int,
    admin_user_id: int | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    keyword: str | None = None,
) -> dict[str, Any]:
    filters: list[Any] = []

    if admin_user_id is not None:
        filters.append(CommitDeletionLog.admin_user_id == admin_user_id)

    if start_date is not None:
        filters.append(CommitDeletionLog.created_at >= start_date)

    if end_date is not None:
        filters.append(CommitDeletionLog.created_at < end_date)

    if keyword:
        filters.append(CommitDeletionLog.reason.contains(keyword))

    base_query = select(CommitDeletionLog)
    if filters:
        base_query = base_query.where(and_(*filters))

    count_query = select(func.count()).select_from(base_query.subquery())
    total = int(session.execute(count_query).scalar() or 0)

    offset = (page - 1) * page_size
    rows = (
        session.execute(
            base_query.order_by(CommitDeletionLog.created_at.desc())
            .offset(offset)
            .limit(page_size)
        )
        .scalars()
        .all()
    )

    total_pages = max(1, (total + page_size - 1) // page_size)

    items = []
    for row in rows:
        commit_count = _parse_commit_ids_count(row.commit_ids_json)
        items.append(
            {
                "id": row.id,
                "submission_id": row.submission_id,
                "admin_user_id": row.admin_user_id,
                "admin_name": row.admin_name,
                "reason": row.reason,
                "commit_count": commit_count,
                "created_at": row.created_at,
            }
        )

    return {
        "items": items,
        "pagination": {
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        },
    }


def get_deletion_log_by_submission_id(
    session: Session, submission_id: str
) -> dict[str, Any] | None:
    row = (
        session.execute(
            select(CommitDeletionLog).where(
                CommitDeletionLog.submission_id == submission_id
            )
        )
        .scalar_one_or_none()
    )

    if row is None:
        return None

    commit_ids = _parse_commit_ids(row.commit_ids_json)
    return {
        "id": row.id,
        "submission_id": row.submission_id,
        "admin_user_id": row.admin_user_id,
        "admin_name": row.admin_name,
        "reason": row.reason,
        "commit_count": len(commit_ids),
        "commit_ids": commit_ids,
        "created_at": row.created_at,
    }


def get_commits_by_ids(
    session: Session, commit_ids: list[int]
) -> dict[int, CommitStat]:
    if not commit_ids:
        return {}
    rows = (
        session.execute(
            select(CommitStat).where(CommitStat.id.in_(commit_ids))
        )
        .scalars()
        .all()
    )
    return {row.id: row for row in rows}


def _parse_commit_ids(commit_ids_json: str) -> list[int]:
    import json

    try:
        return json.loads(commit_ids_json)
    except (json.JSONDecodeError, TypeError):
        return []


def _parse_commit_ids_count(commit_ids_json: str) -> int:
    return len(_parse_commit_ids(commit_ids_json))
