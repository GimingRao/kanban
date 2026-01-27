from __future__ import annotations

from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import RepoConfig, get_settings
from app.core.db import get_session_factory
from app.core.models import JobState, Repo
from app.domain.collector.gitlab import GitLabClient
from app.domain.collector.service import collect_commits
from app.domain.processor.service import process_commit_stats

DEFAULT_SINCE = datetime(2025, 1, 1, tzinfo=timezone.utc)


def _get_or_create_repo_and_state(
    session: Session, repo_config: RepoConfig
) -> tuple[Repo, JobState]:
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

    stmt = select(JobState).where(JobState.repo_id == repo.id)
    state = session.execute(stmt).scalars().first()

    if not state:
        state = JobState(repo_id=repo.id)
        session.add(state)
        session.flush()

    return repo, state


def _run_for_repo(repo_config: RepoConfig) -> None:
    settings = get_settings()
    client = GitLabClient(settings.gitlab.token, settings.gitlab.base_url)
    project_id = client.get_project_id(repo_config.web_url)

    session_factory = get_session_factory()
    with session_factory() as session:
        repo, state = _get_or_create_repo_and_state(session, repo_config)

        since = (
            state.last_commit_time.isoformat()
            if state.last_commit_time
            else DEFAULT_SINCE.isoformat()
        )

        stats = collect_commits(
            project_id,
            repo.id,
            since,
            repo_config.branch,
            client,
            session,
        )
        process_commit_stats(session, stats)

        if stats:
            latest_item = max(stats, key=lambda item: item["committed_at"])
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
