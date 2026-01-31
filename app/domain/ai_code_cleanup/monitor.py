"""Monitoring Metrics for AI Code Cleanup Module.

This module provides metrics collection and reporting for cleanup operations,
including execution time, deletion counts, and operation status.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections import Counter

logger = logging.getLogger(__name__)


@dataclass
class CleanupMetrics:
    """Metrics collected during AI code cleanup operations.

    Attributes:
        operation_id: Unique identifier for this cleanup operation.
        start_time: Timestamp when the cleanup operation started.
        end_time: Timestamp when the cleanup operation completed.
        duration_seconds: Total duration of the cleanup operation in seconds.
        success: Whether the cleanup operation completed successfully.
        dry_run: Whether this was a dry run (no actual deletion).
        pre_cleanup_counts: Dictionary of record counts by status before cleanup.
        deleted_counts: Dictionary of deleted record counts by status.
        total_records_eligible: Total number of records eligible for cleanup.
        total_records_deleted: Total number of records actually deleted.
        orphaned_lines_deleted: Number of orphaned AI code lines deleted.
        error_message: Error message if the operation failed.
        batch_count: Number of batches processed during cleanup.
        records_per_second: Average deletion rate (records/second).
    """

    operation_id: str = field(default_factory=lambda: f"cleanup_{datetime.utcnow().timestamp()}")
    start_time: datetime | None = None
    end_time: datetime | None = None
    duration_seconds: float | None = None
    success: bool | None = None
    dry_run: bool = False

    # Pre-cleanup statistics
    pre_cleanup_counts: dict[str, int] = field(default_factory=dict)
    total_records_eligible: int = 0

    # Deletion statistics
    deleted_counts: dict[str, int] = field(default_factory=dict)
    total_records_deleted: int = 0
    orphaned_lines_deleted: int = 0

    # Performance metrics
    batch_count: int = 0
    records_per_second: float | None = None

    # Error tracking
    error_message: str | None = None

    def start_operation(self) -> None:
        """Mark the start of a cleanup operation."""
        self.start_time = datetime.utcnow()
        self.success = None
        self.error_message = None
        logger.debug(f"Cleanup operation {self.operation_id} started")

    def complete_operation(self, success: bool, error_message: str | None = None) -> None:
        """Mark the completion of a cleanup operation.

        Args:
            success: Whether the operation completed successfully.
            error_message: Optional error message if operation failed.
        """
        self.end_time = datetime.utcnow()
        self.success = success
        self.error_message = error_message

        if self.start_time:
            self.duration_seconds = (
                self.end_time - self.start_time
            ).total_seconds()

            # Calculate records per second if we have deletions
            if self.total_records_deleted > 0 and self.duration_seconds > 0:
                self.records_per_second = (
                    self.total_records_deleted / self.duration_seconds
                )

        status = "SUCCESS" if success else "FAILED"
        if self.duration_seconds is not None:
            logger.info(
                f"Cleanup operation {self.operation_id} {status}: "
                f"duration={self.duration_seconds:.2f}s, "
                f"deleted={self.total_records_deleted}, "
                f"rate={self.records_per_second:.2f} records/s"
                if self.records_per_second else f"duration={self.duration_seconds:.2f}s"
            )
        else:
            logger.info(
                f"Cleanup operation {self.operation_id} {status}: "
                f"deleted={self.total_records_deleted}"
            )

    def set_pre_cleanup_counts(self, counts: dict[str, int]) -> None:
        """Set the pre-cleanup record counts by status.

        Args:
            counts: Dictionary mapping status to count.
        """
        self.pre_cleanup_counts = dict(counts)
        logger.debug(
            f"Pre-cleanup counts: {sum(counts.values())} total, "
            f"breakdown: {counts}"
        )

    def set_total_records_eligible(self, count: int) -> None:
        """Set the total number of records eligible for cleanup.

        Args:
            count: Total eligible record count.
        """
        self.total_records_eligible = count
        logger.debug(f"Total records eligible for cleanup: {count}")

    def add_deleted_records(self, status: str, count: int) -> None:
        """Add deleted record count for a specific status.

        Args:
            status: Record status (e.g., 'fully_matched').
            count: Number of records deleted.
        """
        self.deleted_counts[status] = self.deleted_counts.get(status, 0) + count
        self.total_records_deleted += count
        logger.debug(
            f"Deleted {count} records with status '{status}' "
            f"(total: {self.total_records_deleted})"
        )

    def set_orphaned_lines_deleted(self, count: int) -> None:
        """Set the number of orphaned AI code lines deleted.

        Args:
            count: Number of orphaned lines deleted.
        """
        self.orphaned_lines_deleted = count
        logger.debug(f"Deleted {count} orphaned AI code lines")

    def increment_batch_count(self) -> None:
        """Increment the batch processing counter."""
        self.batch_count += 1

    def get_summary(self) -> dict[str, object]:
        """Get a summary dictionary of all metrics.

        Returns:
            Dictionary containing all metric values suitable for
            serialization (e.g., for JSON output or logging).
        """
        return {
            "operation_id": self.operation_id,
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration_seconds": self.duration_seconds,
            "success": self.success,
            "dry_run": self.dry_run,
            "pre_cleanup_counts": self.pre_cleanup_counts,
            "total_records_eligible": self.total_records_eligible,
            "deleted_counts": self.deleted_counts,
            "total_records_deleted": self.total_records_deleted,
            "orphaned_lines_deleted": self.orphaned_lines_deleted,
            "batch_count": self.batch_count,
            "records_per_second": self.records_per_second,
            "error_message": self.error_message,
        }

    def get_formatted_summary(self) -> str:
        """Get a human-readable formatted summary of metrics.

        Returns:
            Multi-line string with formatted metric summary.
        """
        lines = [
            "=" * 60,
            f"Cleanup Operation Summary: {self.operation_id}",
            "=" * 60,
            f"Status: {'SUCCESS' if self.success else 'FAILED' if self.success is False else 'IN_PROGRESS'}",
            f"Start Time: {self.start_time.isoformat() if self.start_time else 'N/A'}",
            f"End Time: {self.end_time.isoformat() if self.end_time else 'N/A'}",
            f"Duration: {self.duration_seconds:.2f} seconds" if self.duration_seconds else "Duration: N/A",
            "",
            "Pre-Cleanup Counts:",
        ]

        for status, count in sorted(self.pre_cleanup_counts.items()):
            lines.append(f"  - {status}: {count}")

        lines.extend([
            f"  Total Eligible: {self.total_records_eligible}",
            "",
            "Deleted Records:",
        ])

        for status, count in sorted(self.deleted_counts.items()):
            lines.append(f"  - {status}: {count}")

        lines.extend([
            f"  Total Deleted: {self.total_records_deleted}",
            "",
            f"Orphaned Lines Deleted: {self.orphaned_lines_deleted}",
            f"Batch Count: {self.batch_count}",
        ])

        if self.records_per_second:
            lines.append(f"Deletion Rate: {self.records_per_second:.2f} records/second")

        if self.error_message:
            lines.extend([
                "",
                "Error:",
                f"  {self.error_message}",
            ])

        lines.append("=" * 60)

        return "\n".join(lines)

    def log_metrics(self) -> None:
        """Log all metrics at INFO level."""
        logger.info(self.get_formatted_summary())


# Global metrics instance
_current_metrics: CleanupMetrics | None = None


def get_cleanup_metrics(
    operation_id: str | None = None,
    dry_run: bool = False,
) -> CleanupMetrics:
    """Get or create a cleanup metrics instance.

    Args:
        operation_id: Optional custom operation ID. If not provided,
            a timestamp-based ID will be generated.
        dry_run: Whether this is a dry run operation.

    Returns:
        CleanupMetrics instance for tracking cleanup operations.

    Examples:
        Get a new metrics instance:
        >>> metrics = get_cleanup_metrics()
        >>> metrics.start_operation()

        Get metrics with custom operation ID:
        >>> metrics = get_cleanup_metrics(operation_id="daily_cleanup_001")
        >>> metrics.start_operation()

        Get metrics for dry run:
        >>> metrics = get_cleanup_metrics(dry_run=True)
    """
    global _current_metrics

    if operation_id is None:
        operation_id = f"cleanup_{datetime.utcnow().timestamp()}"

    _current_metrics = CleanupMetrics(
        operation_id=operation_id,
        dry_run=dry_run,
    )

    return _current_metrics


def log_cleanup_history(metrics: CleanupMetrics) -> None:
    """Log cleanup operation metrics to history.

    This function can be extended to write metrics to a database or
    external monitoring system. Currently, it just logs to the application
    logger.

    Args:
        metrics: CleanupMetrics instance to log.
    """
    logger.info(f"[Cleanup History] {metrics.get_summary()}")
