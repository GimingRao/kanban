from __future__ import annotations

import zlib
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.models import AICodeRecord, CommitStat, Repo, User
from app.utils import to_app_timezone

AI_DIFF_PREVIEW_MAX_CHARS = 500


def list_projects(session: Session) -> list[dict[str, Any]]:
    """返回按当前仓库 project_name 聚合后的项目列表。"""
    grouped = _load_project_groups(session)
    return [
        {
            "id": item["id"],
            "name": item["name"],
            "repo_count": len(item["repos"]),
        }
        for item in grouped
    ]


def get_project_summary_by_id(session: Session, project_id: int) -> dict[str, Any]:
    """根据虚拟项目 ID 解析项目及其当前归属仓库。"""
    for item in _load_project_groups(session):
        if item["id"] == project_id:
            return item
    raise ValueError("project_not_found")


def get_project_profile_payload(
    session: Session,
    *,
    project_id: int,
    start_date: date,
    end_date: date,
    commit_page: int,
    commit_page_size: int,
    ai_page: int,
    ai_page_size: int,
) -> dict[str, Any]:
    """查询项目详情页所需的聚合信息、提交列表和 AI 明细。"""
    project = get_project_summary_by_id(session, project_id)
    repo_ids = [int(repo["id"]) for repo in project["repos"]]
    start_dt = datetime.combine(start_date, datetime.min.time())
    end_dt = datetime.combine(end_date + timedelta(days=1), datetime.min.time())
    commit_offset = (commit_page - 1) * commit_page_size
    ai_offset = (ai_page - 1) * ai_page_size

    summary_stmt = (
        select(
            func.count(CommitStat.id),
            func.coalesce(func.sum(CommitStat.additions), 0),
            func.coalesce(func.sum(CommitStat.ai_generated_lines), 0),
            func.count(func.distinct(CommitStat.user_id)),
        )
        .where(CommitStat.repo_id.in_(repo_ids))
        .where(CommitStat.committed_at >= start_dt)
        .where(CommitStat.committed_at < end_dt)
    )
    total_commits, total_lines, total_ai_lines, active_users = session.execute(summary_stmt).one()
    total_commits = int(total_commits or 0)
    total_lines = int(total_lines or 0)
    total_ai_lines = int(total_ai_lines or 0)
    active_users = int(active_users or 0)
    total_human_lines = max(total_lines - total_ai_lines, 0)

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
            User.id.label("author_id"),
            User.name.label("author_name"),
            User.git_name.label("author_git_name"),
        )
        .join(Repo, CommitStat.repo_id == Repo.id)
        .join(User, CommitStat.user_id == User.id)
        .where(CommitStat.repo_id.in_(repo_ids))
        .where(CommitStat.committed_at >= start_dt)
        .where(CommitStat.committed_at < end_dt)
        .order_by(CommitStat.committed_at.desc(), CommitStat.id.desc())
        .offset(commit_offset)
        .limit(commit_page_size)
    )
    recent_commits: list[dict[str, Any]] = []
    for row in session.execute(commits_stmt).all():
        additions = int(row.additions or 0)
        ai_lines = int(row.ai_generated_lines or 0)
        recent_commits.append(
            {
                "id": int(row.id),
                "commit_sha": _extract_commit_sha(row.commit_url),
                "commit_url": row.commit_url,
                "committed_at": to_app_timezone(row.committed_at),
                "additions": additions,
                "deletions": 0,
                "files_changed": int(row.files_changed or 0),
                "message": row.message or "",
                "ai_lines": ai_lines,
                "human_lines": max(additions - ai_lines, 0),
                "ai_ratio": round(ai_lines / additions, 4) if additions > 0 else 0.0,
                "repo_id": int(row.repo_id),
                "repo_name": row.repo_name,
                "repo_web_url": row.repo_web_url,
                "author": {
                    "id": int(row.author_id),
                    "name": row.author_name or row.author_git_name or f"User {row.author_id}",
                },
            }
        )

    ai_total_stmt = (
        select(func.count(AICodeRecord.id))
        .where(AICodeRecord.repo_id.in_(repo_ids))
        .where(AICodeRecord.timestamp >= start_dt)
        .where(AICodeRecord.timestamp < end_dt)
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
            AICodeRecord.user_id,
            Repo.id.label("repo_id"),
            Repo.name.label("repo_name"),
        )
        .join(Repo, AICodeRecord.repo_id == Repo.id)
        .where(AICodeRecord.repo_id.in_(repo_ids))
        .where(AICodeRecord.timestamp >= start_dt)
        .where(AICodeRecord.timestamp < end_dt)
        .order_by(AICodeRecord.timestamp.desc(), AICodeRecord.id.desc())
        .offset(ai_offset)
        .limit(ai_page_size)
    )
    recent_ai_records: list[dict[str, Any]] = []
    for row in session.execute(ai_records_stmt).all():
        diff_content = row.diff_content or ""
        matched_commit = _resolve_ai_record_commit(
            session,
            repo_id=int(row.repo_id),
            user_id=int(row.user_id) if row.user_id is not None else None,
            timestamp=row.timestamp,
        )
        recent_ai_records.append(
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
                "commit_id": matched_commit["id"] if matched_commit else None,
                "commit_sha": matched_commit["commit_sha"] if matched_commit else None,
                "repo_id": int(row.repo_id),
                "repo_name": row.repo_name,
            }
        )

    commit_total_pages = (
        (total_commits + commit_page_size - 1) // commit_page_size if total_commits > 0 else 0
    )
    ai_total_pages = (
        (total_ai_records + ai_page_size - 1) // ai_page_size if total_ai_records > 0 else 0
    )
    return {
        "project": {
            "id": project["id"],
            "name": project["name"],
            "repo_count": len(project["repos"]),
            "repos": project["repos"],
        },
        "period": {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        },
        "summary": {
            "commits": total_commits,
            "total_lines": total_lines,
            "ai_lines": total_ai_lines,
            "human_lines": total_human_lines,
            "ai_ratio": round(total_ai_lines / total_lines, 4) if total_lines > 0 else 0.0,
            "active_users": active_users,
        },
        "pagination": {
            "total": total_commits,
            "page": commit_page,
            "page_size": commit_page_size,
            "total_pages": commit_total_pages,
        },
        "recent_commits": recent_commits,
        "ai_records_pagination": {
            "total": total_ai_records,
            "page": ai_page,
            "page_size": ai_page_size,
            "total_pages": ai_total_pages,
        },
        "recent_ai_records": recent_ai_records,
    }


