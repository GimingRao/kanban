"""Metrics domain queries."""

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.models import CommitStat, DailyStat, Department, Repo, User
from app.domain.departments import service as departments_service
from app.domain.projects.service import build_project_id


def _normalize_group_day(value: Any) -> date:
    """将数据库聚合返回的日期值统一转换为 date。"""
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    if isinstance(value, datetime):
        return value.date()
    raise TypeError(f"Unsupported day value: {value!r}")


def _is_workday(value: date) -> int:
    """按自然日判断是否为工作日，周一到周五记为 1。"""
    return 1 if value.weekday() < 5 else 0


def _build_daily_series(
    start_date: date,
    end_date: date,
    daily_rows: list[Any],
    ai_rows: list[Any],
) -> list[dict[str, Any]]:
    """将聚合结果补齐为连续日期序列，便于前端直接绘图。"""
    daily_map = {
        _normalize_group_day(row.day): {
            "total_lines": int(row.total_lines or 0),
            "commits_count": int(row.commits_count or 0),
            "active_users": int(row.active_users or 0),
        }
        for row in daily_rows
    }
    ai_map = {_normalize_group_day(row.day): int(row.ai_lines or 0) for row in ai_rows}

    trend_data: list[dict[str, Any]] = []
    cursor = start_date
    while cursor < end_date:
        daily_item = daily_map.get(cursor, {"total_lines": 0, "commits_count": 0, "active_users": 0})
        total_lines = daily_item["total_lines"]
        ai_lines = ai_map.get(cursor, 0)
        trend_data.append(
            {
                "year": cursor.year,
                "month": cursor.month,
                "day": cursor.day,
                "date": cursor.isoformat(),
                "total_lines": total_lines,
                "ai_lines": ai_lines,
                "human_lines": max(total_lines - ai_lines, 0),
                "commits_count": daily_item["commits_count"],
                "active_users": daily_item["active_users"],
                "workdays": _is_workday(cursor),
            }
        )
        cursor += timedelta(days=1)

    return trend_data


def get_department_trend_data(
    session: Session,
    department_id: int,
    start_date: date,
    end_date: date,
) -> list[dict[str, Any]]:
    """按天查询部门趋势数据。"""
    user_ids = _get_department_user_ids(session, department_id)
    if not user_ids:
        return []

    daily_stat_query = (
        select(
            DailyStat.day.label("day"),
            func.coalesce(func.sum(DailyStat.added), 0).label("total_lines"),
            func.coalesce(func.sum(DailyStat.commits_count), 0).label("commits_count"),
            func.count(func.distinct(DailyStat.user_id)).label("active_users"),
        )
        .where(
            and_(
                DailyStat.user_id.in_(user_ids),
                DailyStat.day >= start_date,
                DailyStat.day < end_date,
            )
        )
        .group_by(DailyStat.day)
        .order_by(DailyStat.day.asc())
    )
    daily_rows = session.execute(daily_stat_query).all()

    commit_stat_query = (
        select(
            func.date(CommitStat.committed_at).label("day"),
            func.coalesce(func.sum(CommitStat.ai_generated_lines), 0).label("ai_lines"),
        )
        .where(
            and_(
                CommitStat.user_id.in_(user_ids),
                CommitStat.committed_at >= start_date,
                CommitStat.committed_at < end_date,
                CommitStat.is_deleted == False,
            )
        )
        .group_by(func.date(CommitStat.committed_at))
        .order_by(func.date(CommitStat.committed_at).asc())
    )
    ai_rows = session.execute(commit_stat_query).all()
    return _build_daily_series(start_date, end_date, daily_rows, ai_rows)


def get_repo_trend_data(
    session: Session,
    repo_id: int,
    start_date: date,
    end_date: date,
) -> list[dict[str, Any]]:
    """按天查询仓库趋势数据。"""
    if repo_id == -1:
        repo_filter = True
    else:
        repo = session.get(Repo, repo_id)
        if repo is None:
            return []
        repo_filter = DailyStat.repo_id == repo_id

    daily_stat_query = (
        select(
            DailyStat.day.label("day"),
            func.coalesce(func.sum(DailyStat.added), 0).label("total_lines"),
            func.coalesce(func.sum(DailyStat.commits_count), 0).label("commits_count"),
            func.count(func.distinct(DailyStat.user_id)).label("active_users"),
        )
        .where(and_(repo_filter, DailyStat.day >= start_date, DailyStat.day < end_date))
        .group_by(DailyStat.day)
        .order_by(DailyStat.day.asc())
    )
    daily_rows = session.execute(daily_stat_query).all()

    commit_repo_filter = True if repo_id == -1 else CommitStat.repo_id == repo_id
    commit_stat_query = (
        select(
            func.date(CommitStat.committed_at).label("day"),
            func.coalesce(func.sum(CommitStat.ai_generated_lines), 0).label("ai_lines"),
        )
        .where(and_(commit_repo_filter, CommitStat.committed_at >= start_date, CommitStat.committed_at < end_date, CommitStat.is_deleted == False))
        .group_by(func.date(CommitStat.committed_at))
        .order_by(func.date(CommitStat.committed_at).asc())
    )
    ai_rows = session.execute(commit_stat_query).all()
    return _build_daily_series(start_date, end_date, daily_rows, ai_rows)


