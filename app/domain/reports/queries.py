"""Queries for department snapshot reporting."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Float, and_, asc, cast, case, desc, func, literal, select
from sqlalchemy.orm import Session

from app.core.models import CommitStat, DailyStat, Department, User


def _date_window_filter(column: Any, start_date: date, end_date: date) -> Any:
    """Apply a left-closed right-open time window."""
    return and_(column >= start_date, column < end_date)


def _build_metrics_subqueries(
    repo_id: int | None,
    start_date: date,
    end_date: date,
) -> tuple[Any, Any]:
    total_lines_query = (
        select(DailyStat.user_id, func.sum(DailyStat.added).label("total_lines"))
        .where(_date_window_filter(DailyStat.day, start_date, end_date))
        .group_by(DailyStat.user_id)
    )
    if repo_id is not None:
        total_lines_query = total_lines_query.where(DailyStat.repo_id == repo_id)

    ai_lines_query = (
        select(CommitStat.user_id, func.sum(CommitStat.ai_generated_lines).label("ai_lines"))
        .where(_date_window_filter(CommitStat.committed_at, start_date, end_date))
        .where(CommitStat.is_deleted == False)
        .group_by(CommitStat.user_id)
    )
    if repo_id is not None:
        ai_lines_query = ai_lines_query.where(CommitStat.repo_id == repo_id)

    return total_lines_query.subquery(), ai_lines_query.subquery()


def _sort_columns(sort: str, ai_ratio_expr: Any, ai_expr: Any, total_expr: Any, name_expr: Any) -> list[Any]:
    primary_expr = {
        "ai_ratio": ai_ratio_expr,
        "ai_lines": ai_expr,
        "total_lines": total_expr,
    }[sort]
    return [desc(primary_expr), desc(ai_expr), desc(total_expr), asc(name_expr)]


def get_department_summary_data(
    session: Session,
    department: Department,
    repo_id: int | None,
    start_date: date,
    end_date: date,
) -> dict[str, int | float]:
    """Aggregate the selected department subtree as a whole."""
    descendant_dept_ids = select(Department.id).where(Department.path.like(f"{department.path}%"))
    total_lines_sq, ai_lines_sq = _build_metrics_subqueries(repo_id=repo_id, start_date=start_date, end_date=end_date)

    totals = session.execute(
        select(
            func.coalesce(func.sum(total_lines_sq.c.total_lines), 0).label("total_lines"),
            func.coalesce(func.sum(ai_lines_sq.c.ai_lines), 0).label("ai_lines"),
            func.count(User.id).label("active_users"),
        )
        .select_from(User)
        .join(total_lines_sq, total_lines_sq.c.user_id == User.id)
        .outerjoin(ai_lines_sq, ai_lines_sq.c.user_id == User.id)
        .where(User.department_id.in_(descendant_dept_ids))
        .where(total_lines_sq.c.total_lines > 0)
    ).one()

    total_lines = int(totals.total_lines or 0)
    ai_lines = int(totals.ai_lines or 0)
    return {
        "total_lines": total_lines,
        "ai_lines": ai_lines,
        "human_lines": total_lines - ai_lines,
        "ai_ratio": float(ai_lines / total_lines) if total_lines > 0 else 0.0,
        "active_users": int(totals.active_users or 0),
        "active_departments": 0,
    }


def get_child_department_snapshot_rows(
    session: Session,
    department: Department,
    repo_id: int | None,
    start_date: date,
    end_date: date,
    sort: str,
    limit: int | None,
) -> list[dict[str, Any]]:
    """Return metrics for direct child departments, aggregated over each child subtree."""
    total_lines_sq, ai_lines_sq = _build_metrics_subqueries(repo_id=repo_id, start_date=start_date, end_date=end_date)

    child = Department
    descendant = Department.__table__.alias("descendant_department")

    total_expr = func.coalesce(func.sum(total_lines_sq.c.total_lines), 0)
    ai_expr = func.coalesce(func.sum(ai_lines_sq.c.ai_lines), 0)
    ai_ratio_expr = case(
        (
            total_expr > 0,
            ai_expr.cast(Float) / func.nullif(total_expr, 0).cast(Float),
        ),
        else_=cast(literal("0"), Float),
    )

    query = (
        select(
            child.id.label("department_id"),
            child.name.label("department_name"),
            child.path.label("path"),
            total_expr.label("total_lines"),
            ai_expr.label("ai_lines"),
        )
        .select_from(child)
        .outerjoin(descendant, descendant.c.path.like(child.path.concat("%")))
        .outerjoin(User, User.department_id == descendant.c.id)
        .outerjoin(total_lines_sq, total_lines_sq.c.user_id == User.id)
        .outerjoin(ai_lines_sq, ai_lines_sq.c.user_id == User.id)
        .where(child.parent_id == department.id)
        .group_by(child.id, child.name, child.path)
        .having(total_expr > 0)
        .order_by(*_sort_columns(sort, ai_ratio_expr, ai_expr, total_expr, child.name))
    )

    rows = session.execute(query).all()
    if limit is not None:
        rows = rows[:limit]
    return [
        {
            "department_id": int(row.department_id),
            "department_name": row.department_name,
            "path": row.path,
            "level": _path_level(row.path),
            "total_lines": int(row.total_lines or 0),
            "ai_lines": int(row.ai_lines or 0),
        }
        for row in rows
    ]


def get_user_snapshot_rows(
    session: Session,
    department: Department,
    repo_id: int | None,
    start_date: date,
    end_date: date,
    sort: str,
    limit: int | None,
) -> list[dict[str, Any]]:
    """Return active users within the selected department subtree."""
    descendant_dept_ids = select(Department.id).where(Department.path.like(f"{department.path}%"))
    total_lines_sq, ai_lines_sq = _build_metrics_subqueries(repo_id=repo_id, start_date=start_date, end_date=end_date)

    total_expr = func.coalesce(total_lines_sq.c.total_lines, 0)
    ai_expr = func.coalesce(ai_lines_sq.c.ai_lines, 0)
    ai_ratio_expr = case(
        (
            total_expr > 0,
            ai_expr.cast(Float) / func.nullif(total_expr, 0).cast(Float),
        ),
        else_=cast(literal("0"), Float),
    )

    query = (
        select(
            User.id.label("user_id"),
            User.name.label("user_name"),
            User.git_name.label("git_name"),
            Department.id.label("department_id"),
            Department.name.label("department_name"),
            total_expr.label("total_lines"),
            ai_expr.label("ai_lines"),
        )
        .select_from(User)
        .join(total_lines_sq, total_lines_sq.c.user_id == User.id)
        .outerjoin(ai_lines_sq, ai_lines_sq.c.user_id == User.id)
        .outerjoin(Department, Department.id == User.department_id)
        .where(User.department_id.in_(descendant_dept_ids))
        .where(total_expr > 0)
        .order_by(*_sort_columns(sort, ai_ratio_expr, ai_expr, total_expr, User.name))
    )
    rows = session.execute(query).all()
    if limit is not None:
        rows = rows[:limit]
    return [
        {
            "user_id": int(row.user_id),
            "user_name": row.user_name or "Unknown",
            "git_name": row.git_name,
            "department_id": row.department_id,
            "department_name": row.department_name,
            "total_lines": int(row.total_lines or 0),
            "ai_lines": int(row.ai_lines or 0),
        }
        for row in rows
    ]


def _path_level(path: str | None) -> int:
    if not path:
        return 0
    return len([segment for segment in path.split("/") if segment])
