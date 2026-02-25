"""Leaderboard domain queries."""

from datetime import date
from typing import Any

from sqlalchemy import and_, case, desc, func, literal, select, Float, cast
from sqlalchemy.orm import Session

from app.core.models import CommitStat, DailyStat, Department, Repo, User


def get_department_leaderboard_data(
    session: Session,
    repo_id: int | None,
    parent_id: int | None,
    level: int | None,
    sort: str,
    start_date: date,
    end_date: date,
    limit: int,
) -> list[dict[str, Any]]:
    """Query department leaderboard data with aggregated metrics.

    Args:
        session: Database session
        repo_id: Filter by repository ID (None for all repos)
        parent_id: Filter by parent department ID (None for root/all)
        level: Filter by department level based on path depth (None for all levels)
        sort: Sort field - 'ai_ratio', 'ai_lines', or 'total_lines'
        start_date: Start date for filtering statistics
        end_date: End date for filtering statistics
        limit: Maximum number of results to return

    Returns:
        List of dictionaries containing department info and metrics
    """
    # Base query for departments with optional filters
    dept_query = select(Department)

    # Filter by parent_id if specified
    if parent_id is not None:
        dept_query = dept_query.where(Department.parent_id == parent_id)

    # Filter by level if specified - calculate level from path
    # Path format is like "/1/2/3" where each number is a department ID
    # Level is the number of segments in the path
    if level is not None:
        # Calculate level by counting '/' characters in path
        dept_query = dept_query.where(
            func.length(Department.path) - func.length(func.replace(Department.path, literal("/"), literal(""))) == level
        )

    departments = session.execute(dept_query).scalars().all()

    if not departments:
        return []

    # Get department IDs for filtering
    dept_ids = [dept.id for dept in departments]

    # Subquery for total lines from DailyStat
    total_lines_subq = (
        select(
            DailyStat.user_id,
            func.sum(DailyStat.added).label("total_lines"),
        )
        .join(User, DailyStat.user_id == User.id)
        .where(User.department_id.in_(dept_ids))
        .where(
            and_(
                func.extract("year", DailyStat.day) == start_date.year,
                func.extract("month", DailyStat.day) >= start_date.month,
                func.extract("month", DailyStat.day) <= end_date.month,
            )
        )
    )

    if repo_id is not None:
        total_lines_subq = total_lines_subq.where(DailyStat.repo_id == repo_id)

    total_lines_subq = total_lines_subq.group_by(DailyStat.user_id)

    # Subquery for AI lines from CommitStat
    ai_lines_subq = (
        select(
            CommitStat.user_id,
            func.sum(CommitStat.ai_generated_lines).label("ai_lines"),
        )
        .join(User, CommitStat.user_id == User.id)
        .where(User.department_id.in_(dept_ids))
        .where(
            and_(
                func.extract("year", CommitStat.committed_at) == start_date.year,
                func.extract("month", CommitStat.committed_at) >= start_date.month,
                func.extract("month", CommitStat.committed_at) <= end_date.month,
            )
        )
    )

    if repo_id is not None:
        ai_lines_subq = ai_lines_subq.where(CommitStat.repo_id == repo_id)

    ai_lines_subq = ai_lines_subq.group_by(CommitStat.user_id)

    # Main query aggregating by department
    total_lines_cte = total_lines_subq.subquery()
    ai_lines_cte = ai_lines_subq.subquery()

    # Join User to get department_id for each user's stats
    user_dept_stmt = select(User.id, User.department_id).where(User.department_id.in_(dept_ids))
    user_dept_cte = user_dept_stmt.subquery()

    # Aggregate by department
    agg_query = (
        select(
            Department.id,
            Department.name,
            Department.path,
            Department.parent_id,
            func.coalesce(func.sum(total_lines_cte.c.total_lines), 0).label("total_lines"),
            func.coalesce(func.sum(ai_lines_cte.c.ai_lines), 0).label("ai_lines"),
        )
        .select_from(Department)
        .outerjoin(user_dept_cte, user_dept_cte.c.department_id == Department.id)
        .outerjoin(total_lines_cte, total_lines_cte.c.user_id == user_dept_cte.c.id)
        .outerjoin(ai_lines_cte, ai_lines_cte.c.user_id == user_dept_cte.c.id)
        .where(Department.id.in_(dept_ids))
        .group_by(Department.id, Department.name, Department.path, Department.parent_id)
    )

    # Add sorting based on sort parameter
    if sort == "ai_ratio":
        # Sort by AI ratio: ai_lines / NULLIF(total_lines, 0)
        agg_query = agg_query.order_by(
            desc(
                case(
                    (func.coalesce(func.sum(total_lines_cte.c.total_lines), 0) > 0,
                     func.coalesce(func.sum(ai_lines_cte.c.ai_lines), 0).cast(float) /
                     func.nullif(func.coalesce(func.sum(total_lines_cte.c.total_lines), 0), 0).cast(float)),
                    else_=cast(literal("0"), Float),
                )
            )
        )
    elif sort == "ai_lines":
        agg_query = agg_query.order_by(desc(func.coalesce(func.sum(ai_lines_cte.c.ai_lines), 0)))
    elif sort == "total_lines":
        agg_query = agg_query.order_by(desc(func.coalesce(func.sum(total_lines_cte.c.total_lines), 0)))
    else:
        # Default sort by total_lines
        agg_query = agg_query.order_by(desc(func.coalesce(func.sum(total_lines_cte.c.total_lines), 0)))

    # Apply limit
    agg_query = agg_query.limit(limit)

    # Execute query
    results = session.execute(agg_query).all()

    # Format results
    formatted_results = []
    for row in results:
        total = row.total_lines or 0
        ai = row.ai_lines or 0
        ai_ratio = (ai / total * 100) if total > 0 else 0.0

        formatted_results.append(
            {
                "department_id": row.id,
                "department_name": row.name,
                "path": row.path,
                "parent_id": row.parent_id,
                "total_lines": total,
                "ai_lines": ai,
                "ai_ratio": round(ai_ratio, 2),
            }
        )

    return formatted_results


