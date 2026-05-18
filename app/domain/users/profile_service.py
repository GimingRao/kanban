from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.models import AICodeRecord, CommitFileDiff, CommitStat, Repo, User
from app.utils import to_app_timezone


AI_DIFF_PREVIEW_MAX_CHARS = 500
UNASSIGNED_DEPARTMENT_NAME = "未分配部门"


def get_ai_record_detail_payload(session: Session, *, record_id: int) -> dict[str, Any]:
    """根据记录 ID 返回完整 AI 编辑内容，供前端按需查看。"""
    record = session.get(AICodeRecord, record_id)
    if record is None:
        raise ValueError("ai_record_not_found")

    return {
        "id": int(record.id),
        "event_id": record.event_id,
        "ai_tool": record.ai_tool,
        "timestamp": to_app_timezone(record.timestamp),
        "file_path": record.file_path,
        "status": record.status,
        "lines_added_total": int(record.lines_added_total or 0),
        "diff_content": record.diff_content or "",
    }


def get_user_profile_payload(
    session: Session,
    *,
    user_id: int,
    repo_id: int,
    start_date: date,
    end_date: date,
    commit_page: int,
    commit_page_size: int,
    ai_page: int,
    ai_page_size: int,
    file_path: str | None = None,
) -> dict[str, Any]:
    """按日期范围查询用户画像、最近提交与 AI 代码记录。"""
    user = session.get(User, user_id)
    if user is None:
        raise ValueError("user_not_found")

    # 统一转换为左闭右开时间窗口，确保 end_date 当天的数据被完整纳入统计。
    start_dt = datetime.combine(start_date, datetime.min.time())
    end_dt = datetime.combine(end_date + timedelta(days=1), datetime.min.time())
    commit_offset = (commit_page - 1) * commit_page_size
    ai_offset = (ai_page - 1) * ai_page_size
    commit_repo_filter = True if repo_id == -1 else CommitStat.repo_id == repo_id
    ai_repo_filter = True if repo_id == -1 else AICodeRecord.repo_id == repo_id

    total_stmt = (
        select(
            func.count(CommitStat.id),
            func.coalesce(func.sum(CommitStat.additions), 0),
            func.coalesce(func.sum(CommitStat.ai_generated_lines), 0),
        )
        .where(CommitStat.user_id == user_id)
        .where(CommitStat.committed_at >= start_dt)
        .where(CommitStat.committed_at < end_dt)
        .where(commit_repo_filter)
        .where(CommitStat.is_deleted == False)
    )
    total_commits, total_additions, total_ai_lines = session.execute(total_stmt).one()
    total_commits = int(total_commits or 0)
    total_additions = int(total_additions or 0)
    total_ai_lines = int(total_ai_lines or 0)
    total_human_lines = max(total_additions - total_ai_lines, 0)
    # 统一返回 0-1 比例值，和项目详情、排行榜、项目趋势等接口保持一致。
    ai_ratio = round(total_ai_lines / total_additions, 4) if total_additions > 0 else 0.0

    ai_total_stmt = (
        select(func.count(AICodeRecord.id))
        .where(AICodeRecord.user_id == user_id)
        .where(AICodeRecord.timestamp >= start_dt)
        .where(AICodeRecord.timestamp < end_dt)
        .where(ai_repo_filter)
    )
    if file_path:
        ai_total_stmt = ai_total_stmt.where(AICodeRecord.file_path.ilike(f"%{file_path}%"))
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
            Repo.name.label("repo_name"),
        )
        .join(Repo, AICodeRecord.repo_id == Repo.id)
        .where(AICodeRecord.user_id == user_id)
        .where(AICodeRecord.timestamp >= start_dt)
        .where(AICodeRecord.timestamp < end_dt)
        .where(ai_repo_filter)
        .order_by(AICodeRecord.timestamp.desc())
        .offset(ai_offset)
        .limit(ai_page_size)
    )
    if file_path:
        ai_records_stmt = ai_records_stmt.where(AICodeRecord.file_path.ilike(f"%{file_path}%"))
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
                "repo_name": row.repo_name,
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
        .where(CommitStat.committed_at >= start_dt)
        .where(CommitStat.committed_at < end_dt)
        .where(commit_repo_filter)
        .where(CommitStat.is_deleted == False)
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
                # 提交级 AI 占比同样返回 0-1 比例值，由前端统一格式化为百分比展示。
                "ai_ratio": round(ai_lines / additions, 4) if additions > 0 else 0.0,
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
        "period": {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        },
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


COMMIT_DETAIL_UNAVAILABLE_REASON = "行级明细仅保留最近一个月，或该提交处理时尚未启用行级明细。"


def get_commit_detail_payload(
    session: Session,
    *,
    commit_id: int,
    current_user: User,
) -> dict[str, Any]:
    """返回提交详情，包含文件级新增行与 AI 命中标记。"""
    commit = session.get(CommitStat, commit_id)
    if commit is None or commit.is_deleted:
        raise ValueError("commit_not_found")

    if not current_user.is_admin and current_user.id != commit.user_id:
        raise PermissionError("forbidden")

    additions = int(commit.additions or 0)
    ai_lines = int(commit.ai_generated_lines or 0)
    human_lines = max(additions - ai_lines, 0)
    ai_ratio = round(ai_lines / additions, 4) if additions > 0 else 0.0

    repo = commit.repo
    result: dict[str, Any] = {
        "id": int(commit.id),
        "message": commit.message,
        "commit_url": commit.commit_url,
        "committed_at": commit.committed_at.isoformat() if commit.committed_at else None,
        "repo": {
            "id": int(repo.id),
            "name": repo.name,
            "web_url": getattr(repo, "web_url", None),
            "project_name": getattr(repo, "project_name", None),
        },
        "additions": additions,
        "files_changed": int(commit.files_changed or 0),
        "ai_generated_lines": ai_lines,
        "human_lines": human_lines,
        "ai_ratio": ai_ratio,
        "has_file_diff_detail": False,
        "detail_unavailable_reason": None,
        "files": [],
    }

    file_diffs = (
        session.query(CommitFileDiff)
        .filter(CommitFileDiff.commit_id == commit_id)
        .order_by(CommitFileDiff.file_path)
        .all()
    )

    if file_diffs:
        result["has_file_diff_detail"] = True
        for record in file_diffs:
            added_lines = json.loads(record.added_lines_json)
            ai_positions = set(json.loads(record.ai_line_positions_json))
            for line in added_lines:
                line["is_ai_generated"] = line["position"] in ai_positions
            result["files"].append(
                {
                    "file_path": record.file_path,
                    "file_name": record.file_path.rsplit("/", 1)[-1],
                    "added_line_count": record.added_line_count,
                    "ai_line_count": record.ai_line_count,
                    "added_lines": added_lines,
                }
            )
    else:
        result["detail_unavailable_reason"] = COMMIT_DETAIL_UNAVAILABLE_REASON

    return result
