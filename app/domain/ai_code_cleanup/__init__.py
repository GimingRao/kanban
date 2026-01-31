"""AI Code Cleanup Domain Module.

This module provides functionality for periodic cleanup of expired AI-generated
code records. It handles deletion of old records based on retention policies
and provides monitoring metrics for cleanup operations.
"""

from __future__ import annotations

from .cleaner import (
    cleanup_expired_ai_code_records,
    cleanup_expired_ai_lines,
)
from .config import (
    AICodeCleanupConfig,
    get_cleanup_config,
)
from .monitor import (
    CleanupMetrics,
    get_cleanup_metrics,
)

__all__ = [
    # Cleaner functions
    "cleanup_expired_ai_code_records",
    "cleanup_expired_ai_lines",
    # Config
    "AICodeCleanupConfig",
    "get_cleanup_config",
    # Monitor
    "CleanupMetrics",
    "get_cleanup_metrics",
]
