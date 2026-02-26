"""MCP service management business logic."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.models import MCPConfig, MCPService
from app.domain.mcp.models import (
    MCPConfigCreate,
    MCPConfigResponse,
    MCPConfigUpdate,
    MCPServiceCreate,
    MCPServiceListResponse,
    MCPServiceResponse,
    MCPServiceUpdate,
)


def list_services(
    session: Session,
    page: int = 1,
    page_size: int = 20,
    enabled_only: bool = False,
    service_type: str | None = None,
) -> MCPServiceListResponse:
    """Get paginated list of MCP services.

    Args:
        session: Database session
        page: Page number (1-indexed)
        page_size: Number of items per page
        enabled_only: Only return enabled services
        service_type: Filter by service type

    Returns:
        Paginated list of MCP services
    """
    query = select(MCPService)

    if enabled_only:
        query = query.where(MCPService.enabled == True)  # noqa: E712

    if service_type:
        query = query.where(MCPService.service_type == service_type)

    # Get total count
    count_stmt = select(func.count()).select_from(query.subquery())
    total = session.execute(count_stmt).scalar_one()

    # Get paginated results
    query = query.order_by(MCPService.created_at.desc()).offset(
        (page - 1) * page_size
    ).limit(page_size)

    rows = session.execute(query).scalars().all()

    # Get config counts for each service
    service_ids = [row.id for row in rows]
    config_counts = {}
    if service_ids:
        config_stmt = (
            select(MCPConfig.service_id, func.count(MCPConfig.id))
            .where(MCPConfig.service_id.in_(service_ids))
            .group_by(MCPConfig.service_id)
        )
        for service_id, count in session.execute(config_stmt):
            config_counts[service_id] = count

    items = [
        MCPServiceResponse(
            id=row.id,
            name=row.name,
            description=row.description,
            service_type=row.service_type,
            command=row.command,
            args=row.args,
            url=row.url,
            enabled=row.enabled,
            timeout=row.timeout,
            created_at=row.created_at,
            updated_at=row.updated_at,
            config_count=config_counts.get(row.id, 0),
        )
        for row in rows
    ]

    return MCPServiceListResponse(items=items, total=total, page=page, page_size=page_size)


def get_service(session: Session, service_id: int) -> MCPServiceResponse | None:
    """Get a single MCP service by ID.

    Args:
        session: Database session
        service_id: Service ID

    Returns:
        MCP service response or None if not found
    """
    service = session.get(MCPService, service_id)
    if service is None:
        return None

    # Get config count
    config_count = session.execute(
        select(func.count()).where(MCPConfig.service_id == service_id)
    ).scalar_one()

    return MCPServiceResponse(
        id=service.id,
        name=service.name,
        description=service.description,
        service_type=service.service_type,
        command=service.command,
        args=service.args,
        url=service.url,
        enabled=service.enabled,
        timeout=service.timeout,
        created_at=service.created_at,
        updated_at=service.updated_at,
        config_count=config_count,
    )


def create_service(
    session: Session, service_data: MCPServiceCreate
) -> MCPServiceResponse:
    """Create a new MCP service.

    Args:
        session: Database session
        service_data: Service creation data

    Returns:
        Created MCP service response

    Raises:
        ValueError: If service name already exists
    """
    # Check for duplicate name
    existing = session.execute(
        select(MCPService.id).where(MCPService.name == service_data.name)
    ).first()
    if existing:
        raise ValueError("service_name_exists")

    # Create service
    service = MCPService(
        name=service_data.name,
        description=service_data.description,
        service_type=service_data.service_type,
        command=service_data.command,
        args=service_data.args,
        url=service_data.url,
        enabled=service_data.enabled,
        timeout=service_data.timeout,
    )

    session.add(service)
    session.flush()

    return MCPServiceResponse(
        id=service.id,
        name=service.name,
        description=service.description,
        service_type=service.service_type,
        command=service.command,
        args=service.args,
        url=service.url,
        enabled=service.enabled,
        timeout=service.timeout,
        created_at=service.created_at,
        updated_at=service.updated_at,
        config_count=0,
    )


def update_service(
    session: Session, service_id: int, service_data: MCPServiceUpdate
) -> MCPServiceResponse | None:
    """Update an existing MCP service.

    Args:
        session: Database session
        service_id: Service ID
        service_data: Service update data

    Returns:
        Updated MCP service response or None if not found

    Raises:
        ValueError: If service name already exists (excluding current service)
    """
    service = session.get(MCPService, service_id)
    if service is None:
        return None

    # Check for duplicate name if name is being updated
    if service_data.name is not None:
        existing = session.execute(
            select(MCPService.id).where(
                MCPService.name == service_data.name, MCPService.id != service_id
            )
        ).first()
        if existing:
            raise ValueError("service_name_exists")

    # Update fields
    update_dict = service_data.model_dump(exclude_unset=True)
    for key, value in update_dict.items():
        setattr(service, key, value)

    service.updated_at = datetime.utcnow()
    session.flush()

    # Get config count
    config_count = session.execute(
        select(func.count()).where(MCPConfig.service_id == service_id)
    ).scalar_one()

    return MCPServiceResponse(
        id=service.id,
        name=service.name,
        description=service.description,
        service_type=service.service_type,
        command=service.command,
        args=service.args,
        url=service.url,
        enabled=service.enabled,
        timeout=service.timeout,
        created_at=service.created_at,
        updated_at=service.updated_at,
        config_count=config_count,
    )


def delete_service(session: Session, service_id: int) -> bool:
    """Delete an MCP service.

    Args:
        session: Database session
        service_id: Service ID

    Returns:
        True if deleted, False if not found
    """
    service = session.get(MCPService, service_id)
    if service is None:
        return False

    # Delete all associated configs
    session.execute(delete(MCPConfig).where(MCPConfig.service_id == service_id))

    # Delete service
    session.delete(service)
    session.flush()

    return True


def list_service_configs(
    session: Session, service_id: int
) -> list[dict[str, Any]]:
    """Get all configurations for a service.

    Args:
        session: Database session
        service_id: Service ID

    Returns:
        List of configuration entries
    """
    # Verify service exists
    service = session.get(MCPService, service_id)
    if service is None:
        raise ValueError("service_not_found")

    rows = session.execute(
        select(MCPConfig)
        .where(MCPConfig.service_id == service_id)
        .order_by(MCPConfig.key)
    ).scalars().all()

    return [
        {
            "id": row.id,
            "service_id": row.service_id,
            "key": row.key,
            "value": row.value,
            "value_type": row.value_type,
            "description": row.description,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }
        for row in rows
    ]


def get_service_config(session: Session, service_id: int, config_id: int) -> dict[str, Any] | None:
    """Get a specific configuration entry.

    Args:
        session: Database session
        service_id: Service ID
        config_id: Configuration ID

    Returns:
        Configuration entry or None if not found
    """
    config = session.execute(
        select(MCPConfig).where(
            MCPConfig.id == config_id, MCPConfig.service_id == service_id
        )
    ).scalar_one_or_none()

    if config is None:
        return None

    return {
        "id": config.id,
        "service_id": config.service_id,
        "key": config.key,
        "value": config.value,
        "value_type": config.value_type,
        "description": config.description,
        "created_at": config.created_at,
        "updated_at": config.updated_at,
    }


def create_service_config(
    session: Session, service_id: int, config_data: MCPConfigCreate
) -> dict[str, Any]:
    """Create a new configuration entry for a service.

    Args:
        session: Database session
        service_id: Service ID
        config_data: Configuration creation data

    Returns:
        Created configuration entry

    Raises:
        ValueError: If service not found or config key already exists
    """
    # Verify service exists
    service = session.get(MCPService, service_id)
    if service is None:
        raise ValueError("service_not_found")

    # Check for duplicate key
    existing = session.execute(
        select(MCPConfig.id).where(
            MCPConfig.service_id == service_id, MCPConfig.key == config_data.key
        )
    ).first()
    if existing:
        raise ValueError("config_key_exists")

    # Create config
    config = MCPConfig(
        service_id=service_id,
        key=config_data.key,
        value=config_data.value,
        value_type=config_data.value_type,
        description=config_data.description,
    )

    session.add(config)
    session.flush()

    return {
        "id": config.id,
        "service_id": config.service_id,
        "key": config.key,
        "value": config.value,
        "value_type": config.value_type,
        "description": config.description,
        "created_at": config.created_at,
        "updated_at": config.updated_at,
    }


def update_service_config(
    session: Session, service_id: int, config_id: int, config_data: MCPConfigUpdate
) -> dict[str, Any] | None:
    """Update a configuration entry.

    Args:
        session: Database session
        service_id: Service ID
        config_id: Configuration ID
        config_data: Configuration update data

    Returns:
        Updated configuration entry or None if not found

    Raises:
        ValueError: If config key already exists (excluding current config)
    """
    config = session.execute(
        select(MCPConfig).where(
            MCPConfig.id == config_id, MCPConfig.service_id == service_id
        )
    ).scalar_one_or_none()

    if config is None:
        return None

    # Check for duplicate key if key is being updated
    if config_data.key is not None and config_data.key != config.key:
        existing = session.execute(
            select(MCPConfig.id).where(
                MCPConfig.service_id == service_id,
                MCPConfig.key == config_data.key,
                MCPConfig.id != config_id,
            )
        ).first()
        if existing:
            raise ValueError("config_key_exists")

    # Update fields
    update_dict = config_data.model_dump(exclude_unset=True)
    for key, value in update_dict.items():
        setattr(config, key, value)

    config.updated_at = datetime.utcnow()
    session.flush()

    return {
        "id": config.id,
        "service_id": config.service_id,
        "key": config.key,
        "value": config.value,
        "value_type": config.value_type,
        "description": config.description,
        "created_at": config.created_at,
        "updated_at": config.updated_at,
    }


def delete_service_config(session: Session, service_id: int, config_id: int) -> bool:
    """Delete a configuration entry.

    Args:
        session: Database session
        service_id: Service ID
        config_id: Configuration ID

    Returns:
        True if deleted, False if not found
    """
    config = session.execute(
        select(MCPConfig).where(
            MCPConfig.id == config_id, MCPConfig.service_id == service_id
        )
    ).scalar_one_or_none()

    if config is None:
        return False

    session.delete(config)
    session.flush()

    return True