def get_user_leaderboard_data(
    session: Session,
    repo_id: int | None,
    department_id: int | None,
    sort: str,
    start_date: date,
    end_date: date,
    limit: int,
) -> list[dict[str, Any]]:
    """Query user leaderboard data with aggregated metrics.

    Args:
        session: Database session
        repo_id: Filter by repository ID (None for all repos)
        department_id: Filter by department ID (None for all departments)
        sort: Sort field - 'ai_ratio', 'ai_lines', or 'total_lines'
        start_date: Start date for filtering statistics
        end_date: End date for filtering statistics
        limit: Maximum number of results to return

    Returns:
        List of dictionaries containing user info and metrics
    """
    # Build base query for users with optional department filter
    user_query = select(User.id)

    if department_id is not None:
        # Get the department to find its descendants
        dept = session.get(Department, department_id)
        if dept is None:
            return []

        # Find all descendant departments (children and their descendants)
        # Filter by path starting with the department's path followed by '/'
        descendant_dept_ids = (
            select(Department.id)
            .where(Department.path.like(f"{dept.path}%"))
        )
        user_query = user_query.where(User.department_id.in_(descendant_dept_ids))

    users = session.execute(user_query).scalars().all()

    if not users:
        return []

    # Get user IDs for filtering
    user_ids = [user.id for user in users]

    # Subquery for total lines from DailyStat
    total_lines_subq = (
        select(
            DailyStat.user_id,
            func.sum(DailyStat.added).label("total_lines"),
            func.sum(DailyStat.commits_count).label("commits_count"),
        )
        .where(DailyStat.user_id.in_(user_ids))
        .where(
            and_(
                func.extract("year", DailyStat.day) == start_date.year,
                func.extract("month", DailyStat.day) >= start_date.month,
                func.extract("month", DailyStat.day) <= end_date.month,
            )
        )
    )

    if repo_id is not None:
        total_lines_subq = total_lines_subq.where(DailyStat.repo_id == repo_id)

    total_lines_subq = total_lines_subq.group_by(DailyStat.user_id)

    # Subquery for AI lines from CommitStat
    ai_lines_subq = (
        select(
            CommitStat.user_id,
            func.sum(CommitStat.ai_generated_lines).label("ai_lines"),
        )
        .where(CommitStat.user_id.in_(user_ids))
        .where(
            and_(
                func.extract("year", CommitStat.committed_at) == start_date.year,
                func.extract("month", CommitStat.committed_at) >= start_date.month,
                func.extract("month", CommitStat.committed_at) <= end_date.month,
            )
        )
    )

    if repo_id is not None:
        ai_lines_subq = ai_lines_subq.where(CommitStat.repo_id == repo_id)

    ai_lines_subq = ai_lines_subq.group_by(CommitStat.user_id)

    # Create CTEs
    total_lines_cte = total_lines_subq.subquery()
    ai_lines_cte = ai_lines_subq.subquery()

    # Main query joining User with stats and Department
    main_query = (
        select(
            User.id,
            User.gitlab_user_id,
            User.name,
            User.username,
            Department.id.label("dept_id"),
            Department.name.label("dept_name"),
            func.coalesce(total_lines_cte.c.total_lines, 0).label("total_lines"),
            func.coalesce(ai_lines_cte.c.ai_lines, 0).label("ai_lines"),
            func.coalesce(total_lines_cte.c.commits_count, 0).label("commits_count"),
        )
        .select_from(User)
        .outerjoin(Department, User.department_id == Department.id)
        .outerjoin(total_lines_cte, total_lines_cte.c.user_id == User.id)
        .outerjoin(ai_lines_cte, ai_lines_cte.c.user_id == User.id)
        .where(User.id.in_(user_ids))
    )

    # Add sorting based on sort parameter
    if sort == "ai_ratio":
        # Sort by AI ratio: ai_lines / NULLIF(total_lines, 0)
        main_query = main_query.order_by(
            desc(
                case(
                    (func.coalesce(total_lines_cte.c.total_lines, 0) > 0,
                     func.coalesce(ai_lines_cte.c.ai_lines, 0).cast(float) /
                     func.nullif(func.coalesce(total_lines_cte.c.total_lines, 0), 0).cast(float)),
                    else_=cast(literal("0"), Float),
                )
            )
        )
    elif sort == "ai_lines":
        main_query = main_query.order_by(desc(func.coalesce(ai_lines_cte.c.ai_lines, 0)))
    elif sort == "total_lines":
        main_query = main_query.order_by(desc(func.coalesce(total_lines_cte.c.total_lines, 0)))
    else:
        # Default sort by total_lines
        main_query = main_query.order_by(desc(func.coalesce(total_lines_cte.c.total_lines, 0)))

    # Apply limit
    main_query = main_query.limit(limit)

    # Execute query
    results = session.execute(main_query).all()

    # Format results
    formatted_results = []
    for row in results:
        total = row.total_lines or 0
        ai = row.ai_lines or 0
        ai_ratio = (ai / total * 100) if total > 0 else 0.0

        formatted_results.append(
            {
                "user_id": row.id,
                "gitlab_user_id": row.gitlab_user_id,
                "name": row.name,
                "username": row.username,
                "dept_id": row.dept_id,
                "dept_name": row.dept_name,
                "total_lines": total,
                "ai_lines": ai,
                "ai_ratio": round(ai_ratio, 2),
                "commits_count": row.commits_count or 0,
            }
        )

    return formatted_results
