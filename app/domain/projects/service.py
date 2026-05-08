from __future__ import annotations

import zlib
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.models import AICodeRecord, CommitStat, Label, ProjectLabel, Repo, User
from app.domain.labels.service import resolve_labels_by_names
from app.utils import to_app_timezone

AI_DIFF_PREVIEW_MAX_CHARS = 500


def list_projects(
    session: Session,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    tag: str | None = None,
    tags: list[str] | None = None,
) -> list[dict[str, Any]]:
    """返回按当前仓库 project_name 聚合后的完整项目列表。"""
    grouped = _load_project_groups(session)
    metrics_by_project_name = _load_project_metrics(
        session,
        start_date=start_date,
        end_date=end_date,
    )
    labels_by_project_name = _load_project_labels(session)
    items = [
        {
            "id": item["id"],
            "name": item["name"],
            "repo_count": len(item["repos"]),
            "labels": labels_by_project_name.get(item["name"], []),
            **metrics_by_project_name.get(item["name"], _empty_project_metrics()),
        }
        for item in grouped
    ]
    normalized_tags = _normalize_tags(tags or ([tag] if tag else []))
    if normalized_tags:
        items = [item for item in items if any(label in item["labels"] for label in normalized_tags)]
    return items


def list_projects_page(
    session: Session,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    page: int = 1,
    page_size: int = 20,
    exact_name: str | None = None,
    keyword: str | None = None,
    tag: str | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """返回项目列表分页结果，支持按项目名精确过滤。"""
    items = list_projects(session, start_date=start_date, end_date=end_date, tag=tag, tags=tags)

    if exact_name is not None:
        normalized_name = exact_name.strip()
        items = [item for item in items if item["name"] == normalized_name] if normalized_name else []
    elif keyword is not None:
        normalized_keyword = keyword.strip().lower()
        if normalized_keyword:
            items = [item for item in items if normalized_keyword in item["name"].lower()]

    total = len(items)
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    start_index = (page - 1) * page_size
    end_index = start_index + page_size

    return {
        "items": items[start_index:end_index],
        "pagination": {
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        },
    }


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
        .where(CommitStat.is_deleted == False)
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
        .where(CommitStat.is_deleted == False)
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
            "labels": _load_project_labels(session).get(project["name"], []),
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


def update_project_labels(
    session: Session,
    *,
    project_id: int,
    labels: list[str],
) -> dict[str, Any]:
    """覆盖式更新项目标签。"""
    project = get_project_summary_by_id(session, project_id)
    project_name = project["name"]
    normalized_labels = resolve_labels_by_names(session, names=labels)

    session.query(ProjectLabel).filter(ProjectLabel.project_name == project_name).delete(synchronize_session=False)
    for label in normalized_labels:
        session.add(ProjectLabel(project_name=project_name, label_id=int(label.id)))
    session.flush()

    return {
        "project": {
            "id": project["id"],
            "name": project_name,
            "labels": [label.name for label in normalized_labels],
        }
    }


def build_project_id(project_name: str) -> int:
    """基于项目名生成稳定的虚拟项目 ID。"""
    return int(zlib.crc32(project_name.encode("utf-8")) & 0x7FFFFFFF)


def _load_project_groups(session: Session) -> list[dict[str, Any]]:
    """读取所有有效项目并附带当前归属仓库列表。"""
    rows = session.execute(
        select(Repo).order_by(Repo.name.asc(), Repo.id.asc())
    ).scalars().all()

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
                "aliases": list(row.aliases),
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


def _load_project_metrics(
    session: Session,
    *,
    start_date: date | None,
    end_date: date | None,
) -> dict[str, dict[str, Any]]:
    """读取项目聚合指标，支持可选时间范围。"""
    commit_stmt = (
        select(
            Repo.project_name.label("project_name"),
            func.coalesce(func.sum(CommitStat.additions), 0).label("total_lines"),
            func.coalesce(func.sum(CommitStat.ai_generated_lines), 0).label("ai_lines"),
            func.count(func.distinct(CommitStat.user_id)).label("active_users"),
            func.max(CommitStat.committed_at).label("latest_commit_at"),
        )
        .join(Repo, CommitStat.repo_id == Repo.id)
        .where(Repo.project_name.is_not(None))
        .where(Repo.project_name != "")
        .where(CommitStat.is_deleted == False)
    )
    if start_date is not None:
        commit_stmt = commit_stmt.where(CommitStat.committed_at >= datetime.combine(start_date, datetime.min.time()))
    if end_date is not None:
        commit_stmt = commit_stmt.where(
            CommitStat.committed_at < datetime.combine(end_date + timedelta(days=1), datetime.min.time())
        )
    commit_stmt = commit_stmt.group_by(Repo.project_name)

    metrics_by_project_name: dict[str, dict[str, Any]] = {}

    for row in session.execute(commit_stmt).all():
        project_name = row.project_name
        if project_name is None:
            continue
        metrics = metrics_by_project_name.setdefault(project_name, _empty_project_metrics())
        metrics["total_lines"] = int(row.total_lines or 0)
        metrics["ai_lines"] = int(row.ai_lines or 0)
        metrics["active_users"] = int(row.active_users or 0)
        latest_commit_at = to_app_timezone(row.latest_commit_at)
        metrics["latest_commit_at"] = latest_commit_at.isoformat() if latest_commit_at is not None else None

    for metrics in metrics_by_project_name.values():
        total_lines = int(metrics["total_lines"])
        ai_lines = int(metrics["ai_lines"])
        metrics["human_lines"] = max(total_lines - ai_lines, 0)
        metrics["ai_ratio"] = round(ai_lines / total_lines, 4) if total_lines > 0 else 0.0

    return metrics_by_project_name


def _load_project_labels(session: Session) -> dict[str, list[str]]:
    """读取项目名到标签列表的映射。"""
    rows = session.execute(
        select(ProjectLabel.project_name, Label.name)
        .join(Label, ProjectLabel.label_id == Label.id)
        .order_by(ProjectLabel.project_name.asc(), Label.name.asc())
    ).all()
    project_labels: dict[str, list[str]] = {}
    for row in rows:
        normalized_project_name = _normalize_project_name(row.project_name)
        if normalized_project_name is None:
            continue
        project_labels.setdefault(normalized_project_name, []).append(row.name)
    return project_labels


def _empty_project_metrics() -> dict[str, Any]:
    """构造项目聚合指标默认值。"""
    return {
        "total_lines": 0,
        "ai_lines": 0,
        "human_lines": 0,
        "ai_ratio": 0.0,
        "active_users": 0,
        "latest_commit_at": None,
    }


def _normalize_project_name(project_name: str | None) -> str | None:
    """规范化项目名，过滤空值和纯空白内容。"""
    if project_name is None:
        return None
    normalized = project_name.strip()
    return normalized or None


def _normalize_tags(tags: list[str]) -> list[str]:
    """清洗标签筛选值并保持顺序去重。"""
    normalized_tags: list[str] = []
    seen: set[str] = set()
    for tag in tags:
        normalized = str(tag).strip()
        if not normalized or normalized in seen:
            continue
        normalized_tags.append(normalized)
        seen.add(normalized)
    return normalized_tags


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
    filters = [CommitStat.repo_id == repo_id, CommitStat.is_deleted == False]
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