def build_project_id(project_name: str) -> int:
    """基于项目名生成稳定的虚拟项目 ID。"""
    return int(zlib.crc32(project_name.encode("utf-8")) & 0x7FFFFFFF)


def _load_project_groups(session: Session) -> list[dict[str, Any]]:
    """读取所有有效项目并附带当前归属仓库列表。"""
    rows = session.execute(
        select(Repo.id, Repo.repo_key, Repo.name, Repo.project_name, Repo.web_url).order_by(Repo.name.asc(), Repo.id.asc())
    ).all()

    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        project_name = _normalize_project_name(row.project_name)
        if project_name is None:
            continue
        grouped.setdefault(project_name, []).append(
            {
                "id": int(row.id),
                "repo_key": row.repo_key,
                "name": row.name,
                "web_url": row.web_url,
            }
        )

    return [
        {
            "id": build_project_id(project_name),
            "name": project_name,
            "repos": repos,
        }
        for project_name, repos in sorted(grouped.items(), key=lambda item: item[0].lower())
    ]


def _normalize_project_name(project_name: str | None) -> str | None:
    """规范化项目名，过滤空值和纯空白内容。"""
    if project_name is None:
        return None
    normalized = project_name.strip()
    return normalized or None


def _extract_commit_sha(commit_url: str | None) -> str | None:
    """从提交 URL 或原始 SHA 字段中提取提交标识。"""
    if not commit_url:
        return None
    normalized = commit_url.rstrip("/")
    if "/commit/" in normalized:
        return normalized.rsplit("/commit/", 1)[-1]
    return normalized.rsplit("/", 1)[-1]


def _resolve_ai_record_commit(
    session: Session,
    *,
    repo_id: int,
    user_id: int | None,
    timestamp: datetime,
) -> dict[str, Any] | None:
    """尽量为 AI 记录补充最近关联的提交信息，便于前端展示来源。"""
    filters = [CommitStat.repo_id == repo_id]
    if user_id is not None:
        filters.append(CommitStat.user_id == user_id)

    window_start = timestamp - timedelta(days=1)
    window_end = timestamp + timedelta(days=1)
    stmt = (
        select(CommitStat.id, CommitStat.commit_url, CommitStat.committed_at)
        .where(and_(*filters))
        .where(
            and_(
                CommitStat.committed_at >= window_start,
                CommitStat.committed_at <= window_end,
            )
        )
        .order_by(CommitStat.committed_at.desc(), CommitStat.id.desc())
        .limit(200)
    )
    rows = session.execute(stmt).all()
    if not rows:
        return None

    def _distance_seconds(row: Any) -> float:
        """计算提交时间与 AI 记录时间的秒级距离，避免依赖数据库方言函数。"""
        committed_at = row.committed_at
        if committed_at is None:
            return float("inf")
        return abs((committed_at - timestamp).total_seconds())

    row = min(
        rows,
        key=lambda item: (
            _distance_seconds(item),
            -(item.id or 0),
        ),
    )
    return {"id": int(row.id), "commit_sha": _extract_commit_sha(row.commit_url)}
