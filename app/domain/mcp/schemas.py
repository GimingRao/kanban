"""MCP service schemas for request/response.

This module provides schema definitions used by the API layer.
The schemas are aliases to the Pydantic models defined in models.py.
"""

from __future__ import annotations

from app.domain.mcp.models import (
    MCPConfigCreate,
    MCPConfigListResponse,
    MCPConfigResponse,
    MCPConfigUpdate,
    MCPConfigBase,
    MCPServiceCreate,
    MCPServiceListResponse,
    MCPServiceResponse,
    MCPServiceUpdate,
    MCPServiceBase,
    MessageResponse,
)

__all__ = [
    "MCPServiceBase",
    "MCPServiceCreate",
    "MCPServiceUpdate",
    "MCPServiceResponse",
    "MCPServiceListResponse",
    "MCPConfigBase",
    "MCPConfigCreate",
    "MCPConfigUpdate",
    "MCPConfigResponse",
    "MCPConfigListResponse",
    "MessageResponse",
]
