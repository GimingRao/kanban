"""Commits domain service."""

from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.domain.commits import models, queries


def get_commits_by_department(
    session: Session,
    repo_id: int,
    department_id: int,
    year: int,
    month: int,
    page: int,
    page_size: int,
) -> models.CommitsResponse:
    """Get commits by department for a specific month with pagination.

    Args:
        session: Database session
        repo_id: Repository ID (-1 for all repositories)
        department_id: Department ID (-1 for unassigned users)
        year: Year for filtering commits
        month: Month for filtering commits (1-12)
        page: Page number (1-indexed)
        page_size: Number of items per page

    Returns:
        CommitsResponse with paginated commit items
    """
    # Calculate date range for the specified month
    start_date = date(year, month, 1)

    # Calculate the first day of the next month
    if month == 12:
        end_date = date(year + 1, 1, 1)
    else:
        end_date = date(year, month + 1, 1)

    # Query commits
    result = queries.get_commits_by_department(
        session=session,
        repo_id=repo_id,
        department_id=department_id,
        start_date=start_date,
        end_date=end_date,
        page=page,
        page_size=page_size,
    )

    # Calculate total pages
    total = result["total"]
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0

    # Build period string
    period = f"{year}-{month:02d}"

    # Build response
    return models.CommitsResponse(
        view="department",
        period=period,
        pagination=models.PaginationInfo(
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        ),
        items=[models.CommitItem(**item) for item in result["items"]],
    )


def get_commits_by_repo(
    session: Session,
    repo_id: int,
    department_id: int | None,
    year: int,
    month: int,
    page: int,
    page_size: int,
) -> models.CommitsResponse:
    """Get commits by repository for a specific month with pagination.

    Args:
        session: Database session
        repo_id: Repository ID to filter by
        department_id: Optional department ID for additional filtering (-1 for unassigned users, None for all)
        year: Year for filtering commits
        month: Month for filtering commits (1-12)
        page: Page number (1-indexed)
        page_size: Number of items per page

    Returns:
        CommitsResponse with paginated commit items
    """
    # Calculate date range for the specified month
    start_date = date(year, month, 1)

    # Calculate the first day of the next month
    if month == 12:
        end_date = date(year + 1, 1, 1)
    else:
        end_date = date(year, month + 1, 1)

    # Query commits
    result = queries.get_commits_by_repo(
        session=session,
        repo_id=repo_id,
        department_id=department_id,
        start_date=start_date,
        end_date=end_date,
        page=page,
        page_size=page_size,
    )

    # Calculate total pages
    total = result["total"]
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0

    # Build period string
    period = f"{year}-{month:02d}"

    # Build response
    return models.CommitsResponse(
        view="repo",
        period=period,
        pagination=models.PaginationInfo(
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        ),
        items=[models.CommitItem(**item) for item in result["items"]],
    )


def get_commits_by_user(
    session: Session,
    repo_id: int,
    user_id: int,
    year: int,
    month: int,
    page: int,
    page_size: int,
) -> models.CommitsResponse:
    """Get commits by user for a specific month with pagination.

    Args:
        session: Database session
        repo_id: Repository ID (-1 for all repositories)
        user_id: User ID to filter by
        year: Year for filtering commits
        month: Month for filtering commits (1-12)
        page: Page number (1-indexed)
        page_size: Number of items per page

    Returns:
        CommitsResponse with paginated commit items
    """
    # Calculate date range for specified month
    start_date = date(year, month, 1)

    # Calculate first day of next month
    if month == 12:
        end_date = date(year + 1, 1, 1)
    else:
        end_date = date(year, month + 1, 1)

    # Query commits
    result = queries.get_commits_by_user(
        session=session,
        repo_id=repo_id,
        user_id=user_id,
        start_date=start_date,
        end_date=end_date,
        page=page,
        page_size=page_size,
    )

    # Calculate total pages
    total = result["total"]
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0

    # Build period string
    period = f"{year}-{month:02d}"

    # Build response
    return models.CommitsResponse(
        view="user",
        period=period,
        pagination=models.PaginationInfo(
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        ),
        items=[models.CommitItem(**item) for item in result["items"]],
    )
