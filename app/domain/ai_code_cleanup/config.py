"""Configuration for AI Code Cleanup Module.

This module defines the configuration class for AI code cleanup operations,
including retention periods, cleanup intervals, and performance settings.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class AICodeCleanupConfig:
    """Configuration for AI code cleanup operations.

    Attributes:
        cleanup_retention_days: Number of days to retain AI code records
            before cleanup. Records older than this will be deleted.
        cleanup_interval_hours: Interval between cleanup runs in hours.
        cleanup_cron: Cron expression for scheduled cleanup execution
            (default: "0 3 * * *" - daily at 3 AM).
        cleanup_batch_size: Number of records to delete per batch for
            performance optimization.
        cleanup_dry_run: If True, simulate cleanup without actual deletion.
        cleanup_status_filter: List of statuses to include in cleanup.
            Only records with these statuses will be cleaned up.
    """

    # Cleanup configuration
    cleanup_retention_days: int = 60
    cleanup_interval_hours: int = 24
    cleanup_cron: str = "0 3 * * *"

    # Performance configuration
    cleanup_batch_size: int = 1000

    # Safety and filtering
    cleanup_dry_run: bool = False
    cleanup_status_filter: list[str] | None = None

    def __post_init__(self) -> None:
        """Validate configuration after initialization."""
        if self.cleanup_retention_days <= 0:
            raise ValueError(
                f"cleanup_retention_days must be positive, got "
                f"{self.cleanup_retention_days}"
            )
        if self.cleanup_interval_hours <= 0:
            raise ValueError(
                f"cleanup_interval_hours must be positive, got "
                f"{self.cleanup_interval_hours}"
            )
        if self.cleanup_batch_size <= 0:
            raise ValueError(
                f"cleanup_batch_size must be positive, got "
                f"{self.cleanup_batch_size}"
            )

        # Default status filter if not set
        if self.cleanup_status_filter is None:
            self.cleanup_status_filter = ["fully_matched"]


# Global configuration instance
_cleanup_config: AICodeCleanupConfig | None = None


def get_cleanup_config(
    retention_days: int | None = None,
    interval_hours: int | None = None,
    cron: str | None = None,
    batch_size: int | None = None,
    dry_run: bool | None = None,
    status_filter: list[str] | None = None,
) -> AICodeCleanupConfig:
    """Get or create the AI code cleanup configuration.

    This function implements the singleton pattern for cleanup configuration.
    On first call, it creates a new configuration instance. Subsequent calls
    return the existing instance unless override parameters are provided.

    Args:
        retention_days: Override default retention period in days.
        interval_hours: Override default cleanup interval in hours.
        cron: Override default cron expression.
        batch_size: Override default batch size for deletion.
        dry_run: Override default dry run setting.
        status_filter: Override default status filter list.

    Returns:
        AICodeCleanupConfig instance with current settings.

    Examples:
        Get default configuration:
        >>> config = get_cleanup_config()

        Override retention period:
        >>> config = get_cleanup_config(retention_days=90)

        Enable dry run mode:
        >>> config = get_cleanup_config(dry_run=True)
    """
    global _cleanup_config

    # Check if environment variables override defaults
    env_retention = os.getenv("AI_CLEANUP_RETENTION_DAYS")
    env_interval = os.getenv("AI_CLEANUP_INTERVAL_HOURS")
    env_cron = os.getenv("AI_CLEANUP_CRON")
    env_batch_size = os.getenv("AI_CLEANUP_BATCH_SIZE")
    env_dry_run = os.getenv("AI_CLEANUP_DRY_RUN")

    if _cleanup_config is None:
        # Create new config with environment variable overrides
        _cleanup_config = AICodeCleanupConfig(
            cleanup_retention_days=int(env_retention) if env_retention else 60,
            cleanup_interval_hours=int(env_interval) if env_interval else 24,
            cleanup_cron=env_cron if env_cron else "0 3 * * *",
            cleanup_batch_size=int(env_batch_size) if env_batch_size else 1000,
            cleanup_dry_run=env_dry_run.lower() == "true" if env_dry_run else False,
        )

    # Apply parameter overrides if provided
    if retention_days is not None:
        _cleanup_config.cleanup_retention_days = retention_days
    if interval_hours is not None:
        _cleanup_config.cleanup_interval_hours = interval_hours
    if cron is not None:
        _cleanup_config.cleanup_cron = cron
    if batch_size is not None:
        _cleanup_config.cleanup_batch_size = batch_size
    if dry_run is not None:
        _cleanup_config.cleanup_dry_run = dry_run
    if status_filter is not None:
        _cleanup_config.cleanup_status_filter = status_filter

    return _cleanup_config
