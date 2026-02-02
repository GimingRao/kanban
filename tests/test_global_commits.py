from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.core.models import CommitStat, Repo, User
from app.domain.processor.service import get_repo_user_commits


def _setup_session():
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    SessionLocal = sessionmaker(bind=engine, future=True)
    Base.metadata.create_all(bind=engine)
    return SessionLocal


def test_global_user_commits_merge_across_repos_by_gitlab_user_id():
    SessionLocal = _setup_session()

    with SessionLocal() as session:
        repo_a = Repo(repo_key="repo-a", name="Repo A", web_url="http://repo-a")
        repo_b = Repo(repo_key="repo-b", name="Repo B", web_url="http://repo-b")
        session.add_all([repo_a, repo_b])
        session.flush()

        user = User(gitlab_user_id=1001, username="alice")
        session.add(user)
        session.flush()

        session.add_all(
            [
                CommitStat(
                    repo_id=repo_a.id,
                    user_id=user.id,
                    commit_sha="sha-a",
                    committed_at=datetime(2025, 1, 5, 10, 0, 0),
                    additions=5,
                    deletions=1,
                    files_changed=1,
                    message="A",
                    ai_generated_lines=3,
                ),
                CommitStat(
                    repo_id=repo_b.id,
                    user_id=user.id,
                    commit_sha="sha-b",
                    committed_at=datetime(2025, 1, 6, 11, 0, 0),
                    additions=7,
                    deletions=2,
                    files_changed=2,
                    message="B",
                    ai_generated_lines=0,
                ),
            ]
        )
        session.commit()

        res = get_repo_user_commits(
            session,
            repo_id=-1,
            user_id=1001,
            year=2025,
            month=1,
            page=1,
            page_size=20,
        )

        assert res["repo_id"] == -1
        assert res["user_id"] == 1001
        assert res["total"] == 2
        assert len(res["items"]) == 2
        # Global mode should include repo metadata per commit.
        assert {item["repo_name"] for item in res["items"]} == {"Repo A", "Repo B"}

        # Verify AI statistics fields
        items_by_sha = {item["commit_sha"]: item for item in res["items"]}
        assert items_by_sha["sha-a"]["ai_generated_lines"] == 3
        assert items_by_sha["sha-a"]["human_generated_lines"] == 2
        assert items_by_sha["sha-a"]["ai_ratio"] == 0.6
        assert items_by_sha["sha-b"]["ai_generated_lines"] == 0
        assert items_by_sha["sha-b"]["human_generated_lines"] == 7
        assert items_by_sha["sha-b"]["ai_ratio"] == 0.0


def test_commit_ai_statistics_with_zero_additions():
    """Test AI statistics when additions is zero (edge case)."""
    SessionLocal = _setup_session()

    with SessionLocal() as session:
        repo = Repo(repo_key="repo-c", name="Repo C", web_url="http://repo-c")
        session.add(repo)
        session.flush()

        user = User(gitlab_user_id=1002, username="bob")
        session.add(user)
        session.flush()

        # Commit with zero additions but some deletions
        session.add(
            CommitStat(
                repo_id=repo.id,
                user_id=user.id,
                commit_sha="sha-c",
                committed_at=datetime(2025, 1, 10, 10, 0, 0),
                additions=0,
                deletions=5,
                files_changed=1,
                message="Delete code only",
                ai_generated_lines=0,
            )
        )
        session.commit()

        res = get_repo_user_commits(
            session,
            repo_id=repo.id,
            user_id=1002,
            year=2025,
            month=1,
            page=1,
            page_size=20,
        )

        assert res["total"] == 1
        item = res["items"][0]
        assert item["additions"] == 0
        assert item["ai_generated_lines"] == 0
        assert item["human_generated_lines"] == 0
        assert item["ai_ratio"] == 0.0  # Should be 0.0 when additions is 0
