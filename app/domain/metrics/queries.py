"""Metrics domain queries."""

from datetime import date
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.models import CommitStat, DailyStat, Department, Repo, User
from app.domain.departments import service as departments_service
from app.utils.workdays import count_workdays


def get_department_trend_data(
    session: Session,
    department_id: int,
    start_date: date,
    end_date: date,
) -> list[dict[str, Any]]:
    """Query department trend data aggregated by month.

    Args:
        session: Database session
        department_id: Department ID (-1 for unassigned users)
        start_date: Start date for filtering statistics
        end_date: End date for filtering statistics

    Returns:
        List of dictionaries containing monthly trend data with fields:
        - year: Year of the data point
        - month: Month of the data point
        - total_lines: Total lines of code added
        - ai_lines: AI-generated lines of code
        - human_lines: Human-written lines of code
        - commits_count: Total number of commits
        - active_users: Number of active users
        - workdays: Number of workdays in the month
    """
    # Get user IDs for the department and its subdepartments
    user_ids = _get_department_user_ids(session, department_id)

    if not user_ids:
        return []

    # Query DailyStat aggregated by month for total lines and active users
    year_expr = func.extract("year", DailyStat.day)
    month_expr = func.extract("month", DailyStat.day)

    daily_stat_query = (
        select(
            year_expr.label("year"),
            month_expr.label("month"),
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
        .group_by(year_expr, month_expr)
    )

    daily_stat_subq = daily_stat_query.subquery()

    # Query CommitStat aggregated by month for AI lines
    commit_year_expr = func.extract("year", CommitStat.committed_at)
    commit_month_expr = func.extract("month", CommitStat.committed_at)

    commit_stat_query = (
        select(
            commit_year_expr.label("year"),
            commit_month_expr.label("month"),
            func.coalesce(func.sum(CommitStat.ai_generated_lines), 0).label(
                "ai_lines"
            ),
        )
        .where(
            and_(
                CommitStat.user_id.in_(user_ids),
                CommitStat.committed_at >= start_date,
                CommitStat.committed_at < end_date,
            )
        )
        .group_by(commit_year_expr, commit_month_expr)
    )

    commit_stat_subq = commit_stat_query.subquery()

    # Join the two queries
    trend_query = (
        select(
            daily_stat_subq.c.year,
            daily_stat_subq.c.month,
            daily_stat_subq.c.total_lines,
            func.coalesce(commit_stat_subq.c.ai_lines, 0).label("ai_lines"),
            daily_stat_subq.c.commits_count,
            daily_stat_subq.c.active_users,
        )
        .select_from(daily_stat_subq)
        .outerjoin(
            commit_stat_subq,
            and_(
                daily_stat_subq.c.year == commit_stat_subq.c.year,
                daily_stat_subq.c.month == commit_stat_subq.c.month,
            ),
        )
        .order_by(daily_stat_subq.c.year.asc(), daily_stat_subq.c.month.asc())
    )

    results = session.execute(trend_query).all()

    # Format results with calculated fields
    trend_data = []
    for row in results:
        year = int(row.year)
        month = int(row.month)
        total_lines = int(row.total_lines or 0)
        ai_lines = int(row.ai_lines or 0)
        human_lines = total_lines - ai_lines
        commits_count = int(row.commits_count or 0)
        active_users = int(row.active_users or 0)
        workdays = count_workdays(year, month)

        trend_data.append(
            {
                "year": year,
                "month": month,
                "total_lines": total_lines,
                "ai_lines": ai_lines,
                "human_lines": human_lines,
                "commits_count": commits_count,
                "active_users": active_users,
                "workdays": workdays,
            }
        )

    return trend_data


def get_repo_trend_data(
    session: Session,
    repo_id: int,
    start_date: date,
    end_date: date,
) -> list[dict[str, Any]]:
    """Query repository trend data aggregated by month.

    Args:
        session: Database session
        repo_id: Repository ID (-1 for all repositories)
        start_date: Start date for filtering statistics
        end_date: End date for filtering statistics

    Returns:
        List of dictionaries containing monthly trend data with fields:
        - year: Year of the data point
        - month: Month of the data point
        - total_lines: Total lines of code added
        - ai_lines: AI-generated lines of code
        - human_lines: Human-written lines of code
        - commits_count: Total number of commits
        - active_users: Number of active users
        - workdays: Number of workdays in the month
    """
    # Build the repo filter condition
    if repo_id == -1:
        # All repositories - no repo filter needed
        repo_filter = True
    else:
        # Validate repo exists
        repo = session.get(Repo, repo_id)
        if repo is None:
            return []
        repo_filter = DailyStat.repo_id == repo_id

    # Query DailyStat aggregated by month for total lines and active users
    year_expr = func.extract("year", DailyStat.day)
    month_expr = func.extract("month", DailyStat.day)

    daily_stat_query = (
        select(
            year_expr.label("year"),
            month_expr.label("month"),
            func.coalesce(func.sum(DailyStat.added), 0).label("total_lines"),
            func.coalesce(func.sum(DailyStat.commits_count), 0).label("commits_count"),
            func.count(func.distinct(DailyStat.user_id)).label("active_users"),
        )
        .where(
            and_(
                repo_filter,
                DailyStat.day >= start_date,
                DailyStat.day < end_date,
            )
        )
        .group_by(year_expr, month_expr)
    )

    daily_stat_subq = daily_stat_query.subquery()

    # Build the repo filter for commit stats
    if repo_id == -1:
        commit_repo_filter = True
    else:
        commit_repo_filter = CommitStat.repo_id == repo_id

    # Query CommitStat aggregated by month for AI lines
    commit_year_expr = func.extract("year", CommitStat.committed_at)
    commit_month_expr = func.extract("month", CommitStat.committed_at)

    commit_stat_query = (
        select(
            commit_year_expr.label("year"),
            commit_month_expr.label("month"),
            func.coalesce(func.sum(CommitStat.ai_generated_lines), 0).label(
                "ai_lines"
            ),
        )
        .where(
            and_(
                commit_repo_filter,
                CommitStat.committed_at >= start_date,
                CommitStat.committed_at < end_date,
            )
        )
        .group_by(commit_year_expr, commit_month_expr)
    )

    commit_stat_subq = commit_stat_query.subquery()

    # Join the two queries
    trend_query = (
        select(
            daily_stat_subq.c.year,
            daily_stat_subq.c.month,
            daily_stat_subq.c.total_lines,
            func.coalesce(commit_stat_subq.c.ai_lines, 0).label("ai_lines"),
            daily_stat_subq.c.commits_count,
            daily_stat_subq.c.active_users,
        )
        .select_from(daily_stat_subq)
        .outerjoin(
            commit_stat_subq,
            and_(
                daily_stat_subq.c.year == commit_stat_subq.c.year,
                daily_stat_subq.c.month == commit_stat_subq.c.month,
            ),
        )
        .order_by(daily_stat_subq.c.year.asc(), daily_stat_subq.c.month.asc())
    )

    results = session.execute(trend_query).all()

    # Format results with calculated fields
    trend_data = []
    for row in results:
        year = int(row.year)
        month = int(row.month)
        total_lines = int(row.total_lines or 0)
        ai_lines = int(row.ai_lines or 0)
        human_lines = total_lines - ai_lines
        commits_count = int(row.commits_count or 0)
        active_users = int(row.active_users or 0)
        workdays = count_workdays(year, month)

        trend_data.append(
            {
                "year": year,
                "month": month,
                "total_lines": total_lines,
                "ai_lines": ai_lines,
                "human_lines": human_lines,
                "commits_count": commits_count,
                "active_users": active_users,
                "workdays": workdays,
            }
        )

    return trend_data


def _get_department_user_ids(session: Session, department_id: int) -> list[int]:
    """Get user IDs for a department and all its subdepartments.

    Args:
        session: Database session
        department_id: Department ID (-1 for unassigned users)

    Returns:
        List of user IDs belonging to the department and its subdepartments
    """
    if department_id == -1:
        # Get users without a department
        users = session.execute(
            select(User.id).where(User.department_id.is_(None))
        ).all()
        return [int(row.id) for row in users]

    # Get the department and its subdepartments
    dept = session.get(Department, department_id)
    if dept is None:
        return []

    # Get subdepartment IDs using the existing service function
    subdept_ids = departments_service.get_subdepartment_ids(session, department_id)

    # Get all user IDs from these departments
    user_ids = session.execute(
        select(User.id).where(User.department_id.in_(subdept_ids))
    ).all()

    return [int(row.id) for row in user_ids]
