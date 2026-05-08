"""Commits domain queries."""

from datetime import date
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.models import CommitStat, Department, Repo, User
from app.domain.departments import service as departments_service
from app.utils import to_app_timezone


def get_commits_by_department(
    session: Session,
    repo_id: int,
    department_id: int,
    start_date: date,
    end_date: date,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    """Query commits by department with pagination.

    Args:
        session: Database session
        repo_id: Repository ID (-1 for all repositories)
        department_id: Department ID (-1 for unassigned users)
        start_date: Start date for filtering commits
        end_date: End date for filtering commits
        page: Page number (1-indexed)
        page_size: Number of items per page

    Returns:
        Dictionary containing:
            - items: List of commit records with user, department, and repo info
            - total: Total number of commits matching filter
            - page: Current page number
            - page_size: Items per page
    """
    # Get subdepartment IDs for department
    subdept_ids = departments_service.get_subdepartment_ids(session, department_id)

    # Build user filter condition
    if department_id == -1:
        # Unassigned users
        user_filter = User.department_id.is_(None)
    elif not subdept_ids:
        # Department not found or no subdepartments
        return {"items": [], "total": 0, "page": page, "page_size": page_size}
    else:
        user_filter = User.department_id.in_(subdept_ids)

    # Build repo filter condition
    if repo_id == -1:
        # All repositories - no repo filter needed
        repo_filter = True
    else:
        # Validate repo exists
        repo = session.get(Repo, repo_id)
        if repo is None:
            return {"items": [], "total": 0, "page": page, "page_size": page_size}
        repo_filter = CommitStat.repo_id == repo_id

    # Calculate offset for pagination
    offset = (page - 1) * page_size

    # Build base query with joins
    base_query = (
        select(
            CommitStat.id.label("commit_id"),
            CommitStat.commit_url,
            CommitStat.message,
            CommitStat.committed_at,
            CommitStat.additions,
            CommitStat.files_changed,
            CommitStat.ai_generated_lines,
            User.id.label("user_id"),
            User.git_name,
            User.name.label("user_name"),
            Department.id.label("dept_id"),
            Department.name.label("dept_name"),
            Repo.id.label("repo_id"),
            Repo.name.label("repo_name"),
            Repo.web_url,
        )
        .join(User, CommitStat.user_id == User.id)
        .outerjoin(Department, User.department_id == Department.id)
        .join(Repo, CommitStat.repo_id == Repo.id)
        .where(
            and_(
                user_filter,
                repo_filter,
                CommitStat.committed_at >= start_date,
                CommitStat.committed_at < end_date,
                CommitStat.is_deleted == False,
            )
        )
    )

    # Get total count
    count_query = select(func.count()).select_from(base_query.subquery())
    total = session.execute(count_query).scalar_one() or 0

    # Get paginated results
    paginated_query = base_query.order_by(CommitStat.committed_at.desc()).offset(
        offset
    ).limit(page_size)

    results = session.execute(paginated_query).all()

    # Format results
    items = []
    for row in results:
        ai_lines = int(row.ai_generated_lines or 0)
        additions = int(row.additions or 0)
        human_lines = additions - ai_lines
        ai_ratio = round(ai_lines / additions * 100, 2) if additions > 0 else 0.0

        items.append(
            {
                "commit": {
                    "id": int(row.commit_id),
                    "url": row.commit_url,
                    "message": row.message or "",
                    "committed_at": to_app_timezone(row.committed_at),
                },
                "user": {
                    "id": int(row.user_id),
                    "name": row.user_name or "",
                    "git_name": row.git_name,
                    "department": {
                        "id": int(row.dept_id) if row.dept_id is not None else -1,
                        "name": row.dept_name or "未分配部门",
                    },
                },
                "repo": {
                    "id": int(row.repo_id),
                    "name": row.repo_name,
                    "web_url": row.web_url or "",
                },
                "stats": {
                    "additions": additions,
                    "files_changed": int(row.files_changed or 0),
                    "ai_lines": ai_lines,
                    "human_lines": human_lines,
                    "ai_ratio": ai_ratio,
                },
            }
        )

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def get_commits_by_repo(
    session: Session,
    repo_id: int,
    department_id: int | None,
    start_date: date,
    end_date: date,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    """Query commits by repository with pagination.

    Args:
        session: Database session
        repo_id: Repository ID to filter by
        department_id: Optional department ID for additional filtering (-1 for unassigned users, None for all)
        start_date: Start date for filtering commits
        end_date: End date for filtering commits
        page: Page number (1-indexed)
        page_size: Number of items per page

    Returns:
        Dictionary containing:
            - items: List of commit records with user, department, and repo info
            - total: Total number of commits matching filter
            - page: Current page number
            - page_size: Items per page
    """
    # Validate repo exists
    repo = session.get(Repo, repo_id)
    if repo is None:
        return {"items": [], "total": 0, "page": page, "page_size": page_size}

    # Build repo filter condition
    repo_filter = CommitStat.repo_id == repo_id

    # Build user filter condition based on department_id
    if department_id is None:
        # All users - no department filter needed
        user_filter = True
    elif department_id == -1:
        # Unassigned users only
        user_filter = User.department_id.is_(None)
    else:
        # Get subdepartment IDs for department
        subdept_ids = departments_service.get_subdepartment_ids(session, department_id)
        if not subdept_ids:
            # Department not found or no subdepartments
            return {"items": [], "total": 0, "page": page, "page_size": page_size}
        user_filter = User.department_id.in_(subdept_ids)

    # Calculate offset for pagination
    offset = (page - 1) * page_size

    # Build base query with joins
    base_query = (
        select(
            CommitStat.id.label("commit_id"),
            CommitStat.commit_url,
            CommitStat.message,
            CommitStat.committed_at,
            CommitStat.additions,
            CommitStat.files_changed,
            CommitStat.ai_generated_lines,
            User.id.label("user_id"),
            User.git_name,
            User.name.label("user_name"),
            Department.id.label("dept_id"),
            Department.name.label("dept_name"),
            Repo.id.label("repo_id"),
            Repo.name.label("repo_name"),
            Repo.web_url,
        )
        .join(User, CommitStat.user_id == User.id)
        .outerjoin(Department, User.department_id == Department.id)
        .join(Repo, CommitStat.repo_id == Repo.id)
        .where(
            and_(
                repo_filter,
                user_filter,
                CommitStat.committed_at >= start_date,
                CommitStat.committed_at < end_date,
                CommitStat.is_deleted == False,
            )
        )
    )

    # Get total count
    count_query = select(func.count()).select_from(base_query.subquery())
    total = session.execute(count_query).scalar_one() or 0

    # Get paginated results
    paginated_query = base_query.order_by(CommitStat.committed_at.desc()).offset(
        offset
    ).limit(page_size)

    results = session.execute(paginated_query).all()

    # Format results
    items = []
    for row in results:
        ai_lines = int(row.ai_generated_lines or 0)
        additions = int(row.additions or 0)
        human_lines = additions - ai_lines
        ai_ratio = round(ai_lines / additions * 100, 2) if additions > 0 else 0.0

        items.append(
            {
                "commit": {
                    "id": int(row.commit_id),
                    "url": row.commit_url,
                    "message": row.message or "",
                    "committed_at": to_app_timezone(row.committed_at),
                },
                "user": {
                    "id": int(row.user_id),
                    "name": row.user_name or "",
                    "git_name": row.git_name,
                    "department": {
                        "id": int(row.dept_id) if row.dept_id is not None else -1,
                        "name": row.dept_name or "未分配部门",
                    },
                },
                "repo": {
                    "id": int(row.repo_id),
                    "name": row.repo_name,
                    "web_url": row.web_url or "",
                },
                "stats": {
                    "additions": additions,
                    "files_changed": int(row.files_changed or 0),
                    "ai_lines": ai_lines,
                    "human_lines": human_lines,
                    "ai_ratio": ai_ratio,
                },
            }
        )

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def get_commits_by_user(
    session: Session,
    repo_id: int,
    user_id: int,
    start_date: date,
    end_date: date,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    """Query commits by user with pagination.

    Args:
        session: Database session
        repo_id: Repository ID (-1 for all repositories)
        user_id: User ID to filter by
        start_date: Start date for filtering commits
        end_date: End date for filtering commits
        page: Page number (1-indexed)
        page_size: Number of items per page

    Returns:
        Dictionary containing:
            - items: List of commit records with user, department, and repo info
            - total: Total number of commits matching filter
            - page: Current page number
            - page_size: Items per page
    """
    # Build repo filter condition
    if repo_id == -1:
        repo_filter = True
    else:
        repo = session.get(Repo, repo_id)
        if repo is None:
            return {"items": [], "total": 0, "page": page, "page_size": page_size}
        repo_filter = CommitStat.repo_id == repo_id

    # Validate user exists
    user = session.get(User, user_id)
    if user is None:
        return {"items": [], "total": 0, "page": page, "page_size": page_size}

    # Calculate offset for pagination
    offset = (page - 1) * page_size

    # Build base query with joins
    base_query = (
        select(
            CommitStat.id.label("commit_id"),
            CommitStat.commit_url,
            CommitStat.message,
            CommitStat.committed_at,
            CommitStat.additions,
            CommitStat.files_changed,
            CommitStat.ai_generated_lines,
            User.id.label("user_id"),
            User.git_name,
            User.name.label("user_name"),
            Department.id.label("dept_id"),
            Department.name.label("dept_name"),
            Repo.id.label("repo_id"),
            Repo.name.label("repo_name"),
            Repo.web_url,
        )
        .join(User, CommitStat.user_id == User.id)
        .outerjoin(Department, User.department_id == Department.id)
        .join(Repo, CommitStat.repo_id == Repo.id)
        .where(
            and_(
                repo_filter,
                User.id == user_id,
                CommitStat.committed_at >= start_date,
                CommitStat.committed_at < end_date,
                CommitStat.is_deleted == False,
            )
        )
    )

    # Get total count
    count_query = select(func.count()).select_from(base_query.subquery())
    total = session.execute(count_query).scalar_one() or 0

    # Get paginated results
    paginated_query = base_query.order_by(CommitStat.committed_at.desc()).offset(
        offset
    ).limit(page_size)

    results = session.execute(paginated_query).all()

    # Format results
    items = []
    for row in results:
        ai_lines = int(row.ai_generated_lines or 0)
        additions = int(row.additions or 0)
        human_lines = additions - ai_lines
        ai_ratio = round(ai_lines / additions * 100, 2) if additions > 0 else 0.0

        items.append(
            {
                "commit": {
                    "id": int(row.commit_id),
                    "url": row.commit_url,
                    "message": row.message or "",
                    "committed_at": to_app_timezone(row.committed_at),
                },
                "user": {
                    "id": int(row.user_id),
                    "name": row.user_name or "",
                    "git_name": row.git_name,
                    "department": {
                        "id": int(row.dept_id) if row.dept_id is not None else -1,
                        "name": row.dept_name or "未分配部门",
                    },
                },
                "repo": {
                    "id": int(row.repo_id),
                    "name": row.repo_name,
                    "web_url": row.web_url or "",
                },
                "stats": {
                    "additions": additions,
                    "files_changed": int(row.files_changed or 0),
                    "ai_lines": ai_lines,
                    "human_lines": human_lines,
                    "ai_ratio": ai_ratio,
                },
            }
        )

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }
