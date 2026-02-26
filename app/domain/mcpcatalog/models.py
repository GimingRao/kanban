"""MCP Catalog domain models."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class McpBase(BaseModel):
    """Base MCP model with common fields."""

    name: str = Field(..., description="MCP名称", min_length=1, max_length=255)
    slug: str = Field(..., description="URL友好的唯一标识符", min_length=1, max_length=100)
    description: str | None = Field(None, description="MCP描述")
    version: str | None = Field(None, description="版本号", max_length=50)
    author: str | None = Field(None, description="作者", max_length=255)
    repository_url: str | None = Field(None, description="仓库URL", max_length=512)
    homepage_url: str | None = Field(None, description="主页URL", max_length=512)
    license: str | None = Field(None, description="许可证", max_length=100)


class McpCreate(McpBase):
    """Model for creating a new MCP."""

    display_order: int = Field(0, description="显示顺序", ge=0)
    skill_ids: list[int] = Field(default_factory=list, description="关联的技能ID列表")


class McpUpdate(BaseModel):
    """Model for updating an existing MCP."""

    name: str | None = Field(None, description="MCP名称", min_length=1, max_length=255)
    slug: str | None = Field(None, description="URL友好的唯一标识符", min_length=1, max_length=100)
    description: str | None = Field(None, description="MCP描述")
    version: str | None = Field(None, description="版本号", max_length=50)
    author: str | None = Field(None, description="作者", max_length=255)
    repository_url: str | None = Field(None, description="仓库URL", max_length=512)
    homepage_url: str | None = Field(None, description="主页URL", max_length=512)
    license: str | None = Field(None, description="许可证", max_length=100)
    is_active: bool | None = Field(None, description="是否启用")
    display_order: int | None = Field(None, description="显示顺序", ge=0)
    skill_ids: list[int] | None = Field(None, description="关联的技能ID列表")


class McpResponse(McpBase):
    """Model for MCP response."""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="MCP ID")
    is_active: bool = Field(..., description="是否启用")
    display_order: int = Field(..., description="显示顺序")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")


class McpDetailResponse(McpResponse):
    """Model for MCP detail response with skills."""

    skills: list[dict[str, Any]] = Field(default_factory=list, description="关联的技能列表")


class McpListResponse(BaseModel):
    """Model for MCP list response."""

    items: list[McpResponse] = Field(..., description="MCP列表")
    total: int = Field(..., description="总数")


class McpSkillRelation(BaseModel):
    """Model for MCP-skill relationship."""

    mcp_id: int = Field(..., description="MCP ID")
    skill_id: int = Field(..., description="技能ID")


class McpStatsResponse(BaseModel):
    """Model for MCP statistics response."""

    mcp_id: int = Field(..., description="MCP ID")
    mcp_name: str = Field(..., description="MCP名称")
    skill_count: int = Field(..., description="关联的技能数量")
