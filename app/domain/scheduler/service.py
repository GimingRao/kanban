from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.domain.ai_code_cleanup import cleanup_expired_ai_code_records
from app.domain.commit_file_diffs.service import cleanup_expired_commit_file_diffs

logger = logging.getLogger(__name__)


def _run_ai_code_cleanup() -> None:
    """Execute AI code cleanup task.

    This function is called by the scheduler to perform cleanup of expired
    AI-generated code records. It retrieves the cleanup configuration and
    executes the cleanup operation with appropriate logging.

    The function handles exceptions gracefully to ensure the scheduler
    continues running even if the cleanup task fails.
    """
    settings = get_settings()
    session_factory = get_session_factory()

    # Get cleanup config with defaults if not configured
    cleanup_config = settings.ai_code_cleanup
    if cleanup_config is None:
        logger.warning("AI code cleanup configuration not found, using defaults")
        retention_days = 60
        batch_size = 1000
        dry_run = False
    else:
        retention_days = cleanup_config.cleanup_retention_days
        batch_size = cleanup_config.cleanup_batch_size
        dry_run = cleanup_config.cleanup_dry_run

    start_time = datetime.utcnow()
    cutoff_date = start_time - timedelta(days=retention_days)

    logger.info(
        f"Starting AI code cleanup task: retention_days={retention_days}, "
        f"batch_size={batch_size}, dry_run={dry_run}, "
        f"cutoff_date={cutoff_date.isoformat()}"
    )

    try:
        with session_factory() as session:
            metrics = cleanup_expired_ai_code_records(
                session,
                retention_days=retention_days,
                batch_size=batch_size,
                dry_run=dry_run,
            )

        elapsed_seconds = (datetime.utcnow() - start_time).total_seconds()

        logger.info(
            f"AI code cleanup completed: "
            f"deleted_records={metrics.total_records_deleted}, "
            f"cutoff_date={cutoff_date.isoformat()}, "
            f"execution_time={elapsed_seconds:.2f}s"
        )

    except Exception as e:
        elapsed_seconds = (datetime.utcnow() - start_time).total_seconds()
        logger.error(
            f"AI code cleanup failed after {elapsed_seconds:.2f}s: {e}",
            exc_info=True
        )


def _run_commit_file_diff_cleanup() -> None:
    """Execute commit file diff cleanup task.

    Deletes CommitFileDiff records older than 30 days.
    """
    session_factory = get_session_factory()
    retention_days = 30

    logger.info(
        "Starting commit_file_diff cleanup task (retention_days=%s)",
        retention_days,
    )

    try:
        with session_factory() as session:
            deleted_count = cleanup_expired_commit_file_diffs(
                session,
                retention_days=retention_days,
            )
            session.commit()

        logger.info(
            "Commit file diff cleanup completed: deleted_records=%s",
            deleted_count,
        )

    except Exception as e:
        logger.error(
            "Commit file diff cleanup failed: %s", e,
            exc_info=True,
        )


def build_scheduler() -> BackgroundScheduler:
    settings = get_settings()

    scheduler = BackgroundScheduler(timezone=settings.app.timezone)

    # Add AI code cleanup job if configured
    if settings.ai_code_cleanup is not None:
        cron_expression = settings.ai_code_cleanup.cleanup_cron
        # Use CronTrigger.from_crontab to support full cron expressions
        try:
            cleanup_trigger = CronTrigger.from_crontab(cron_expression)
        except Exception as e:
            # Default to 3 AM if cron format is invalid
            logger.warning(
                f"Invalid cron expression '{cron_expression}': {e}. "
                f"Defaulting to 3:00 AM daily."
            )
            cleanup_trigger = CronTrigger(hour=3, minute=0)

        scheduler.add_job(
            _run_ai_code_cleanup,
            trigger=cleanup_trigger,
            id="ai_code_cleanup",
            replace_existing=True,
        )
        logger.info(
            f"Added AI code cleanup job with cron expression: {cron_expression}"
        )

    scheduler.add_job(
        _run_commit_file_diff_cleanup,
        trigger=CronTrigger(hour=4, minute=0),
        id="commit_file_diff_cleanup",
        replace_existing=True,
    )
    logger.info("Added commit_file_diff cleanup job (daily at 4:00 AM)")

    return scheduler
