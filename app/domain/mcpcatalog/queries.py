"""MCP Catalog domain queries."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.models import Mcp, McpSkill, Skill


def get_mcps_query(
    session: Session,
    is_active: bool | None = None,
    search: str | None = None,
):
    """Build query for fetching MCPs with optional filters.

    Args:
        session: Database session
        is_active: Filter by active status
        search: Search in name and description

    Returns:
        SQLAlchemy query
    """
    query = select(Mcp)

    if is_active is not None:
        query = query.where(Mcp.is_active == is_active)

    if search:
        search_pattern = f"%{search}%"
        query = query.where(
            (Mcp.name.ilike(search_pattern))
            | (Mcp.description.ilike(search_pattern))
            | (Mcp.author.ilike(search_pattern))
        )

    return query


def check_mcp_exists(session: Session, mcp_id: int) -> bool:
    """Check if an MCP exists.

    Args:
        session: Database session
        mcp_id: MCP ID

    Returns:
        True if MCP exists, False otherwise
    """
    return session.get(Mcp, mcp_id) is not None


def check_mcp_slug_exists(session: Session, slug: str, exclude_id: int | None = None) -> bool:
    """Check if an MCP with given slug exists.

    Args:
        session: Database session
        slug: Slug to check
        exclude_id: ID to exclude from check (for updates)

    Returns:
        True if slug exists, False otherwise
    """
    stmt = select(Mcp.id).where(Mcp.slug == slug)
    if exclude_id is not None:
        stmt = stmt.where(Mcp.id != exclude_id)
    return session.execute(stmt).first() is not None


def get_mcp_skills(session: Session, mcp_id: int) -> list[Skill]:
    """Get all skills associated with an MCP.

    Args:
        session: Database session
        mcp_id: MCP ID

    Returns:
        List of Skill objects
    """
    stmt = (
        select(Skill)
        .join(McpSkill, McpSkill.skill_id == Skill.id)
        .where(McpSkill.mcp_id == mcp_id)
        .order_by(Skill.name)
    )
    return list(session.execute(stmt).scalars().all())


def set_mcp_skills(session: Session, mcp_id: int, skill_ids: list[int]) -> None:
    """Set the skills associated with an MCP.

    Args:
        session: Database session
        mcp_id: MCP ID
        skill_ids: List of skill IDs to associate

    This will replace all existing associations with the new list.
    """
    # Delete existing associations
    delete_stmt = select(McpSkill).where(McpSkill.mcp_id == mcp_id)
    existing_relations = session.execute(delete_stmt).scalars().all()
    for relation in existing_relations:
        session.delete(relation)

    # Add new associations
    for skill_id in skill_ids:
        relation = McpSkill(mcp_id=mcp_id, skill_id=skill_id)
        session.add(relation)


def get_mcp_statistics(session: Session, mcp_id: int) -> dict[str, Any] | None:
    """Get statistics for a specific MCP.

    Args:
        session: Database session
        mcp_id: MCP ID

    Returns:
        Dictionary with statistics or None if MCP not found
    """
    mcp = session.get(Mcp, mcp_id)
    if mcp is None:
        return None

    # Count associated skills
    skill_count_stmt = select(func.count(McpSkill.id)).where(McpSkill.mcp_id == mcp_id)
    skill_count = session.execute(skill_count_stmt).scalar() or 0

    return {
        "mcp_id": mcp_id,
        "mcp_name": mcp.name,
        "skill_count": skill_count,
    }


def check_skills_exist(session: Session, skill_ids: list[int]) -> set[int]:
    """Check which skill IDs exist.

    Args:
        session: Database session
        skill_ids: List of skill IDs to check

    Returns:
        Set of existing skill IDs
    """
    if not skill_ids:
        return set()
    stmt = select(Skill.id).where(Skill.id.in_(skill_ids))
    result = session.execute(stmt).scalars().all()
    return set(result)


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
