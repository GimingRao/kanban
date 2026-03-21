from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.models import AICodeRecord, CommitStat, Repo, User
from app.utils import to_app_timezone


AI_DIFF_PREVIEW_MAX_CHARS = 500
UNASSIGNED_DEPARTMENT_NAME = "未分配部门"


def get_user_profile_payload(
    session: Session,
    *,
    user_id: int,
    repo_id: int,
    year: int | None,
    month: int | None,
    commit_page: int,
    commit_page_size: int,
    ai_page: int,
    ai_page_size: int,
) -> dict[str, Any]:
    """查询用户画像、提交记录与 AI 记录，并返回统一结构。"""
    user = session.get(User, user_id)
    if user is None:
        raise ValueError("user_not_found")

    query_year, query_month, start_date, end_date = resolve_period(year, month)
    commit_offset = (commit_page - 1) * commit_page_size
    ai_offset = (ai_page - 1) * ai_page_size
    commit_repo_filter = True if repo_id == -1 else CommitStat.repo_id == repo_id

    total_stmt = (
        select(
            func.count(CommitStat.id),
            func.coalesce(func.sum(CommitStat.additions), 0),
            func.coalesce(func.sum(CommitStat.ai_generated_lines), 0),
        )
        .where(CommitStat.user_id == user_id)
        .where(CommitStat.committed_at >= start_date)
        .where(CommitStat.committed_at < end_date)
        .where(commit_repo_filter)
    )
    total_commits, total_additions, total_ai_lines = session.execute(total_stmt).one()
    total_commits = int(total_commits or 0)
    total_additions = int(total_additions or 0)
    total_ai_lines = int(total_ai_lines or 0)
    total_human_lines = max(total_additions - total_ai_lines, 0)
    ai_ratio = round(total_ai_lines / total_additions * 100, 2) if total_additions > 0 else 0.0

    ai_total_stmt = (
        select(func.count(AICodeRecord.id))
        .where(AICodeRecord.user_id == user_id)
        .where(AICodeRecord.timestamp >= start_date)
        .where(AICodeRecord.timestamp < end_date)
    )
    total_ai_records = int(session.execute(ai_total_stmt).scalar() or 0)

    ai_records_stmt = (
        select(
            AICodeRecord.id,
            AICodeRecord.event_id,
            AICodeRecord.ai_tool,
            AICodeRecord.timestamp,
            AICodeRecord.file_path,
            AICodeRecord.status,
            AICodeRecord.lines_added_total,
            AICodeRecord.diff_content,
        )
        .where(AICodeRecord.user_id == user_id)
        .where(AICodeRecord.timestamp >= start_date)
        .where(AICodeRecord.timestamp < end_date)
        .order_by(AICodeRecord.timestamp.desc())
        .offset(ai_offset)
        .limit(ai_page_size)
    )
    ai_items = []
    for row in session.execute(ai_records_stmt).all():
        diff_content = row.diff_content or ""
        ai_items.append(
            {
                "id": int(row.id),
                "event_id": row.event_id,
                "ai_tool": row.ai_tool,
                "timestamp": to_app_timezone(row.timestamp),
                "file_path": row.file_path,
                "status": row.status,
                "lines_added_total": int(row.lines_added_total or 0),
                "diff_preview": diff_content[:AI_DIFF_PREVIEW_MAX_CHARS],
                "diff_truncated": len(diff_content) > AI_DIFF_PREVIEW_MAX_CHARS,
            }
        )

    commits_stmt = (
        select(
            CommitStat.id,
            CommitStat.commit_url,
            CommitStat.message,
            CommitStat.committed_at,
            CommitStat.additions,
            CommitStat.files_changed,
            CommitStat.ai_generated_lines,
            Repo.id.label("repo_id"),
            Repo.name.label("repo_name"),
            Repo.web_url.label("repo_web_url"),
        )
        .join(Repo, CommitStat.repo_id == Repo.id)
        .where(CommitStat.user_id == user_id)
        .where(CommitStat.committed_at >= start_date)
        .where(CommitStat.committed_at < end_date)
        .where(commit_repo_filter)
        .order_by(CommitStat.committed_at.desc())
        .offset(commit_offset)
        .limit(commit_page_size)
    )
    recent_commits = []
    for row in session.execute(commits_stmt).all():
        additions = int(row.additions or 0)
        ai_lines = int(row.ai_generated_lines or 0)
        recent_commits.append(
            {
                "id": int(row.id),
                "commit_url": row.commit_url,
                "committed_at": to_app_timezone(row.committed_at),
                "additions": additions,
                "deletions": 0,
                "files_changed": int(row.files_changed or 0),
                "message": row.message or "",
                "ai_lines": ai_lines,
                "human_lines": max(additions - ai_lines, 0),
                "ai_ratio": round(ai_lines / additions * 100, 2) if additions > 0 else 0.0,
                "repo_id": int(row.repo_id),
                "repo_name": row.repo_name,
                "repo_web_url": row.repo_web_url,
            }
        )

    department = user.department
    total_pages = (
        (total_commits + commit_page_size - 1) // commit_page_size if total_commits > 0 else 0
    )
    ai_total_pages = (
        (total_ai_records + ai_page_size - 1) // ai_page_size if total_ai_records > 0 else 0
    )
    return {
        "repo_id": repo_id,
        "user": {
            "id": int(user.id),
            "name": user.name or user.git_name,
            "git_name": user.git_name,
            "department": {
                "id": int(department.id) if department is not None else None,
                "name": department.name if department is not None else UNASSIGNED_DEPARTMENT_NAME,
            },
        },
        "period": f"{query_year}-{query_month:02d}",
        "summary": {
            "commits": total_commits,
            "total_lines": total_additions,
            "ai_lines": total_ai_lines,
            "human_lines": total_human_lines,
            "ai_ratio": ai_ratio,
        },
        "pagination": {
            "total": total_commits,
            "page": commit_page,
            "page_size": commit_page_size,
            "total_pages": total_pages,
        },
        "recent_commits": recent_commits,
        "ai_records_pagination": {
            "total": total_ai_records,
            "page": ai_page,
            "page_size": ai_page_size,
            "total_pages": ai_total_pages,
        },
        "recent_ai_records": ai_items,
    }


def resolve_period(year: int | None, month: int | None) -> tuple[int, int, date, date]:
    """解析画像统计窗口。"""
    if year is None or month is None:
        today = date.today()
        year = today.year
        month = today.month

    start_date = date(year, month, 1)
    end_date = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return year, month, start_date, end_date
