"""Leaderboard domain service."""

from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.core.models import Department
from app.domain.leaderboard import queries
from app.domain.leaderboard.models import (
    DepartmentInfo,
    DepartmentLeaderboardItem,
    DepartmentLeaderboardResponse,
    DepartmentRef,
    MetricsInfo,
    UserInfo,
    UserLeaderboardItem,
    UserLeaderboardResponse,
)


def get_department_leaderboard(
    session: Session,
    repo_id: int | None,
    parent_id: int | None,
    level: int | None,
    sort: str,
    year: int,
    month: int,
    limit: int,
) -> dict[str, Any]:
    """Get department leaderboard data.

    Args:
        session: Database session
        repo_id: Filter by repository ID (None for all repos)
        parent_id: Filter by parent department ID (None for root/all)
        level: Filter by department level based on path depth (None for all levels)
        sort: Sort field - 'ai_ratio', 'ai_lines', or 'total_lines'
        year: Year for filtering statistics
        month: Month for filtering statistics
        limit: Maximum number of results to return

    Returns:
        Dictionary containing DepartmentLeaderboardResponse data

    Raises:
        ValueError: If parent_id is specified but department does not exist
    """
    # Validate department existence if parent_id is specified
    if parent_id is not None:
        dept = session.get(Department, parent_id)
        if dept is None:
            raise ValueError("department_not_found")

    # Calculate date range
    start_date = date(year, month, 1)

    # Calculate end_date as first day of next month
    if month == 12:
        end_date = date(year + 1, 1, 1)
    else:
        end_date = date(year, month + 1, 1)

    # Get raw data from queries
    raw_data = queries.get_department_leaderboard_data(
        session=session,
        repo_id=repo_id,
        parent_id=parent_id,
        level=level,
        sort=sort,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )

    # Convert raw data to response models
    items = []
    for idx, row in enumerate(raw_data, start=1):
        total_lines = row["total_lines"]
        ai_lines = row["ai_lines"]

        # Calculate AI ratio (already calculated in query, but we can recalculate if needed)
        ai_ratio = row["ai_ratio"] / 100 if total_lines > 0 else 0.0

        # Calculate human lines
        human_lines = total_lines - ai_lines

        # Calculate level from path (number of '/' characters)
        path = row["path"]
        level_value = path.count("/") if path else 0

        # Create department info
        department_info = DepartmentInfo(
            id=row["department_id"],
            name=row["department_name"],
            path=path,
            level=level_value,
        )

        # Create metrics info
        metrics_info = MetricsInfo(
            total_lines=total_lines,
            ai_lines=ai_lines,
            human_lines=human_lines,
            ai_ratio=ai_ratio,
        )

        # Create leaderboard item with rank
        item = DepartmentLeaderboardItem(
            rank=idx,
            department=department_info,
            metrics=metrics_info,
        )
        items.append(item)

    # Build period string for response
    period = f"{year}-{month:02d}"

    # Create and return response
    response = DepartmentLeaderboardResponse(
        view="department",
        period=period,
        sort=sort,
        items=items,
    )

    return response.model_dump()


def get_user_leaderboard(
    session: Session,
    repo_id: int | None,
    department_id: int | None,
    sort: str,
    year: int,
    month: int,
    limit: int,
) -> dict[str, Any]:
    """Get user leaderboard data.

    Args:
        session: Database session
        repo_id: Filter by repository ID (None for all repos)
        department_id: Filter by department ID (None for all departments)
        sort: Sort field - 'ai_ratio', 'ai_lines', or 'total_lines'
        year: Year for filtering statistics
        month: Month for filtering statistics
        limit: Maximum number of results to return

    Returns:
        Dictionary containing UserLeaderboardResponse data

    Raises:
        ValueError: If department_id is specified but department does not exist
    """
    # Validate department existence if department_id is specified
    if department_id is not None:
        dept = session.get(Department, department_id)
        if dept is None:
            raise ValueError("department_not_found")

    # Calculate date range
    start_date = date(year, month, 1)

    # Calculate end_date as first day of next month
    if month == 12:
        end_date = date(year + 1, 1, 1)
    else:
        end_date = date(year, month + 1, 1)

    # Get raw data from queries
    raw_data = queries.get_user_leaderboard_data(
        session=session,
        repo_id=repo_id,
        department_id=department_id,
        sort=sort,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )

    # Convert raw data to response models
    items = []
    for idx, row in enumerate(raw_data, start=1):
        total_lines = row["total_lines"]
        ai_lines = row["ai_lines"]

        # Calculate AI ratio (already calculated in query, but we can recalculate if needed)
        ai_ratio = row["ai_ratio"] / 100 if total_lines > 0 else 0.0

        # Calculate human lines
        human_lines = total_lines - ai_lines

        # Create department reference
        dept_ref = DepartmentRef(
            id=row["dept_id"] if row["dept_id"] is not None else None,
            name=row["dept_name"] or "N/A",
        )

        # Create user info
        user_info = UserInfo(
            id=row["user_id"],
            gitlab_user_id=row["gitlab_user_id"],
            name=row["name"] or "Unknown",
            username=row["username"],
            department=dept_ref,
        )

        # Create metrics info
        metrics_info = MetricsInfo(
            total_lines=total_lines,
            ai_lines=ai_lines,
            human_lines=human_lines,
            ai_ratio=ai_ratio,
        )

        # Create leaderboard item with rank
        item = UserLeaderboardItem(
            rank=idx,
            user=user_info,
            metrics=metrics_info,
        )
        items.append(item)

    # Build period string for response
    period = f"{year}-{month:02d}"

    # Create and return response
    response = UserLeaderboardResponse(
        view="user",
        period=period,
        sort=sort,
        items=items,
    )

    return response.model_dump()
