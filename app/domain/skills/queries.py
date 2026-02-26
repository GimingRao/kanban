"""Skills domain queries."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.models import Skill, User, UserSkill


def get_skills_query(
    session: Session,
    category: str | None = None,
    is_active: bool | None = None,
    search: str | None = None,
):
    """Build query for fetching skills with optional filters.

    Args:
        session: Database session
        category: Filter by category
        is_active: Filter by active status
        search: Search in name and description

    Returns:
        SQLAlchemy query
    """
    query = select(Skill)

    if category is not None:
        query = query.where(Skill.category == category)

    if is_active is not None:
        query = query.where(Skill.is_active == is_active)

    if search:
        search_pattern = f"%{search}%"
        query = query.where(
            (Skill.name.ilike(search_pattern)) | (Skill.description.ilike(search_pattern))
        )

    return query


def get_user_skills_query(
    session: Session,
    user_id: int | None = None,
    skill_id: int | None = None,
    min_proficiency: int | None = None,
):
    """Build query for fetching user skills with optional filters.

    Args:
        session: Database session
        user_id: Filter by user ID
        skill_id: Filter by skill ID
        min_proficiency: Filter by minimum proficiency level

    Returns:
        SQLAlchemy query
    """
    query = select(UserSkill)

    if user_id is not None:
        query = query.where(UserSkill.user_id == user_id)

    if skill_id is not None:
        query = query.where(UserSkill.skill_id == skill_id)

    if min_proficiency is not None:
        query = query.where(UserSkill.proficiency_level >= min_proficiency)

    return query


def get_skill_categories(session: Session) -> list[str]:
    """Get all distinct skill categories.

    Args:
        session: Database session

    Returns:
        List of category names
    """
    stmt = select(Skill.category).where(Skill.category.isnot(None)).distinct().order_by(Skill.category)
    result = session.execute(stmt).scalars().all()
    return [cat for cat in result if cat]


def get_skill_statistics(session: Session, skill_id: int) -> dict[str, Any] | None:
    """Get statistics for a specific skill.

    Args:
        session: Database session
        skill_id: Skill ID

    Returns:
        Dictionary with statistics or None if skill not found
    """
    skill = session.get(Skill, skill_id)
    if skill is None:
        return None

    # Count users with this skill
    user_count_stmt = select(func.count(UserSkill.id)).where(UserSkill.skill_id == skill_id)
    user_count = session.execute(user_count_stmt).scalar() or 0

    # Calculate average proficiency
    avg_proficiency_stmt = select(func.avg(UserSkill.proficiency_level)).where(
        UserSkill.skill_id == skill_id
    )
    avg_proficiency = session.execute(avg_proficiency_stmt).scalar() or 0.0

    return {
        "skill_id": skill_id,
        "skill_name": skill.name,
        "category": skill.category,
        "user_count": user_count,
        "avg_proficiency": float(avg_proficiency),
    }


def check_skill_exists(session: Session, skill_id: int) -> bool:
    """Check if a skill exists.

    Args:
        session: Database session
        skill_id: Skill ID

    Returns:
        True if skill exists, False otherwise
    """
    return session.get(Skill, skill_id) is not None


def check_user_skill_exists(session: Session, user_id: int, skill_id: int) -> bool:
    """Check if a user-skill relationship exists.

    Args:
        session: Database session
        user_id: User ID
        skill_id: Skill ID

    Returns:
        True if relationship exists, False otherwise
    """
    stmt = select(UserSkill.id).where(
        UserSkill.user_id == user_id, UserSkill.skill_id == skill_id
    )
    return session.execute(stmt).first() is not None


def get_user_by_id(session: Session, user_id: int) -> User | None:
    """Get user by ID.

    Args:
        session: Database session
        user_id: User ID

    Returns:
        User object or None
    """
    return session.get(User, user_id)


def get_skills_by_ids(session: Session, skill_ids: list[int]) -> list[Skill]:
    """Get skills by IDs.

    Args:
        session: Database session
        skill_ids: List of skill IDs

    Returns:
        List of Skill objects
    """
    if not skill_ids:
        return []
    stmt = select(Skill).where(Skill.id.in_(skill_ids))
    return list(session.execute(stmt).scalars().all())
