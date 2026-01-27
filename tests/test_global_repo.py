from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.core.models import DailyStat, Repo, User
from app.domain.processor.service import get_repo_leaderboard, get_repo_totals


def _setup_session():
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    SessionLocal = sessionmaker(bind=engine, future=True)
    Base.metadata.create_all(bind=engine)
    return SessionLocal


def test_repo_minus_one_merges_users_by_gitlab_user_id():
    SessionLocal = _setup_session()

    with SessionLocal() as session:
        repo_a = Repo(repo_key="repo-a", name="Repo A")
        repo_b = Repo(repo_key="repo-b", name="Repo B")
        session.add_all([repo_a, repo_b])
        session.flush()

        # Same logical person appears in two repos with the same gitlab_user_id.
        user_a = User(
            repo_id=repo_a.id,
            gitlab_user_id=42,
            username="alice",
            name="Alice",
        )
        user_b = User(
            repo_id=repo_b.id,
            gitlab_user_id=42,
            username="alice",
            name="Alice",
        )
        session.add_all([user_a, user_b])
        session.flush()

        session.add_all(
            [
                DailyStat(
                    repo_id=repo_a.id,
                    user_id=user_a.id,
                    day=date(2025, 1, 2),
                    added=10,
                    deleted=2,
                    commits_count=1,
                ),
                DailyStat(
                    repo_id=repo_b.id,
                    user_id=user_b.id,
                    day=date(2025, 1, 3),
                    added=7,
                    deleted=1,
                    commits_count=2,
                ),
            ]
        )
        session.commit()

        totals = get_repo_totals(session, repo_id=-1, months=1, year=2025, month=1)
        assert totals["total_added"] == 17
        assert totals["total_deleted"] == 3
        # Active users should be deduplicated by gitlab_user_id in global mode.
        assert totals["active_users"] == 1

        leaderboard = get_repo_leaderboard(
            session,
            repo_id=-1,
            months=1,
            year=2025,
            month=1,
            limit=10,
            sort="net",
        )
        assert leaderboard["repo_id"] == -1
        assert leaderboard["items"]
        first = leaderboard["items"][0]
        # user_id is gitlab_user_id in global mode.
        assert first["user_id"] == 42
        assert first["lines_added"] == 17
        assert first["lines_removed"] == 3
        assert first["commits"] == 3

