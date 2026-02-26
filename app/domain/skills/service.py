"""Skills domain service."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import Skill, UserSkill
from app.domain.skills import models, queries


def create_skill(session: Session, data: models.SkillCreate) -> dict[str, Any]:
    """Create a new skill.

    Args:
        session: Database session
        data: Skill creation data

    Returns:
        Created skill data

    Raises:
        ValueError: If slug already exists
    """
    # Check if slug already exists
    existing_stmt = queries.get_skills_query(session).where(Skill.slug == data.slug)
    existing = session.execute(existing_stmt).scalar_one_or_none()
    if existing is not None:
        raise ValueError("slug_already_exists")

    skill = Skill(
        name=data.name,
        slug=data.slug,
        description=data.description,
        category=data.category,
        icon=data.icon,
        color=data.color,
        is_active=True,
        display_order=data.display_order,
    )
    session.add(skill)
    session.commit()
    session.refresh(skill)

    return _skill_to_dict(skill)


def get_skill(session: Session, skill_id: int) -> dict[str, Any]:
    """Get a skill by ID.

    Args:
        session: Database session
        skill_id: Skill ID

    Returns:
        Skill data

    Raises:
        ValueError: If skill not found
    """
    skill = session.get(Skill, skill_id)
    if skill is None:
        raise ValueError("skill_not_found")
    return _skill_to_dict(skill)


def list_skills(
    session: Session,
    category: str | None = None,
    is_active: bool | None = None,
    search: str | None = None,
    skip: int = 0,
    limit: int = 100,
) -> dict[str, Any]:
    """List skills with optional filters.

    Args:
        session: Database session
        category: Filter by category
        is_active: Filter by active status
        search: Search in name and description
        skip: Number of records to skip
        limit: Maximum number of records to return

    Returns:
        Dictionary with items and total count
    """
    query = queries.get_skills_query(session, category=category, is_active=is_active, search=search)

    # Get total count
    count_stmt = select(Skill.id)
    if category is not None:
        count_stmt = count_stmt.where(Skill.category == category)
    if is_active is not None:
        count_stmt = count_stmt.where(Skill.is_active == is_active)
    if search:
        search_pattern = f"%{search}%"
        count_stmt = count_stmt.where(
            (Skill.name.ilike(search_pattern)) | (Skill.description.ilike(search_pattern))
        )
    total = len(session.execute(count_stmt).scalars().all())

    # Apply pagination and ordering
    query = query.order_by(Skill.display_order, Skill.name).offset(skip).limit(limit)

    items = session.execute(query).scalars().all()

    return {
        "items": [_skill_to_dict(item) for item in items],
        "total": total,
    }


def update_skill(session: Session, skill_id: int, data: models.SkillUpdate) -> dict[str, Any]:
    """Update a skill.

    Args:
        session: Database session
        skill_id: Skill ID
        data: Skill update data

    Returns:
        Updated skill data

    Raises:
        ValueError: If skill not found or slug already exists
    """
    skill = session.get(Skill, skill_id)
    if skill is None:
        raise ValueError("skill_not_found")

    update_data = data.model_dump(exclude_unset=True)

    # Check if slug is being changed and if new slug already exists
    if "slug" in update_data and update_data["slug"] != skill.slug:
        existing = session.execute(
            select(Skill).where(Skill.slug == update_data["slug"])
        ).scalar_one_or_none()
        if existing is not None:
            raise ValueError("slug_already_exists")

    for field, value in update_data.items():
        setattr(skill, field, value)

    skill.updated_at = datetime.utcnow()
    session.commit()
    session.refresh(skill)

    return _skill_to_dict(skill)


def delete_skill(session: Session, skill_id: int) -> None:
    """Delete a skill.

    Args:
        session: Database session
        skill_id: Skill ID

    Raises:
        ValueError: If skill not found
    """
    skill = session.get(Skill, skill_id)
    if skill is None:
        raise ValueError("skill_not_found")

    session.delete(skill)
    session.commit()


def create_user_skill(session: Session, user_id: int, data: models.UserSkillCreate) -> dict[str, Any]:
    """Create a new user-skill relationship.

    Args:
        session: Database session
        user_id: User ID
        data: User skill creation data

    Returns:
        Created user skill data

    Raises:
        ValueError: If user not found, skill not found, or relationship already exists
    """
    # Check if user exists
    user = queries.get_user_by_id(session, user_id)
    if user is None:
        raise ValueError("user_not_found")

    # Check if skill exists
    if not queries.check_skill_exists(session, data.skill_id):
        raise ValueError("skill_not_found")

    # Check if relationship already exists
    if queries.check_user_skill_exists(session, user_id, data.skill_id):
        raise ValueError("user_skill_already_exists")

    user_skill = UserSkill(
        user_id=user_id,
        skill_id=data.skill_id,
        proficiency_level=data.proficiency_level,
        years_of_experience=data.years_of_experience,
        last_used_at=data.last_used_at,
    )
    session.add(user_skill)
    session.commit()
    session.refresh(user_skill)

    return _user_skill_to_dict(session, user_skill)


def get_user_skill(session: Session, user_id: int, skill_id: int) -> dict[str, Any]:
    """Get a user-skill relationship.

    Args:
        session: Database session
        user_id: User ID
        skill_id: Skill ID

    Returns:
        User skill data

    Raises:
        ValueError: If relationship not found
    """
    stmt = select(UserSkill).where(UserSkill.user_id == user_id, UserSkill.skill_id == skill_id)
    user_skill = session.execute(stmt).scalar_one_or_none()
    if user_skill is None:
        raise ValueError("user_skill_not_found")
    return _user_skill_to_dict(session, user_skill)


def list_user_skills(
    session: Session,
    user_id: int | None = None,
    skill_id: int | None = None,
    min_proficiency: int | None = None,
    skip: int = 0,
    limit: int = 100,
) -> dict[str, Any]:
    """List user skills with optional filters.

    Args:
        session: Database session
        user_id: Filter by user ID
        skill_id: Filter by skill ID
        min_proficiency: Filter by minimum proficiency level
        skip: Number of records to skip
        limit: Maximum number of records to return

    Returns:
        Dictionary with items and total count
    """
    query = queries.get_user_skills_query(
        session, user_id=user_id, skill_id=skill_id, min_proficiency=min_proficiency
    )

    # Get total count
    count_stmt = select(UserSkill.id)
    if user_id is not None:
        count_stmt = count_stmt.where(UserSkill.user_id == user_id)
    if skill_id is not None:
        count_stmt = count_stmt.where(UserSkill.skill_id == skill_id)
    if min_proficiency is not None:
        count_stmt = count_stmt.where(UserSkill.proficiency_level >= min_proficiency)
    total = len(session.execute(count_stmt).scalars().all())

    # Apply pagination and ordering
    query = query.order_by(UserSkill.proficiency_level.desc()).offset(skip).limit(limit)

    items = session.execute(query).scalars().all()

    return {
        "items": [_user_skill_to_dict(session, item) for item in items],
        "total": total,
    }


def update_user_skill(
    session: Session, user_id: int, skill_id: int, data: models.UserSkillUpdate
) -> dict[str, Any]:
    """Update a user-skill relationship.

    Args:
        session: Database session
        user_id: User ID
        skill_id: Skill ID
        data: User skill update data

    Returns:
        Updated user skill data

    Raises:
        ValueError: If relationship not found
    """
    stmt = select(UserSkill).where(UserSkill.user_id == user_id, UserSkill.skill_id == skill_id)
    user_skill = session.execute(stmt).scalar_one_or_none()
    if user_skill is None:
        raise ValueError("user_skill_not_found")

    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(user_skill, field, value)

    user_skill.updated_at = datetime.utcnow()
    session.commit()
    session.refresh(user_skill)

    return _user_skill_to_dict(session, user_skill)


def delete_user_skill(session: Session, user_id: int, skill_id: int) -> None:
    """Delete a user-skill relationship.

    Args:
        session: Database session
        user_id: User ID
        skill_id: Skill ID

    Raises:
        ValueError: If relationship not found
    """
    stmt = select(UserSkill).where(UserSkill.user_id == user_id, UserSkill.skill_id == skill_id)
    user_skill = session.execute(stmt).scalar_one_or_none()
    if user_skill is None:
        raise ValueError("user_skill_not_found")

    session.delete(user_skill)
    session.commit()


def get_skill_statistics(session: Session, skill_id: int) -> dict[str, Any]:
    """Get statistics for a specific skill.

    Args:
        session: Database session
        skill_id: Skill ID

    Returns:
        Statistics data

    Raises:
        ValueError: If skill not found
    """
    stats = queries.get_skill_statistics(session, skill_id)
    if stats is None:
        raise ValueError("skill_not_found")
    return stats


def get_skill_categories(session: Session) -> list[str]:
    """Get all distinct skill categories.

    Args:
        session: Database session

    Returns:
        List of category names
    """
    return queries.get_skill_categories(session)


def _skill_to_dict(skill: Skill) -> dict[str, Any]:
    """Convert Skill model to dictionary.

    Args:
        skill: Skill model

    Returns:
        Dictionary representation
    """
    return {
        "id": skill.id,
        "name": skill.name,
        "slug": skill.slug,
        "description": skill.description,
        "category": skill.category,
        "icon": skill.icon,
        "color": skill.color,
        "is_active": skill.is_active,
        "display_order": skill.display_order,
        "created_at": skill.created_at,
        "updated_at": skill.updated_at,
    }


def _user_skill_to_dict(session: Session, user_skill: UserSkill) -> dict[str, Any]:
    """Convert UserSkill model to dictionary with related skill data.

    Args:
        session: Database session
        user_skill: UserSkill model

    Returns:
        Dictionary representation
    """
    skill_dict = _skill_to_dict(user_skill.skill)
    return {
        "id": user_skill.id,
        "user_id": user_skill.user_id,
        "skill_id": user_skill.skill_id,
        "skill": skill_dict,
        "proficiency_level": user_skill.proficiency_level,
        "years_of_experience": user_skill.years_of_experience,
        "last_used_at": user_skill.last_used_at,
        "created_at": user_skill.created_at,
        "updated_at": user_skill.updated_at,
    }
