"""MCP Catalog domain service."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import Mcp, McpSkill
from app.domain.mcpcatalog import models, queries


def create_mcp(session: Session, data: models.McpCreate) -> dict[str, Any]:
    """Create a new MCP.

    Args:
        session: Database session
        data: MCP creation data

    Returns:
        Created MCP data

    Raises:
        ValueError: If slug already exists or skill IDs are invalid
    """
    # Check if slug already exists
    if queries.check_mcp_slug_exists(session, data.slug):
        raise ValueError("slug_already_exists")

    # Validate skill IDs
    if data.skill_ids:
        existing_skill_ids = queries.check_skills_exist(session, data.skill_ids)
        invalid_ids = set(data.skill_ids) - existing_skill_ids
        if invalid_ids:
            raise ValueError(f"invalid_skill_ids: {invalid_ids}")

    mcp = Mcp(
        name=data.name,
        slug=data.slug,
        description=data.description,
        version=data.version,
        author=data.author,
        repository_url=data.repository_url,
        homepage_url=data.homepage_url,
        license=data.license,
        is_active=True,
        display_order=data.display_order,
    )
    session.add(mcp)
    session.flush()  # Get the ID before creating relationships

    # Create skill associations
    if data.skill_ids:
        for skill_id in data.skill_ids:
            session.add(McpSkill(mcp_id=mcp.id, skill_id=skill_id))

    session.commit()
    session.refresh(mcp)

    return _mcp_to_dict(mcp, include_skills=True)


def get_mcp(session: Session, mcp_id: int) -> dict[str, Any]:
    """Get an MCP by ID.

    Args:
        session: Database session
        mcp_id: MCP ID

    Returns:
        MCP data

    Raises:
        ValueError: If MCP not found
    """
    mcp = session.get(Mcp, mcp_id)
    if mcp is None:
        raise ValueError("mcp_not_found")
    return _mcp_to_dict(mcp, include_skills=True)


def list_mcps(
    session: Session,
    is_active: bool | None = None,
    search: str | None = None,
    skip: int = 0,
    limit: int = 100,
) -> dict[str, Any]:
    """List MCPs with optional filters.

    Args:
        session: Database session
        is_active: Filter by active status
        search: Search in name, description, and author
        skip: Number of records to skip
        limit: Maximum number of records to return

    Returns:
        Dictionary with items and total count
    """
    query = queries.get_mcps_query(session, is_active=is_active, search=search)

    # Get total count
    count_stmt = select(Mcp.id)
    if is_active is not None:
        count_stmt = count_stmt.where(Mcp.is_active == is_active)
    if search:
        search_pattern = f"%{search}%"
        count_stmt = count_stmt.where(
            (Mcp.name.ilike(search_pattern))
            | (Mcp.description.ilike(search_pattern))
            | (Mcp.author.ilike(search_pattern))
        )
    total = len(session.execute(count_stmt).scalars().all())

    # Apply pagination and ordering
    query = query.order_by(Mcp.display_order, Mcp.name).offset(skip).limit(limit)

    items = session.execute(query).scalars().all()

    return {
        "items": [_mcp_to_dict(item, include_skills=False) for item in items],
        "total": total,
    }


def update_mcp(session: Session, mcp_id: int, data: models.McpUpdate) -> dict[str, Any]:
    """Update an MCP.

    Args:
        session: Database session
        mcp_id: MCP ID
        data: MCP update data

    Returns:
        Updated MCP data

    Raises:
        ValueError: If MCP not found, slug already exists, or skill IDs are invalid
    """
    mcp = session.get(Mcp, mcp_id)
    if mcp is None:
        raise ValueError("mcp_not_found")

    update_data = data.model_dump(exclude_unset=True, exclude={"skill_ids"})

    # Check if slug is being changed and if new slug already exists
    skill_ids = update_data.pop("skill_ids", None) if "skill_ids" in update_data else None
    if data.skill_ids is not None:
        skill_ids = data.skill_ids

    if "slug" in update_data and update_data["slug"] != mcp.slug:
        if queries.check_mcp_slug_exists(session, update_data["slug"], exclude_id=mcp_id):
            raise ValueError("slug_already_exists")

    # Validate skill IDs if provided
    if skill_ids is not None:
        existing_skill_ids = queries.check_skills_exist(session, skill_ids)
        invalid_ids = set(skill_ids) - existing_skill_ids
        if invalid_ids:
            raise ValueError(f"invalid_skill_ids: {invalid_ids}")

    for field, value in update_data.items():
        setattr(mcp, field, value)

    mcp.updated_at = datetime.utcnow()

    # Update skill associations if provided
    if skill_ids is not None:
        queries.set_mcp_skills(session, mcp_id, skill_ids)

    session.commit()
    session.refresh(mcp)

    return _mcp_to_dict(mcp, include_skills=True)


def delete_mcp(session: Session, mcp_id: int) -> None:
    """Delete an MCP.

    Args:
        session: Database session
        mcp_id: MCP ID

    Raises:
        ValueError: If MCP not found
    """
    mcp = session.get(Mcp, mcp_id)
    if mcp is None:
        raise ValueError("mcp_not_found")

    session.delete(mcp)
    session.commit()


def get_mcp_statistics(session: Session, mcp_id: int) -> dict[str, Any]:
    """Get statistics for a specific MCP.

    Args:
        session: Database session
        mcp_id: MCP ID

    Returns:
        Statistics data

    Raises:
        ValueError: If MCP not found
    """
    stats = queries.get_mcp_statistics(session, mcp_id)
    if stats is None:
        raise ValueError("mcp_not_found")
    return stats


def _mcp_to_dict(mcp: Mcp, include_skills: bool = False) -> dict[str, Any]:
    """Convert Mcp model to dictionary.

    Args:
        mcp: Mcp model
        include_skills: Whether to include associated skills

    Returns:
        Dictionary representation
    """
    result = {
        "id": mcp.id,
        "name": mcp.name,
        "slug": mcp.slug,
        "description": mcp.description,
        "version": mcp.version,
        "author": mcp.author,
        "repository_url": mcp.repository_url,
        "homepage_url": mcp.homepage_url,
        "license": mcp.license,
        "is_active": mcp.is_active,
        "display_order": mcp.display_order,
        "created_at": mcp.created_at,
        "updated_at": mcp.updated_at,
    }

    if include_skills:
        from app.domain.skills.service import _skill_to_dict
        from sqlalchemy.orm import object_session

        skills = queries.get_mcp_skills(object_session(mcp) or mcp, mcp.id)  # type: ignore
        result["skills"] = [_skill_to_dict(skill) for skill in skills]

    return result
