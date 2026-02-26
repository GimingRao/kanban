"""Skills domain models."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SkillBase(BaseModel):
    """Base skill model with common fields."""

    name: str = Field(..., description="技能名称", min_length=1, max_length=255)
    slug: str = Field(..., description="URL友好的唯一标识符", min_length=1, max_length=100)
    description: str | None = Field(None, description="技能描述")
    category: str | None = Field(None, description="技能分类", max_length=100)
    icon: str | None = Field(None, description="图标名称", max_length=100)
    color: str | None = Field(None, description="颜色代码", max_length=20)


class SkillCreate(SkillBase):
    """Model for creating a new skill."""

    display_order: int = Field(0, description="显示顺序", ge=0)


class SkillUpdate(BaseModel):
    """Model for updating an existing skill."""

    name: str | None = Field(None, description="技能名称", min_length=1, max_length=255)
    slug: str | None = Field(None, description="URL友好的唯一标识符", min_length=1, max_length=100)
    description: str | None = Field(None, description="技能描述")
    category: str | None = Field(None, description="技能分类", max_length=100)
    icon: str | None = Field(None, description="图标名称", max_length=100)
    color: str | None = Field(None, description="颜色代码", max_length=20)
    is_active: bool | None = Field(None, description="是否启用")
    display_order: int | None = Field(None, description="显示顺序", ge=0)


class SkillResponse(SkillBase):
    """Model for skill response."""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="技能ID")
    is_active: bool = Field(..., description="是否启用")
    display_order: int = Field(..., description="显示顺序")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")


class SkillListResponse(BaseModel):
    """Model for skill list response."""

    items: list[SkillResponse] = Field(..., description="技能列表")
    total: int = Field(..., description="总数")


class UserSkillBase(BaseModel):
    """Base user skill model."""

    skill_id: int = Field(..., description="技能ID")
    proficiency_level: int = Field(..., description="熟练度等级 (1-5)", ge=1, le=5)
    years_of_experience: int = Field(0, description="工作年限", ge=0)


class UserSkillCreate(UserSkillBase):
    """Model for creating a user skill."""

    last_used_at: datetime | None = Field(None, description="最后使用时间")


class UserSkillUpdate(BaseModel):
    """Model for updating a user skill."""

    proficiency_level: int | None = Field(None, description="熟练度等级 (1-5)", ge=1, le=5)
    years_of_experience: int | None = Field(None, description="工作年限", ge=0)
    last_used_at: datetime | None = Field(None, description="最后使用时间")


class UserSkillResponse(UserSkillBase):
    """Model for user skill response."""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="用户技能ID")
    user_id: int = Field(..., description="用户ID")
    skill: SkillResponse = Field(..., description="技能信息")
    last_used_at: datetime | None = Field(None, description="最后使用时间")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")


class UserSkillListResponse(BaseModel):
    """Model for user skill list response."""

    items: list[UserSkillResponse] = Field(..., description="用户技能列表")
    total: int = Field(..., description="总数")


class SkillStatsResponse(BaseModel):
    """Model for skill statistics response."""

    skill_id: int = Field(..., description="技能ID")
    skill_name: str = Field(..., description="技能名称")
    category: str | None = Field(None, description="技能分类")
    user_count: int = Field(..., description="拥有该技能的用户数量")
    avg_proficiency: float = Field(..., description="平均熟练度")
