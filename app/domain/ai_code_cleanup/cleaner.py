"""AI Code Cleanup Logic Implementation.

This module provides the core cleanup functionality for removing expired
AI-generated code records from the database. It implements batch deletion
for performance and supports dry-run mode for safe testing.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.models import AICodeLine, AICodeRecord
from .config import get_cleanup_config
from .monitor import CleanupMetrics, get_cleanup_metrics

logger = logging.getLogger(__name__)


def _get_cutoff_date(retention_days: int) -> datetime:
    """Calculate the cutoff date for cleanup based on retention period.

    Args:
        retention_days: Number of days to retain records.

    Returns:
        Datetime object representing the cutoff date. Records older than
        this date are eligible for cleanup.
    """
    cutoff = datetime.utcnow() - timedelta(days=retention_days)
    logger.debug(f"Cleanup cutoff date: {cutoff.isoformat()} ({retention_days} days)")
    return cutoff


def _count_expired_records(
    session: Session,
    cutoff_date: datetime,
    status_filter: list[str] | None = None,
) -> dict[str, int]:
    """Count expired records by status before deletion.

    Args:
        session: Database session.
        cutoff_date: Cutoff date for identifying expired records.
        status_filter: List of statuses to include in count. If None,
            counts all expired records.

    Returns:
        Dictionary mapping status to count of expired records.
    """
    counts_stmt = select(
        AICodeRecord.status,
        func.count(AICodeRecord.id)
    ).where(
        AICodeRecord.created_at < cutoff_date
    )

    if status_filter:
        counts_stmt = counts_stmt.where(
            AICodeRecord.status.in_(status_filter)
        )

    counts_stmt = counts_stmt.group_by(AICodeRecord.status)

    result = session.execute(counts_stmt)
    return {row[0]: row[1] for row in result.all()}


def _batch_delete_records(
    session: Session,
    cutoff_date: datetime,
    batch_size: int,
    status_filter: list[str] | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Delete expired AI code records in batches.

    Args:
        session: Database session.
        cutoff_date: Cutoff date for identifying expired records.
        batch_size: Number of records to delete per batch.
        status_filter: List of statuses to include in cleanup.
        dry_run: If True, count records without deleting.

    Returns:
        Dictionary mapping status to number of deleted records.
    """
    deleted_counts: dict[str, int] = {}

    # Build base query
    base_stmt = select(AICodeRecord.id).where(
        AICodeRecord.created_at < cutoff_date
    )

    if status_filter:
        base_stmt = base_stmt.where(
            AICodeRecord.status.in_(status_filter)
        )

    base_stmt = base_stmt.order_by(AICodeRecord.id)

    # Process in batches using keyset pagination (id > last_id)
    last_id = 0
    while True:
        # Get batch of record IDs using keyset pagination
        batch_stmt = base_stmt.where(AICodeRecord.id > last_id).limit(batch_size)
        batch_result = session.execute(batch_stmt).scalars().all()

        if not batch_result:
            break

        record_ids = list(batch_result)
        # Update last_id for next iteration (keyset pagination)
        last_id = max(record_ids)

        # Get status for this batch
        status_stmt = select(AICodeRecord.status).where(
            AICodeRecord.id.in_(record_ids)
        )
        status_result = session.execute(status_stmt).scalars().all()

        # Count by status
        batch_status_counts: dict[str, int] = {}
        for status in status_result:
            batch_status_counts[status] = batch_status_counts.get(status, 0) + 1

        if dry_run:
            # Dry run: just count, don't delete
            for status, count in batch_status_counts.items():
                deleted_counts[status] = deleted_counts.get(status, 0) + count
            logger.info(
                f"Dry run: Would delete {len(record_ids)} records "
                f"(status: {batch_status_counts})"
            )
        else:
            # Delete records (cascade will delete associated lines)
            delete_stmt = delete(AICodeRecord).where(
                AICodeRecord.id.in_(record_ids)
            )
            result = session.execute(delete_stmt)
            session.commit()

            for status, count in batch_status_counts.items():
                deleted_counts[status] = deleted_counts.get(status, 0) + count

            logger.info(
                f"Deleted {result.rowcount} records "
                f"(status: {batch_status_counts})"
            )

        # If we got fewer records than batch_size, we're done
        if len(record_ids) < batch_size:
            break

    return deleted_counts


