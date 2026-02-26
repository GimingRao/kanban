"""MCP service Pydantic models."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MCPServiceBase(BaseModel):
    """Base model for MCP service."""

    name: str = Field(..., min_length=1, max_length=255, description="Service name")
    description: str | None = Field(None, max_length=1000, description="Service description")
    service_type: str = Field(
        ...,
        min_length=1,
        max_length=50,
        description="Type of MCP service (e.g., 'stdio', 'sse', 'websocket')",
    )
    command: str | None = Field(
        None, max_length=500, description="Command to execute for stdio services"
    )
    args: list[str] | None = Field(
        None, description="Arguments for the command"
    )
    url: str | None = Field(None, max_length=500, description="URL for SSE/WebSocket services")
    enabled: bool = Field(True, description="Whether the service is enabled")
    timeout: int = Field(30, ge=1, le=300, description="Timeout in seconds")


class MCPServiceCreate(MCPServiceBase):
    """Model for creating a new MCP service."""

    @field_validator("service_type")
    @classmethod
    def validate_service_type(cls, v: str) -> str:
        """Validate service type."""
        valid_types = {"stdio", "sse", "websocket"}
        if v not in valid_types:
            raise ValueError(f"service_type must be one of {valid_types}")
        return v

    @field_validator("args", mode="before")
    @classmethod
    def validate_args(cls, v: Any) -> list[str] | None:
        """Validate and parse args."""
        if v is None:
            return None
        if isinstance(v, list):
            return [str(item) for item in v]
        if isinstance(v, str):
            # Try to parse JSON string
            import json

            try:
                parsed = json.loads(v)
                if isinstance(parsed, list):
                    return [str(item) for item in parsed]
            except json.JSONDecodeError:
                pass
            # Split by whitespace if not JSON
            return v.split()
        return None


class MCPServiceUpdate(BaseModel):
    """Model for updating an existing MCP service."""

    name: str | None = Field(None, min_length=1, max_length=255)
    description: str | None = Field(None, max_length=1000)
    service_type: str | None = Field(None, min_length=1, max_length=50)
    command: str | None = Field(None, max_length=500)
    args: list[str] | None = None
    url: str | None = Field(None, max_length=500)
    enabled: bool | None = None
    timeout: int | None = Field(None, ge=1, le=300)

    @field_validator("service_type")
    @classmethod
    def validate_service_type(cls, v: str | None) -> str | None:
        """Validate service type."""
        if v is None:
            return None
        valid_types = {"stdio", "sse", "websocket"}
        if v not in valid_types:
            raise ValueError(f"service_type must be one of {valid_types}")
        return v


class MCPServiceResponse(MCPServiceBase):
    """Model for MCP service response."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime
    config_count: int = Field(
        default=0, description="Number of configuration entries"
    )


class MCPServiceListResponse(BaseModel):
    """Model for paginated MCP service list response."""

    items: list[MCPServiceResponse]
    total: int
    page: int
    page_size: int


class MCPConfigBase(BaseModel):
    """Base model for MCP service configuration."""

    key: str = Field(..., min_length=1, max_length=255, description="Configuration key")
    value: str = Field(..., description="Configuration value")
    value_type: str = Field(
        "string",
        min_length=1,
        max_length=20,
        description="Type of the value (string, int, bool, json)",
    )
    description: str | None = Field(None, max_length=500, description="Configuration description")


class MCPConfigCreate(MCPConfigBase):
    """Model for creating a new configuration entry."""

    @field_validator("value_type")
    @classmethod
    def validate_value_type(cls, v: str) -> str:
        """Validate value type."""
        valid_types = {"string", "int", "bool", "json"}
        if v not in valid_types:
            raise ValueError(f"value_type must be one of {valid_types}")
        return v

    @field_validator("value")
    @classmethod
    def validate_value(cls, v: str, info) -> str:  # type: ignore[no-untyped-def]
        """Validate value matches value_type."""
        value_type = info.data.get("value_type", "string")
        if value_type == "int":
            try:
                int(v)
            except ValueError:
                raise ValueError("value must be a valid integer when value_type is 'int'")
        elif value_type == "bool":
            if v.lower() not in ("true", "false"):
                raise ValueError(
                    "value must be 'true' or 'false' when value_type is 'bool'"
                )
        elif value_type == "json":
            import json

            try:
                json.loads(v)
            except json.JSONDecodeError:
                raise ValueError("value must be valid JSON when value_type is 'json'")
        return v


class MCPConfigUpdate(BaseModel):
    """Model for updating a configuration entry."""

    value: str | None = Field(None, description="Configuration value")
    value_type: str | None = Field(None, min_length=1, max_length=20)
    description: str | None = Field(None, max_length=500)

    @field_validator("value_type")
    @classmethod
    def validate_value_type(cls, v: str | None) -> str | None:
        """Validate value type."""
        if v is None:
            return None
        valid_types = {"string", "int", "bool", "json"}
        if v not in valid_types:
            raise ValueError(f"value_type must be one of {valid_types}")
        return v


class MCPConfigResponse(MCPConfigBase):
    """Model for configuration response."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    service_id: int
    created_at: datetime
    updated_at: datetime


class MCPConfigListResponse(BaseModel):
    """Model for configuration list response."""

    items: list[MCPConfigResponse]
    total: int


class MessageResponse(BaseModel):
    """Standard message response."""

    message: str
    id: int | None = None
