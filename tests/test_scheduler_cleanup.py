from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.core.models import CommitStat, DailyStat, Repo, User
from app.domain.scheduler.service import _cleanup_duplicate_commits


def _make_session():
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    SessionLocal = sessionmaker(bind=engine, future=True)
    Base.metadata.create_all(bind=engine)
    return SessionLocal


def test_cleanup_duplicate_commits_updates_daily_stats() -> None:
    SessionLocal = _make_session()

    with SessionLocal() as session:
        repo = Repo(repo_key="repo-1", name="Repo 1")
        session.add(repo)
        session.flush()

        user = User(repo_id=repo.id, gitlab_user_id=1, username="dev")
        session.add(user)
        session.flush()

        committed_at = datetime(2025, 1, 2, 10, 0, 0)
        day_value = date(2025, 1, 2)

        session.add_all(
            [
                CommitStat(
                    repo_id=repo.id,
                    user_id=user.id,
                    commit_sha="sha-a",
                    committed_at=committed_at,
                    additions=10,
                    deletions=3,
                    files_changed=2,
                    message="Same commit",
                ),
                CommitStat(
                    repo_id=repo.id,
                    user_id=user.id,
                    commit_sha="sha-b",
                    committed_at=committed_at,
                    additions=10,
                    deletions=3,
                    files_changed=2,
                    message="Same commit",
                ),
            ]
        )

        session.add(
            DailyStat(
                repo_id=repo.id,
                user_id=user.id,
                day=day_value,
                added=20,
                deleted=6,
                commits_count=2,
            )
        )
        session.commit()

        removed = _cleanup_duplicate_commits(session, repo.id)
        session.commit()

        assert removed == 1

        remaining_commits = session.execute(
            select(CommitStat).where(CommitStat.repo_id == repo.id)
        ).scalars().all()
        assert len(remaining_commits) == 1

        daily = session.execute(
            select(DailyStat).where(
                DailyStat.repo_id == repo.id,
                DailyStat.user_id == user.id,
                DailyStat.day == day_value,
            )
        ).scalars().one()
        assert daily.added == 10
        assert daily.deleted == 3
        assert daily.commits_count == 1

