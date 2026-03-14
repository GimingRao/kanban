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
    PaginationInfo,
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
    page: int,
    page_size: int,
) -> dict[str, Any]:
    """Get department leaderboard data."""
    if parent_id is not None:
        dept = session.get(Department, parent_id)
        if dept is None:
            raise ValueError("department_not_found")

    start_date = date(year, month, 1)
    end_date = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)

    query_result = queries.get_department_leaderboard_data(
        session=session,
        repo_id=repo_id,
        parent_id=parent_id,
        level=level,
        sort=sort,
        start_date=start_date,
        end_date=end_date,
        page=page,
        page_size=page_size,
    )

    total = query_result["total"]
    raw_rows = query_result["rows"]
    rank_offset = (page - 1) * page_size

    items: list[DepartmentLeaderboardItem] = []
    for idx, row in enumerate(raw_rows):
        total_lines = row["total_lines"]
        ai_lines = row["ai_lines"]
        ai_ratio = row["ai_ratio"] / 100 if total_lines > 0 else 0.0
        human_lines = total_lines - ai_lines
        path = row["path"]
        level_value = path.count("/") if path else 0
        items.append(
            DepartmentLeaderboardItem(
                rank=rank_offset + idx + 1,
                department=DepartmentInfo(
                    id=row["department_id"],
                    name=row["department_name"],
                    path=path,
                    level=level_value,
                ),
                metrics=MetricsInfo(
                    total_lines=total_lines,
                    ai_lines=ai_lines,
                    human_lines=human_lines,
                    ai_ratio=ai_ratio,
                ),
            )
        )

    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    period = f"{year}-{month:02d}"
    response = DepartmentLeaderboardResponse(
        view="department",
        period=period,
        sort=sort,
        items=items,
        pagination=PaginationInfo(
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        ),
    )
    return response.model_dump()


def get_user_leaderboard(
    session: Session,
    repo_id: int | None,
    department_id: int | None,
    sort: str,
    year: int,
    month: int,
    search: str | None,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    """Get user leaderboard data."""
    if department_id is not None:
        dept = session.get(Department, department_id)
        if dept is None:
            raise ValueError("department_not_found")

    normalized_search = search.strip() if search is not None else None
    if normalized_search == "":
        normalized_search = None

    start_date = date(year, month, 1)
    end_date = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)

    query_result = queries.get_user_leaderboard_data(
        session=session,
        repo_id=repo_id,
        department_id=department_id,
        sort=sort,
        start_date=start_date,
        end_date=end_date,
        search=normalized_search,
        page=page,
        page_size=page_size,
    )

    total = query_result["total"]
    raw_rows = query_result["rows"]
    rank_offset = (page - 1) * page_size

    items: list[UserLeaderboardItem] = []
    for idx, row in enumerate(raw_rows):
        total_lines = row["total_lines"]
        ai_lines = row["ai_lines"]
        ai_ratio = row["ai_ratio"] / 100 if total_lines > 0 else 0.0
        human_lines = total_lines - ai_lines
        items.append(
            UserLeaderboardItem(
                rank=rank_offset + idx + 1,
                user=UserInfo(
                    id=row["user_id"],
                    name=row["name"] or "Unknown",
                    git_name=row["git_name"],
                    department=DepartmentRef(
                        id=row["dept_id"] if row["dept_id"] is not None else None,
                        name=row["dept_name"] or "N/A",
                    ),
                ),
                metrics=MetricsInfo(
                    total_lines=total_lines,
                    ai_lines=ai_lines,
                    human_lines=human_lines,
                    ai_ratio=ai_ratio,
                ),
            )
        )

    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    period = f"{year}-{month:02d}"
    response = UserLeaderboardResponse(
        view="user",
        period=period,
        sort=sort,
        items=items,
        pagination=PaginationInfo(
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        ),
    )
    return response.model_dump()