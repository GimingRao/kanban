"""MCP Catalog API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.domain.mcpcatalog import models, service

router = APIRouter(prefix="/mcps", tags=["mcps"])


# ============= MCP Catalog Management Endpoints =============


@router.post("", response_model=models.McpDetailResponse, status_code=201)
def create_mcp(
    data: models.McpCreate,
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """创建新的MCP目录条目。

    在MCP目录中创建一个新的条目，用于管理和发现可用的MCP工具/服务器。

    - **name**: MCP名称
    - **slug**: URL友好的唯一标识符
    - **description**: MCP描述（可选）
    - **version**: 版本号（可选）
    - **author**: 作者（可选）
    - **repository_url**: 仓库URL（可选）
    - **homepage_url**: 主页URL（可选）
    - **license**: 许可证（可选）
    - **display_order**: 显示顺序
    - **skill_ids**: 关联的技能ID列表
    """
    try:
        return service.create_mcp(db, data)
    except ValueError as exc:
        message = str(exc)
        if message == "slug_already_exists":
            raise HTTPException(status_code=400, detail="Slug already exists") from exc
        if message.startswith("invalid_skill_ids"):
            raise HTTPException(status_code=400, detail=message) from exc
        raise HTTPException(status_code=400, detail=message) from exc


@router.get("", response_model=models.McpListResponse)
def list_mcps(
    is_active: bool | None = Query(None, description="按启用状态筛选"),
    search: str | None = Query(None, description="在名称、描述和作者中搜索"),
    skip: int = Query(0, ge=0, description="跳过的记录数"),
    limit: int = Query(100, ge=1, le=100, description="返回的最大记录数"),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取MCP目录列表。

    支持按启用状态筛选和关键词搜索。
    """
    return service.list_mcps(
        db,
        is_active=is_active,
        search=search,
        skip=skip,
        limit=limit,
    )


@router.get("/{mcp_id}", response_model=models.McpDetailResponse)
def get_mcp(
    mcp_id: int = Path(..., ge=1, description="MCP ID"),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取MCP详情。

    根据MCP ID获取完整的MCP信息，包括关联的技能。
    """
    try:
        return service.get_mcp(db, mcp_id)
    except ValueError as exc:
        if str(exc) == "mcp_not_found":
            raise HTTPException(status_code=404, detail="MCP not found") from exc
        raise


@router.get("/{mcp_id}/stats", response_model=models.McpStatsResponse)
def get_mcp_statistics(
    mcp_id: int = Path(..., ge=1, description="MCP ID"),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取MCP统计信息。

    返回指定MCP的统计数据，包括关联的技能数量。
    """
    try:
        return service.get_mcp_statistics(db, mcp_id)
    except ValueError as exc:
        if str(exc) == "mcp_not_found":
            raise HTTPException(status_code=404, detail="MCP not found") from exc
        raise


@router.patch("/{mcp_id}", response_model=models.McpDetailResponse)
def update_mcp(
    data: models.McpUpdate,
    mcp_id: int = Path(..., ge=1, description="MCP ID"),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """更新MCP信息。

    部分更新MCP信息，只更新提供的字段。可以更新关联的技能列表。
    """
    try:
        return service.update_mcp(db, mcp_id, data)
    except ValueError as exc:
        message = str(exc)
        if message == "mcp_not_found":
            raise HTTPException(status_code=404, detail="MCP not found") from exc
        if message == "slug_already_exists":
            raise HTTPException(status_code=400, detail="Slug already exists") from exc
        if message.startswith("invalid_skill_ids"):
            raise HTTPException(status_code=400, detail=message) from exc
        raise HTTPException(status_code=400, detail=message) from exc


@router.delete("/{mcp_id}")
def delete_mcp(
    mcp_id: int = Path(..., ge=1, description="MCP ID"),
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """删除MCP目录条目。

    删除指定的MCP及其关联的所有技能关系。
    """
    try:
        service.delete_mcp(db, mcp_id)
    except ValueError as exc:
        if str(exc) == "mcp_not_found":
            raise HTTPException(status_code=404, detail="MCP not found") from exc
        raise

    return {"deleted": True, "id": mcp_id}
