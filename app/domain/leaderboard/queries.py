"""Leaderboard domain queries."""

from datetime import date
from typing import Any

from sqlalchemy import Float, and_, cast, case, desc, func, literal, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.models import CommitStat, DailyStat, Department, User


def _month_range_filter(column: Any, start_date: date, end_date: date) -> Any:
    """Build year/month range filter compatible with current logic."""
    return and_(
        func.extract("year", column) == start_date.year,
        func.extract("month", column) >= start_date.month,
        func.extract("month", column) <= end_date.month,
    )


def get_department_leaderboard_data(
    session: Session,
    repo_id: int | None,
    parent_id: int | None,
    level: int | None,
    sort: str,
    start_date: date,
    end_date: date,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    """Query department leaderboard data with total count and paging."""
    dept_query = select(Department.id)

    if parent_id is not None:
        dept_query = dept_query.where(Department.parent_id == parent_id)

    if level is not None:
        if level == 2:
            parent = aliased(Department)
            dept_query = dept_query.join(parent, Department.parent_id == parent.id).where(
                parent.parent_id.is_(None)
            )
        elif level == 3:
            parent = aliased(Department)
            grandparent = aliased(Department)
            dept_query = (
                dept_query.join(parent, Department.parent_id == parent.id)
                .join(grandparent, parent.parent_id == grandparent.id)
                .where(grandparent.parent_id.is_(None))
            )
        else:
            return {"total": 0, "rows": []}


    dept_ids = session.execute(dept_query).scalars().all()
    if not dept_ids:
        return {"total": 0, "rows": []}

    total_lines_subq = (
        select(
            DailyStat.user_id,
            func.sum(DailyStat.added).label("total_lines"),
        )
        .where(_month_range_filter(DailyStat.day, start_date, end_date))
    )
    if repo_id is not None:
        total_lines_subq = total_lines_subq.where(DailyStat.repo_id == repo_id)
    total_lines_cte = total_lines_subq.group_by(DailyStat.user_id).subquery()

    ai_lines_subq = (
        select(
            CommitStat.user_id,
            func.sum(CommitStat.ai_generated_lines).label("ai_lines"),
        )
        .where(_month_range_filter(CommitStat.committed_at, start_date, end_date))
    )
    if repo_id is not None:
        ai_lines_subq = ai_lines_subq.where(CommitStat.repo_id == repo_id)
    ai_lines_cte = ai_lines_subq.group_by(CommitStat.user_id).subquery()

    target_dept = aliased(Department)
    descendant_dept = aliased(Department)

    total_sum_expr = func.coalesce(func.sum(total_lines_cte.c.total_lines), 0)
    ai_sum_expr = func.coalesce(func.sum(ai_lines_cte.c.ai_lines), 0)
    ai_ratio_expr = case(
        (
            total_sum_expr > 0,
            ai_sum_expr.cast(Float) / func.nullif(total_sum_expr, 0).cast(Float),
        ),
        else_=cast(literal("0"), Float),
    )

    base_query = (
        select(
            target_dept.id,
            target_dept.name,
            target_dept.path,
            target_dept.parent_id,
            total_sum_expr.label("total_lines"),
            ai_sum_expr.label("ai_lines"),
        )
        .select_from(target_dept)
        .outerjoin(
            descendant_dept,
            or_(
                descendant_dept.id == target_dept.id,
                descendant_dept.parent_id == target_dept.id,
            ),
        )
        .outerjoin(User, User.department_id == descendant_dept.id)
        .outerjoin(total_lines_cte, total_lines_cte.c.user_id == User.id)
        .outerjoin(ai_lines_cte, ai_lines_cte.c.user_id == User.id)
        .where(target_dept.id.in_(dept_ids))
        .group_by(target_dept.id, target_dept.name, target_dept.path, target_dept.parent_id)
        .having(total_sum_expr > 0)
    )

    if sort == "ai_ratio":
        sorted_query = base_query.order_by(desc(ai_ratio_expr), target_dept.id.asc())
    elif sort == "ai_lines":
        sorted_query = base_query.order_by(desc(ai_sum_expr), target_dept.id.asc())
    else:
        sorted_query = base_query.order_by(desc(total_sum_expr), target_dept.id.asc())

    total_query = select(func.count()).select_from(base_query.subquery())
    total = session.execute(total_query).scalar_one()

    offset = (page - 1) * page_size
    rows = session.execute(sorted_query.offset(offset).limit(page_size)).all()

    formatted_rows = [
        {
            "department_id": row.id,
            "department_name": row.name,
            "path": row.path,
            "parent_id": row.parent_id,
            "total_lines": int(row.total_lines or 0),
            "ai_lines": int(row.ai_lines or 0),
            "ai_ratio": round((float(row.ai_lines or 0) / float(row.total_lines) * 100), 2),
        }
        for row in rows
    ]

    return {"total": total, "rows": formatted_rows}


def get_user_leaderboard_data(
    session: Session,
    repo_id: int | None,
    department_id: int | None,
    sort: str,
    start_date: date,
    end_date: date,
    search: str | None,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    """Query user leaderboard data with search, total count and paging."""
    user_query = select(User.id)

    if department_id is not None:
        dept = session.get(Department, department_id)
        if dept is None:
            return {"total": 0, "rows": []}
        descendant_dept_ids = select(Department.id).where(Department.path.like(f"{dept.path}%"))
        user_query = user_query.where(User.department_id.in_(descendant_dept_ids))

    if search is not None:
        like_pattern = f"%{search}%"
        user_query = user_query.where(
            or_(User.name.ilike(like_pattern), User.username.ilike(like_pattern))
        )

    user_ids = session.execute(user_query).scalars().all()
    if not user_ids:
        return {"total": 0, "rows": []}

    total_lines_subq = (
        select(
            DailyStat.user_id,
            func.sum(DailyStat.added).label("total_lines"),
            func.sum(DailyStat.commits_count).label("commits_count"),
        )
        .where(DailyStat.user_id.in_(user_ids))
        .where(_month_range_filter(DailyStat.day, start_date, end_date))
    )
    if repo_id is not None:
        total_lines_subq = total_lines_subq.where(DailyStat.repo_id == repo_id)
    total_lines_cte = total_lines_subq.group_by(DailyStat.user_id).subquery()

    ai_lines_subq = (
        select(
            CommitStat.user_id,
            func.sum(CommitStat.ai_generated_lines).label("ai_lines"),
        )
        .where(CommitStat.user_id.in_(user_ids))
        .where(_month_range_filter(CommitStat.committed_at, start_date, end_date))
    )
    if repo_id is not None:
        ai_lines_subq = ai_lines_subq.where(CommitStat.repo_id == repo_id)
    ai_lines_cte = ai_lines_subq.group_by(CommitStat.user_id).subquery()

    total_expr = func.coalesce(total_lines_cte.c.total_lines, 0)
    ai_expr = func.coalesce(ai_lines_cte.c.ai_lines, 0)
    ai_ratio_expr = case(
        (
            total_expr > 0,
            ai_expr.cast(Float) / func.nullif(total_expr, 0).cast(Float),
        ),
        else_=cast(literal("0"), Float),
    )

    base_query = (
        select(
            User.id,
            User.gitlab_user_id,
            User.name,
            User.username,
            Department.id.label("dept_id"),
            Department.name.label("dept_name"),
            total_expr.label("total_lines"),
            ai_expr.label("ai_lines"),
            func.coalesce(total_lines_cte.c.commits_count, 0).label("commits_count"),
        )
        .select_from(User)
        .outerjoin(Department, User.department_id == Department.id)
        .outerjoin(total_lines_cte, total_lines_cte.c.user_id == User.id)
        .outerjoin(ai_lines_cte, ai_lines_cte.c.user_id == User.id)
        .where(User.id.in_(user_ids))
        .where(total_expr > 0)
    )

    if sort == "ai_ratio":
        sorted_query = base_query.order_by(desc(ai_ratio_expr), User.id.asc())
    elif sort == "ai_lines":
        sorted_query = base_query.order_by(desc(ai_expr), User.id.asc())
    else:
        sorted_query = base_query.order_by(desc(total_expr), User.id.asc())

    total_query = select(func.count()).select_from(base_query.subquery())
    total = session.execute(total_query).scalar_one()

    offset = (page - 1) * page_size
    rows = session.execute(sorted_query.offset(offset).limit(page_size)).all()

    formatted_rows = [
        {
            "user_id": row.id,
            "gitlab_user_id": row.gitlab_user_id,
            "name": row.name,
            "username": row.username,
            "dept_id": row.dept_id,
            "dept_name": row.dept_name,
            "total_lines": int(row.total_lines or 0),
            "ai_lines": int(row.ai_lines or 0),
            "ai_ratio": round((float(row.ai_lines or 0) / float(row.total_lines) * 100), 2),
            "commits_count": int(row.commits_count or 0),
        }
        for row in rows
    ]

    return {"total": total, "rows": formatted_rows}