def cleanup_expired_ai_code_records(
    session: Session,
    retention_days: int | None = None,
    dry_run: bool | None = None,
) -> CleanupMetrics:
    """Cleanup expired AI code records based on retention policy.

    This is the main entry point for AI code record cleanup. It removes
    records older than the retention period that match the configured
    status filter. The deletion is performed in batches for performance.

    Args:
        session: Database session.
        retention_days: Override default retention period in days.
        dry_run: Override default dry run setting.

    Returns:
        CleanupMetrics object containing operation statistics.

    Raises:
        Exception: Propagates database errors (caller handles rollback).

    Examples:
        Basic cleanup with default settings:
        >>> metrics = cleanup_expired_ai_code_records(session)
        >>> print(f"Deleted {metrics.total_records_deleted} records")

        Dry run to see what would be deleted:
        >>> metrics = cleanup_expired_ai_code_records(session, dry_run=True)
        >>> print(f"Would delete {metrics.total_records_deleted} records")

        Custom retention period:
        >>> metrics = cleanup_expired_ai_code_records(session, retention_days=90)
    """
    config = get_cleanup_config(
        retention_days=retention_days,
        dry_run=dry_run,
    )

    metrics = get_cleanup_metrics(dry_run=config.cleanup_dry_run)
    metrics.start_operation()

    try:
        cutoff_date = _get_cutoff_date(config.cleanup_retention_days)

        logger.info(
            f"Starting AI code record cleanup: "
            f"retention={config.cleanup_retention_days} days, "
            f"cutoff={cutoff_date.isoformat()}, "
            f"dry_run={config.cleanup_dry_run}"
        )

        # Count expired records before deletion
        pre_counts = _count_expired_records(
            session,
            cutoff_date,
            config.cleanup_status_filter
        )

        metrics.set_pre_cleanup_counts(pre_counts)
        metrics.set_total_records_eligible(sum(pre_counts.values()))

        if not pre_counts:
            logger.info("No expired records found for cleanup")
            metrics.complete_operation(success=True)
            return metrics

        # Perform batch deletion
        deleted_counts = _batch_delete_records(
            session,
            cutoff_date,
            config.cleanup_batch_size,
            config.cleanup_status_filter,
            config.cleanup_dry_run,
        )

        # Update metrics
        for status, count in deleted_counts.items():
            metrics.add_deleted_records(status, count)

        logger.info(
            f"Cleanup complete: "
            f"{metrics.total_records_deleted} records deleted, "
            f"dry_run={config.cleanup_dry_run}"
        )

        metrics.complete_operation(success=True)
        return metrics

    except Exception as e:
        logger.error(f"Cleanup failed: {e}")
        session.rollback()
        metrics.complete_operation(success=False)
        raise


def cleanup_expired_ai_lines(
    session: Session,
    retention_days: int | None = None,
    dry_run: bool | None = None,
) -> CleanupMetrics:
    """Cleanup orphaned AI code lines (lines without associated records).

    This function cleans up AI code lines that may have been orphaned due
    to failed cascades or manual database operations. It deletes lines whose
    parent records were created before the retention period.

    Args:
        session: Database session.
        retention_days: Override default retention period in days.
        dry_run: Override default dry run setting.

    Returns:
        CleanupMetrics object containing operation statistics.

    Note:
        This is a safety function to clean up orphaned data. Normally,
        cascading deletes should handle this automatically.
    """
    config = get_cleanup_config(
        retention_days=retention_days,
        dry_run=dry_run,
    )

    metrics = get_cleanup_metrics(dry_run=config.cleanup_dry_run)
    metrics.start_operation()

    try:
        cutoff_date = _get_cutoff_date(config.cleanup_retention_days)

        # Find orphaned lines (lines where record_id references deleted record)
        orphaned_stmt = select(AICodeLine).join(
            AICodeRecord,
            AICodeLine.record_id == AICodeRecord.id,
            isouter=True
        ).where(
            AICodeRecord.id.is_(None)
        )

        orphaned_count = session.execute(
            select(func.count()).select_from(orphaned_stmt.subquery())
        ).scalar()

        if orphaned_count == 0:
            logger.info("No orphaned AI code lines found")
            metrics.complete_operation(success=True)
            return metrics

        logger.info(f"Found {orphaned_count} orphaned AI code lines")

        if config.cleanup_dry_run:
            logger.info(f"Dry run: Would delete {orphaned_count} orphaned lines")
            metrics.set_orphaned_lines_deleted(orphaned_count)
        else:
            delete_stmt = delete(AICodeLine).where(
                AICodeLine.record_id.not_in(
                    select(AICodeRecord.id)
                )
            )
            result = session.execute(delete_stmt)
            session.commit()

            logger.info(f"Deleted {result.rowcount} orphaned AI code lines")
            metrics.set_orphaned_lines_deleted(result.rowcount)

        metrics.complete_operation(success=True)
        return metrics

    except Exception as e:
        logger.error(f"Orphaned lines cleanup failed: {e}")
        session.rollback()
        metrics.complete_operation(success=False)
        raise
