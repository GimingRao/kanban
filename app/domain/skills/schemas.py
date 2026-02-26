"""Skills domain schemas for request/response.

This module provides schema definitions used by the API layer.
The schemas are aliases to the Pydantic models defined in models.py.
"""

from __future__ import annotations

from app.domain.skills.models import (
    SkillBase,
    SkillCreate,
    SkillUpdate,
    SkillResponse,
    SkillListResponse,
    UserSkillBase,
    UserSkillCreate,
    UserSkillUpdate,
    UserSkillResponse,
    UserSkillListResponse,
    SkillStatsResponse,
)

__all__ = [
    "SkillBase",
    "SkillCreate",
    "SkillUpdate",
    "SkillResponse",
    "SkillListResponse",
    "UserSkillBase",
    "UserSkillCreate",
    "UserSkillUpdate",
    "UserSkillResponse",
    "UserSkillListResponse",
    "SkillStatsResponse",
]
