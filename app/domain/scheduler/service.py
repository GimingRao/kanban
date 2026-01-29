from __future__ import annotations

from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import RepoConfig, get_settings
from app.core.db import get_session_factory
from app.core.models import CommitStat, DailyStat, JobState, Repo
from app.domain.collector.gitlab import GitLabClient
from app.domain.collector.service import collect_commits_for_branches, merge_branch_stats
from app.domain.processor.service import process_commit_stats

DEFAULT_SINCE = datetime(2025, 12, 1, tzinfo=timezone.utc)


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
            CommitStat.deletions,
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
            CommitStat.deletions,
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
            .where(CommitStat.deletions == group.deletions)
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
                daily.deleted = max(0, daily.deleted - int(row.deletions or 0))
                daily.commits_count = max(0, daily.commits_count - 1)

            session.delete(row)
            removed += 1

    return removed


def _run_for_repo(repo_config: RepoConfig) -> None:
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
        _cleanup_duplicate_commits(session, repo.id)

        for branch, branch_stats in stats_by_branch.items():
            if not branch_stats:
                continue
            latest_item = max(branch_stats, key=lambda item: item["committed_at"])
            state = states[branch]
            state.last_commit_time = latest_item["committed_at"]
            state.last_commit_sha = latest_item["commit_sha"]
            state.updated_at = datetime.utcnow()

        session.commit()


def build_scheduler() -> BackgroundScheduler:
    settings = get_settings()
    hour, minute = map(int, settings.app.schedule_time.split(":"))

    scheduler = BackgroundScheduler(timezone=settings.app.timezone)
    trigger = CronTrigger(hour=hour, minute=minute)

    for repo in settings.repos:
        scheduler.add_job(
            _run_for_repo,
            trigger=trigger,
            args=[repo],
            id=f"collect_{repo.name}",
            replace_existing=True,
        )

    return scheduler
