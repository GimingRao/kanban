"""MCP service API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.domain.mcp import service as mcp_service
from app.domain.mcp.models import (
    MCPConfigCreate,
    MCPConfigListResponse,
    MCPConfigResponse,
    MCPConfigUpdate,
    MCPServiceCreate,
    MCPServiceListResponse,
    MCPServiceResponse,
    MCPServiceUpdate,
    MessageResponse,
)

router = APIRouter(prefix="/mcp", tags=["mcp"])


# ============================================================================
# MCP Service Endpoints
# ============================================================================


@router.get("/services", response_model=MCPServiceListResponse)
def get_mcp_services(
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    enabled_only: bool = Query(False, description="Only return enabled services"),
    service_type: str | None = Query(None, description="Filter by service type"),
    session: Session = Depends(get_db_session),
) -> MCPServiceListResponse:
    """获取MCP服务列表.

    返回分页的MCP服务列表，支持按服务类型和启用状态过滤.
    """
    return mcp_service.list_services(
        session=session,
        page=page,
        page_size=page_size,
        enabled_only=enabled_only,
        service_type=service_type,
    )


@router.post(
    "/services",
    response_model=MCPServiceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_mcp_service(
    service_data: MCPServiceCreate,
    session: Session = Depends(get_db_session),
) -> MCPServiceResponse:
    """创建新的MCP服务.

    创建一个新的MCP服务配置.
    """
    try:
        return mcp_service.create_service(session=session, service_data=service_data)
    except ValueError as exc:
        message = str(exc)
        if message == "service_name_exists":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Service name already exists",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=message,
        ) from exc


@router.get("/services/{service_id}", response_model=MCPServiceResponse)
def get_mcp_service(
    service_id: int = Path(..., ge=1, description="Service ID"),
    session: Session = Depends(get_db_session),
) -> MCPServiceResponse:
    """获取MCP服务详情.

    返回指定ID的MCP服务详细信息.
    """
    service = mcp_service.get_service(session=session, service_id=service_id)
    if service is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Service not found",
        )
    return service


@router.patch("/services/{service_id}", response_model=MCPServiceResponse)
def update_mcp_service(
    service_data: MCPServiceUpdate,
    service_id: int = Path(..., ge=1, description="Service ID"),
    session: Session = Depends(get_db_session),
) -> MCPServiceResponse:
    """更新MCP服务.

    更新指定ID的MCP服务配置.
    """
    try:
        service = mcp_service.update_service(
            session=session, service_id=service_id, service_data=service_data
        )
        if service is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Service not found",
            )
        return service
    except ValueError as exc:
        message = str(exc)
        if message == "service_name_exists":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Service name already exists",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=message,
        ) from exc


@router.delete("/services/{service_id}", response_model=MessageResponse)
def delete_mcp_service(
    service_id: int = Path(..., ge=1, description="Service ID"),
    session: Session = Depends(get_db_session),
) -> MessageResponse:
    """删除MCP服务.

    删除指定ID的MCP服务及其所有配置.
    """
    success = mcp_service.delete_service(session=session, service_id=service_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Service not found",
        )
    return MessageResponse(message="Service deleted successfully", id=service_id)


# ============================================================================
# MCP Configuration Endpoints
# ============================================================================


@router.get("/services/{service_id}/config", response_model=MCPConfigListResponse)
def get_mcp_service_configs(
    service_id: int = Path(..., ge=1, description="Service ID"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取MCP服务配置列表.

    返回指定服务的所有配置项.
    """
    try:
        items = mcp_service.list_service_configs(session=session, service_id=service_id)
        return {"items": items, "total": len(items)}
    except ValueError as exc:
        if str(exc) == "service_not_found":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Service not found",
            ) from exc
        raise


@router.post(
    "/services/{service_id}/config",
    response_model=MCPConfigResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_mcp_service_config(
    config_data: MCPConfigCreate,
    service_id: int = Path(..., ge=1, description="Service ID"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """为MCP服务添加配置.

    为指定服务添加一个新的配置项.
    """
    try:
        return mcp_service.create_service_config(
            session=session, service_id=service_id, config_data=config_data
        )
    except ValueError as exc:
        message = str(exc)
        if message == "service_not_found":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Service not found",
            ) from exc
        if message == "config_key_exists":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Configuration key already exists",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=message,
        ) from exc


@router.get("/services/{service_id}/config/{config_id}", response_model=MCPConfigResponse)
def get_mcp_service_config(
    service_id: int = Path(..., ge=1, description="Service ID"),
    config_id: int = Path(..., ge=1, description="Configuration ID"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取MCP服务配置详情.

    返回指定配置项的详细信息.
    """
    config = mcp_service.get_service_config(
        session=session, service_id=service_id, config_id=config_id
    )
    if config is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Configuration not found",
        )
    return config


@router.patch("/services/{service_id}/config/{config_id}", response_model=MCPConfigResponse)
def update_mcp_service_config(
    config_data: MCPConfigUpdate,
    service_id: int = Path(..., ge=1, description="Service ID"),
    config_id: int = Path(..., ge=1, description="Configuration ID"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """更新MCP服务配置.

    更新指定配置项的值或描述.
    """
    try:
        config = mcp_service.update_service_config(
            session=session,
            service_id=service_id,
            config_id=config_id,
            config_data=config_data,
        )
        if config is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Configuration not found",
            )
        return config
    except ValueError as exc:
        message = str(exc)
        if message == "config_key_exists":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Configuration key already exists",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=message,
        ) from exc


@router.delete("/services/{service_id}/config/{config_id}", response_model=MessageResponse)
def delete_mcp_service_config(
    service_id: int = Path(..., ge=1, description="Service ID"),
    config_id: int = Path(..., ge=1, description="Configuration ID"),
    session: Session = Depends(get_db_session),
) -> MessageResponse:
    """删除MCP服务配置.

    删除指定的配置项.
    """
    success = mcp_service.delete_service_config(
        session=session, service_id=service_id, config_id=config_id
    )
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Configuration not found",
        )
    return MessageResponse(message="Configuration deleted successfully", id=config_id)
