"""Tests for BI home overview API."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import CommitStat, DailyStat, Department, Repo, User

TEST_DATABASE_URL = "sqlite:///./test_bi_home.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture
def db_session() -> Session:
    Path("test_bi_home.db").unlink(missing_ok=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
        Path("test_bi_home.db").unlink(missing_ok=True)


@pytest.fixture
def client(db_session: Session) -> TestClient:
    from app.api.dependencies import get_db_session

    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    return TestClient(app)


def _seed_bi_overview_data(db_session: Session) -> dict[str, int]:
    repo = Repo(repo_key="repo-bi-home", name="Repo BI Home", web_url="https://example.com/repo-bi-home")
    root = Department(name="Org", parent_id=None, path="100/")
    db_session.add_all([repo, root])
    db_session.flush()

    team_a = Department(name="Team A", parent_id=root.id, path="100/101/")
    team_b = Department(name="Team B", parent_id=root.id, path="100/102/")
    team_c = Department(name="Team C", parent_id=root.id, path="100/103/")
    db_session.add_all([team_a, team_b, team_c])
    db_session.flush()

    squad_a = Department(name="Squad A1", parent_id=team_a.id, path="100/101/201/")
    squad_b = Department(name="Squad B1", parent_id=team_b.id, path="100/102/202/")
    squad_c = Department(name="Squad C1", parent_id=team_c.id, path="100/103/203/")
    db_session.add_all([squad_a, squad_b, squad_c])
    db_session.flush()

    alice = User(git_name="alice", name="Alice Chen", department_id=squad_a.id)
    bob = User(git_name="bob", name="Bob Li", department_id=squad_b.id)
    dave = User(git_name="dave", name="Dave Xu", department_id=squad_b.id)
    carol = User(git_name="carol", name="Carol Wang", department_id=squad_c.id)
    eve = User(git_name="eve", name="Eve Zhao", department_id=squad_c.id)
    tiny = User(git_name="tiny", name="Tiny User", department_id=squad_a.id)
    db_session.add_all([alice, bob, dave, carol, eve, tiny])
    db_session.flush()

    today = date.today()
    commit_time = datetime.combine(today, datetime.min.time()).replace(hour=10, minute=0, second=0)
    daily_rows = [
        DailyStat(repo_id=repo.id, user_id=alice.id, day=today, added=1000, commits_count=10),
        DailyStat(repo_id=repo.id, user_id=bob.id, day=today, added=50, commits_count=1),
        DailyStat(repo_id=repo.id, user_id=dave.id, day=today, added=700, commits_count=7),
        DailyStat(repo_id=repo.id, user_id=carol.id, day=today, added=800, commits_count=8),
        DailyStat(repo_id=repo.id, user_id=eve.id, day=today, added=400, commits_count=4),
        DailyStat(repo_id=repo.id, user_id=tiny.id, day=today, added=10, commits_count=1),
    ]
    commit_rows = [
        CommitStat(
            repo_id=repo.id,
            user_id=alice.id,
            commit_url="alice-1",
            patch_fingerprint="alice-fp-1",
            committed_at=commit_time,
            additions=1000,
            files_changed=2,
            message="alice",
            ai_generated_lines=350,
        ),
        CommitStat(
            repo_id=repo.id,
            user_id=bob.id,
            commit_url="bob-1",
            patch_fingerprint="bob-fp-1",
            committed_at=commit_time,
            additions=50,
            files_changed=1,
            message="bob",
            ai_generated_lines=40,
        ),
        CommitStat(
            repo_id=repo.id,
            user_id=dave.id,
            commit_url="dave-1",
            patch_fingerprint="dave-fp-1",
            committed_at=commit_time,
            additions=700,
            files_changed=2,
            message="dave",
            ai_generated_lines=140,
        ),
        CommitStat(
            repo_id=repo.id,
            user_id=carol.id,
            commit_url="carol-1",
            patch_fingerprint="carol-fp-1",
            committed_at=commit_time,
            additions=800,
            files_changed=2,
            message="carol",
            ai_generated_lines=160,
        ),
        CommitStat(
            repo_id=repo.id,
            user_id=eve.id,
            commit_url="eve-1",
            patch_fingerprint="eve-fp-1",
            committed_at=commit_time,
            additions=400,
            files_changed=1,
            message="eve",
            ai_generated_lines=80,
        ),
        CommitStat(
            repo_id=repo.id,
            user_id=tiny.id,
            commit_url="tiny-1",
            patch_fingerprint="tiny-fp-1",
            committed_at=commit_time,
            additions=10,
            files_changed=1,
            message="tiny",
            ai_generated_lines=10,
        ),
    ]
    db_session.add_all(daily_rows + commit_rows)
    db_session.commit()

    return {
        "repo_id": repo.id,
        "alice_id": alice.id,
        "bob_id": bob.id,
        "tiny_id": tiny.id,
        "team_a_id": team_a.id,
        "team_b_id": team_b.id,
        "team_c_id": team_c.id,
    }


def test_bi_home_overview_returns_summary_trend_and_top3(client: TestClient, db_session: Session) -> None:
    seeded = _seed_bi_overview_data(db_session)
    response = client.get("/bi/home/ai-overview")
    assert response.status_code == 200

    data = response.json()
    today = date.today().isoformat()

    assert data["today"]["period"] == {"start_date": today, "end_date": today}
    assert data["last_7_days"]["period"]["end_date"] == today
    assert data["trend"]["period"] == {
        "start_date": (date.today() - timedelta(days=29)).isoformat(),
        "end_date": today,
    }
    assert len(data["trend"]["data_points"]) == 30
    assert data["today"]["summary"]["total_lines"] == 2960
    assert data["today"]["summary"]["ai_lines"] == 780
    assert data["leaderboards"]["personal_rules"] == {
        "min_total_lines": 300,
        "min_commits": 2,
    }
    assert data["leaderboards"]["department_level2_rules"] == {
        "min_total_lines": 1000,
        "min_commits": 3,
    }
    assert data["leaderboards"]["department_level3_rules"] == {
        "min_total_lines": 600,
        "min_commits": 2,
    }

    personal_top3 = data["leaderboards"]["personal_top3"]
    department_level2_top3 = data["leaderboards"]["department_level2_top3"]
    department_level3_top3 = data["leaderboards"]["department_level3_top3"]

    assert [item["user"]["name"] for item in personal_top3] == ["Alice Chen", "Carol Wang", "Dave Xu"]
    assert personal_top3[0]["metrics"]["ai_ratio"] > personal_top3[1]["metrics"]["ai_ratio"]
    assert personal_top3[1]["metrics"]["ai_ratio"] == personal_top3[2]["metrics"]["ai_ratio"]
    assert personal_top3[1]["metrics"]["total_lines"] > personal_top3[2]["metrics"]["total_lines"]
    assert all(item["qualified"] is True for item in personal_top3)
    assert all(item["user"]["id"] != seeded["tiny_id"] for item in personal_top3)

    assert [item["department"]["name"] for item in department_level2_top3] == ["Team A", "Team C"]
    assert [item["department"]["name"] for item in department_level3_top3] == ["Squad A1", "Squad B1", "Squad C1"]

    assert department_level2_top3[0]["qualified"] is True
    assert department_level3_top3[0]["qualified"] is True
