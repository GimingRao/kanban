from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.core.models import CommitStat, Repo, User
from app.domain.collector.service import _commit_exists


def test_commit_dedup_in_memory():
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    SessionLocal = sessionmaker(bind=engine, future=True)
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as session:
        repo = Repo(repo_key="repo-1", name="Repo 1")
        session.add(repo)
        session.flush()
        user = User(
            repo_id=repo.id,
            gitlab_user_id=1,
            username="user1",
        )
        session.add(user)
        session.flush()
        assert _commit_exists(session, "abc") is False
        session.add(
            CommitStat(
                repo_id=repo.id,
                user_id=user.id,
                commit_sha="abc",
                committed_at=datetime(2025, 1, 1, 0, 0, 0),
                additions=0,
                deletions=0,
                files_changed=0,
            )
        )
        session.commit()
        assert _commit_exists(session, "abc") is True