def get_user_trend_data(
    session: Session,
    user_id: int,
    repo_id: int,
    start_date: date,
    end_date: date,
) -> list[dict[str, Any]]:
    """按天查询个人趋势数据。"""
    repo_daily_filter = True if repo_id == -1 else DailyStat.repo_id == repo_id
    repo_commit_filter = True if repo_id == -1 else CommitStat.repo_id == repo_id

    daily_stat_query = (
        select(
            DailyStat.day.label("day"),
            func.coalesce(func.sum(DailyStat.added), 0).label("total_lines"),
            func.coalesce(func.sum(DailyStat.commits_count), 0).label("commits_count"),
            func.count(func.distinct(DailyStat.user_id)).label("active_users"),
        )
        .where(
            and_(
                DailyStat.user_id == user_id,
                repo_daily_filter,
                DailyStat.day >= start_date,
                DailyStat.day < end_date,
            )
        )
        .group_by(DailyStat.day)
        .order_by(DailyStat.day.asc())
    )
    daily_rows = session.execute(daily_stat_query).all()

    commit_stat_query = (
        select(
            func.date(CommitStat.committed_at).label("day"),
            func.coalesce(func.sum(CommitStat.ai_generated_lines), 0).label("ai_lines"),
        )
        .where(
            and_(
                CommitStat.user_id == user_id,
                repo_commit_filter,
                CommitStat.committed_at >= start_date,
                CommitStat.committed_at < end_date,
                CommitStat.is_deleted == False,
            )
        )
        .group_by(func.date(CommitStat.committed_at))
        .order_by(func.date(CommitStat.committed_at).asc())
    )
    ai_rows = session.execute(commit_stat_query).all()
    return _build_daily_series(start_date, end_date, daily_rows, ai_rows)


def get_project_trend_data(
    session: Session,
    project_id: int,
    start_date: date,
    end_date: date,
) -> list[dict[str, Any]]:
    """按天查询项目趋势数据。"""
    project_name = _get_project_name_by_id(session, project_id)
    if project_name is None:
        return []

    daily_stat_query = (
        select(
            DailyStat.day.label("day"),
            func.coalesce(func.sum(DailyStat.added), 0).label("total_lines"),
            func.coalesce(func.sum(DailyStat.commits_count), 0).label("commits_count"),
            func.count(func.distinct(DailyStat.user_id)).label("active_users"),
        )
        .join(Repo, DailyStat.repo_id == Repo.id)
        .where(
            and_(
                Repo.project_name == project_name,
                DailyStat.day >= start_date,
                DailyStat.day < end_date,
            )
        )
        .group_by(DailyStat.day)
        .order_by(DailyStat.day.asc())
    )
    daily_rows = session.execute(daily_stat_query).all()

    commit_stat_query = (
        select(
            func.date(CommitStat.committed_at).label("day"),
            func.coalesce(func.sum(CommitStat.ai_generated_lines), 0).label("ai_lines"),
        )
        .join(Repo, CommitStat.repo_id == Repo.id)
        .where(
            and_(
                Repo.project_name == project_name,
                CommitStat.committed_at >= start_date,
                CommitStat.committed_at < end_date,
                CommitStat.is_deleted == False,
            )
        )
        .group_by(func.date(CommitStat.committed_at))
        .order_by(func.date(CommitStat.committed_at).asc())
    )
    ai_rows = session.execute(commit_stat_query).all()
    return _build_daily_series(start_date, end_date, daily_rows, ai_rows)


def _get_department_user_ids(session: Session, department_id: int) -> list[int]:
    """获取部门及其子部门下的用户 ID 列表。"""
    if department_id == -1:
        users = session.execute(select(User.id).where(User.department_id.is_(None))).all()
        return [int(row.id) for row in users]

    dept = session.get(Department, department_id)
    if dept is None:
        return []

    subdept_ids = departments_service.get_subdepartment_ids(session, department_id)
    user_ids = session.execute(select(User.id).where(User.department_id.in_(subdept_ids))).all()
    return [int(row.id) for row in user_ids]


def _get_project_name_by_id(session: Session, project_id: int) -> str | None:
    """根据虚拟项目 ID 查找当前项目名。"""
    rows = session.execute(select(Repo.project_name).where(Repo.project_name.is_not(None))).all()
    for row in rows:
        if row.project_name is None:
            continue
        normalized = row.project_name.strip()
        if not normalized:
            continue
        if build_project_id(normalized) == project_id:
            return normalized
    return None
