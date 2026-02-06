from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import RepoConfig, get_settings
from app.core.db import get_session_factory
from app.core.models import CommitStat, DailyStat, JobState, Repo
from app.domain.ai_code_cleanup import cleanup_expired_ai_code_records
from app.domain.collector.gitlab import GitLabClient
from app.domain.collector.service import collect_commits_for_branches, merge_branch_stats
from app.domain.processor.service import process_commit_stats

logger = logging.getLogger(__name__)

DEFAULT_SINCE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _get_or_create_repo(session: Session, repo_config: RepoConfig) -> Repo:
    stmt = select(Repo).where(Repo.repo_key == repo_config.name)
    repo = session.execute(stmt).scalars().first()

    if not repo:
        repo = Repo(
            repo_key=repo_config.name,
            name=repo_config.name,
            web_url=repo_config.web_url,
        )
        session.add(repo)
        session.flush()

    return repo


def _get_or_create_state(
    session: Session, repo_id: int, branch: str
) -> JobState:
    stmt = select(JobState).where(
        JobState.repo_id == repo_id,
        JobState.branch == branch,
    )
    state = session.execute(stmt).scalars().first()

    if not state:
        state = JobState(repo_id=repo_id, branch=branch)
        session.add(state)
        session.flush()

    return state


def _cleanup_duplicate_commits(session: Session, repo_id: int) -> int:
    """Remove duplicate commits that only differ by SHA and fix daily aggregates."""
    message_key = func.coalesce(CommitStat.message, "")

    group_stmt = (
        select(
            CommitStat.repo_id,
            CommitStat.user_id,
            CommitStat.committed_at,
            CommitStat.additions,
            CommitStat.files_changed,
            message_key.label("message_key"),
            func.min(CommitStat.id).label("keep_id"),
            func.count(CommitStat.id).label("dup_count"),
        )
        .where(CommitStat.repo_id == repo_id)
        .group_by(
            CommitStat.repo_id,
            CommitStat.user_id,
            CommitStat.committed_at,
            CommitStat.additions,
            CommitStat.files_changed,
            message_key,
        )
        .having(func.count(CommitStat.id) > 1)
    )

    groups = session.execute(group_stmt).all()
    removed = 0

    for group in groups:
        duplicates_stmt = (
            select(CommitStat)
            .where(CommitStat.repo_id == group.repo_id)
            .where(CommitStat.user_id == group.user_id)
            .where(CommitStat.committed_at == group.committed_at)
            .where(CommitStat.additions == group.additions)
            .where(CommitStat.files_changed == group.files_changed)
            .where(func.coalesce(CommitStat.message, "") == group.message_key)
            .where(CommitStat.id != group.keep_id)
        )
        duplicate_rows = session.execute(duplicates_stmt).scalars().all()

        for row in duplicate_rows:
            day_value = row.committed_at.date()
            daily_stmt = select(DailyStat).where(
                DailyStat.repo_id == row.repo_id,
                DailyStat.user_id == row.user_id,
                DailyStat.day == day_value,
            )
            daily = session.execute(daily_stmt).scalars().first()
            if daily:
                daily.added = max(0, daily.added - int(row.additions or 0))
                daily.commits_count = max(0, daily.commits_count - 1)

            session.delete(row)
            removed += 1

    return removed


def _run_for_repo(
    repo_config: RepoConfig,
    *,
    since_override: datetime | None = None,
    update_state: bool = True,
) -> None:
    """执行单仓库采集流程。

    Args:
        repo_config: 仓库配置。
        since_override: 可选回补起点，传入后所有分支统一从该时间起采集。
        update_state: 是否回写 JobState 游标。历史回补场景应传 False。
    """
    settings = get_settings()
    client = GitLabClient(settings.gitlab.token, settings.gitlab.base_url)
    project_id = client.get_project_id(repo_config.web_url)

    session_factory = get_session_factory()
    with session_factory() as session:
        repo = _get_or_create_repo(session, repo_config)

        since_by_branch: dict[str, str | None] = {}
        states: dict[str, JobState] = {}
        for branch in repo_config.branches:
            state = _get_or_create_state(session, repo.id, branch)
            states[branch] = state
            if since_override is not None:
                since_by_branch[branch] = since_override.isoformat()
            else:
                since_by_branch[branch] = (
                    state.last_commit_time.isoformat()
                    if state.last_commit_time
                    else DEFAULT_SINCE.isoformat()
                )

        stats_by_branch = collect_commits_for_branches(
            project_id,
            repo.id,
            since_by_branch,
            repo_config.branches,
            client,
            session,
        )
        merged_stats = merge_branch_stats(stats_by_branch)
        process_commit_stats(session, merged_stats)

        if update_state:
            for branch, branch_stats in stats_by_branch.items():
                if not branch_stats:
                    continue
                latest_item = max(branch_stats, key=lambda item: item["committed_at"])
                state = states[branch]
                state.last_commit_time = latest_item["committed_at"]
                state.last_commit_sha = latest_item["commit_sha"]
                state.updated_at = datetime.utcnow()

        session.commit()


def run_backfill_for_repo(repo_config: RepoConfig, *, since: datetime) -> None:
    """执行历史回补（不推进 JobState 游标）。"""
    _run_for_repo(repo_config, since_override=since, update_state=False)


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

    return scheduler
