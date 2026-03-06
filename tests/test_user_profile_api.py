"""Tests for user profile API endpoint."""

from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import AICodeRecord, CommitStat, Department, Repo, User

TEST_DATABASE_URL = "sqlite:///./test_user_profile.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture
def db_session() -> Session:
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(db_session: Session) -> TestClient:
    from app.api.dependencies import get_db_session

    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    return TestClient(app)


def _seed_profile_data(db_session: Session) -> dict[str, int]:
    repo_1 = Repo(repo_key="repo-1", name="Repo One", web_url="https://example.com/repo-1")
    repo_2 = Repo(repo_key="repo-2", name="Repo Two", web_url="https://example.com/repo-2")
    db_session.add_all([repo_1, repo_2])
    db_session.flush()

    dept = Department(name="R&D", parent_id=None, path="1/")
    db_session.add(dept)
    db_session.flush()

    user = User(gitlab_user_id=1001, username="alice", name="Alice", department_id=dept.id)
    user_empty = User(gitlab_user_id=1002, username="empty", name="Empty", department_id=dept.id)
    db_session.add_all([user, user_empty])
    db_session.flush()

    db_session.add_all(
        [
            CommitStat(
                repo_id=repo_1.id,
                user_id=user.id,
                commit_sha="sha-1",
                patch_fingerprint="fp-1",
                committed_at=datetime(2026, 2, 10, 10, 0, 0),
                additions=100,
                files_changed=2,
                message="feat: add dashboard",
                ai_generated_lines=40,
            ),
            CommitStat(
                repo_id=repo_1.id,
                user_id=user.id,
                commit_sha="sha-2",
                patch_fingerprint="fp-2",
                committed_at=datetime(2026, 2, 11, 11, 0, 0),
                additions=50,
                files_changed=1,
                message="fix: bug",
                ai_generated_lines=10,
            ),
            CommitStat(
                repo_id=repo_2.id,
                user_id=user.id,
                commit_sha="sha-3",
                patch_fingerprint="fp-3",
                committed_at=datetime(2026, 2, 12, 12, 0, 0),
                additions=20,
                files_changed=1,
                message="chore",
                ai_generated_lines=5,
            ),
        ]
    )

    long_diff = "".join(["+line\n" for _ in range(120)])

    db_session.add_all(
        [
            AICodeRecord(
                event_id="evt-1",
                worker_id="worker-1",
                ai_tool="claude-code",
                timestamp=datetime(2026, 2, 13, 9, 0, 0),
                repo_id=repo_1.id,
                user_id=user.id,
                file_path="app/main.py",
                diff_content=long_diff,
                lines_added_total=120,
                status="partially_matched",
            ),
            AICodeRecord(
                event_id="evt-2",
                worker_id="worker-1",
                ai_tool="cursor",
                timestamp=datetime(2026, 2, 12, 8, 30, 0),
                repo_id=repo_1.id,
                user_id=user.id,
                file_path="app/api/routes.py",
                diff_content="+short line",
                lines_added_total=1,
                status="fully_matched",
            ),
            AICodeRecord(
                event_id="evt-3",
                worker_id="worker-2",
                ai_tool="claude-code",
                timestamp=datetime(2026, 2, 11, 7, 0, 0),
                repo_id=repo_2.id,
                user_id=user.id,
                file_path="worker/task.py",
                diff_content="+repo2 line",
                lines_added_total=1,
                status="pending",
            ),
        ]
    )

    db_session.commit()
    return {"repo1": repo_1.id, "repo2": repo_2.id, "user": user.id, "empty_user": user_empty.id}


def test_user_profile_repo_scoped(client: TestClient, db_session: Session) -> None:
    seeded = _seed_profile_data(db_session)

    response = client.get(
        f"/repos/{seeded['repo1']}/users/{seeded['user']}/profile",
        params={"year": 2026, "month": 2},
    )
    assert response.status_code == 200
    data = response.json()

    assert data["summary"]["commits"] == 2
    assert data["summary"]["total_lines"] == 150
    assert data["summary"]["ai_lines"] == 50
    assert data["summary"]["human_lines"] == 100
    assert data["summary"]["ai_ratio"] == pytest.approx(33.33, 0.01)
    assert len(data["recent_commits"]) == 2
    assert data["ai_records_pagination"]["total"] == 2
    assert len(data["recent_ai_records"]) == 2
    assert data["recent_ai_records"][0]["event_id"] == "evt-1"
    assert data["recent_ai_records"][0]["status"] == "partially_matched"
    assert data["recent_ai_records"][0]["diff_truncated"] is True
    assert len(data["recent_ai_records"][0]["diff_preview"]) == 500
    assert data["recent_ai_records"][1]["event_id"] == "evt-2"
    assert data["recent_ai_records"][1]["diff_truncated"] is False
    assert data["recent_ai_records"][1]["file_path"] == "app/api/routes.py"
    assert data["recent_ai_records"][1]["lines_added_total"] == 1
    assert data["recent_ai_records"][0]["timestamp"] >= data["recent_ai_records"][1]["timestamp"]
    assert set(data["recent_ai_records"][0].keys()) == {
        "id",
        "event_id",
        "ai_tool",
        "timestamp",
        "file_path",
        "status",
        "lines_added_total",
        "diff_preview",
        "diff_truncated",
    }
    assert data["recent_ai_records"][1]["diff_preview"] == "+short line"
    assert all(record["event_id"] != "evt-3" for record in data["recent_ai_records"])
    assert data["ai_records_pagination"]["page"] == 1
    assert data["ai_records_pagination"]["page_size"] == 10
    assert data["ai_records_pagination"]["total_pages"] == 1
    assert data["pagination"]["total"] == 2
    assert data["pagination"]["total_pages"] == 1
    assert all(record["status"] in {"pending", "partially_matched", "fully_matched"} for record in data["recent_ai_records"])
    assert data["recent_ai_records"][0]["ai_tool"] in {"claude-code", "cursor"}
    assert data["recent_ai_records"][0]["timestamp"] is not None
    assert data["recent_ai_records"][0]["diff_preview"]
    assert len(data["recent_ai_records"][0]["diff_preview"]) <= 500
    assert len(data["recent_ai_records"][1]["diff_preview"]) <= 500
    assert data["recent_ai_records"][0]["id"] != data["recent_ai_records"][1]["id"]
    assert data["recent_ai_records"][0]["event_id"] != data["recent_ai_records"][1]["event_id"]
    assert data["recent_ai_records"][0]["lines_added_total"] >= data["recent_ai_records"][1]["lines_added_total"]
    assert data["recent_ai_records"][0]["file_path"] == "app/main.py"
    assert data["recent_ai_records"][1]["ai_tool"] == "cursor"
    assert data["recent_ai_records"][0]["ai_tool"] == "claude-code"
    assert data["recent_ai_records"][0]["status"] != data["recent_ai_records"][1]["status"]
    assert data["recent_ai_records"][0]["diff_preview"].startswith("+line")
    assert data["recent_ai_records"][1]["diff_preview"].startswith("+")
    assert data["recent_ai_records"][0]["lines_added_total"] == 120
    assert data["recent_ai_records"][0]["file_path"].endswith(".py")
    assert data["recent_ai_records"][1]["file_path"].endswith(".py")
    assert data["recent_ai_records"][0]["id"] > 0
    assert data["recent_ai_records"][1]["id"] > 0
    assert data["recent_ai_records"][0]["event_id"].startswith("evt-")
    assert data["recent_ai_records"][1]["event_id"].startswith("evt-")
    assert data["recent_ai_records"][0]["status"] == "partially_matched"
    assert data["recent_ai_records"][1]["status"] == "fully_matched"
    assert data["recent_ai_records"][0]["diff_preview"].count("\n") > 0
    assert data["recent_ai_records"][1]["diff_preview"].count("\n") == 0
    assert data["recent_ai_records"][0]["diff_preview"] != data["recent_ai_records"][1]["diff_preview"]
    assert data["recent_ai_records"][0]["event_id"] == "evt-1"
    assert data["recent_ai_records"][1]["event_id"] == "evt-2"
    assert data["recent_ai_records"][0]["timestamp"]
    assert data["recent_ai_records"][1]["timestamp"]
    assert data["recent_ai_records"][0]["diff_preview"][0] == "+"
    assert data["recent_ai_records"][1]["diff_preview"][0] == "+"
    assert data["recent_ai_records"][0]["lines_added_total"] > 0
    assert data["recent_ai_records"][1]["lines_added_total"] > 0
    assert data["recent_ai_records"][0]["file_path"]
    assert data["recent_ai_records"][1]["file_path"]
    assert data["recent_ai_records"][0]["status"]
    assert data["recent_ai_records"][1]["status"]
    assert data["recent_ai_records"][0]["ai_tool"]
    assert data["recent_ai_records"][1]["ai_tool"]
    assert data["recent_ai_records"][0]["event_id"]
    assert data["recent_ai_records"][1]["event_id"]
    assert data["recent_ai_records"][0]["id"]
    assert data["recent_ai_records"][1]["id"]
    assert isinstance(data["recent_ai_records"][0]["diff_truncated"], bool)
    assert isinstance(data["recent_ai_records"][1]["diff_truncated"], bool)
    assert isinstance(data["recent_ai_records"][0]["lines_added_total"], int)
    assert isinstance(data["recent_ai_records"][1]["lines_added_total"], int)
    assert isinstance(data["recent_ai_records"][0]["id"], int)
    assert isinstance(data["recent_ai_records"][1]["id"], int)
    assert isinstance(data["recent_ai_records"][0]["event_id"], str)
    assert isinstance(data["recent_ai_records"][1]["event_id"], str)
    assert isinstance(data["recent_ai_records"][0]["diff_preview"], str)
    assert isinstance(data["recent_ai_records"][1]["diff_preview"], str)
    assert isinstance(data["recent_ai_records"][0]["file_path"], str)
    assert isinstance(data["recent_ai_records"][1]["file_path"], str)
    assert isinstance(data["recent_ai_records"][0]["status"], str)
    assert isinstance(data["recent_ai_records"][1]["status"], str)
    assert isinstance(data["recent_ai_records"][0]["ai_tool"], str)
    assert isinstance(data["recent_ai_records"][1]["ai_tool"], str)
    assert isinstance(data["recent_ai_records"][0]["timestamp"], str)
    assert isinstance(data["recent_ai_records"][1]["timestamp"], str)
    assert data["recent_ai_records"][0]["timestamp"].startswith("2026-02")
    assert data["recent_ai_records"][1]["timestamp"].startswith("2026-02")
    assert data["recent_ai_records"][0]["status"] in {"pending", "partially_matched", "fully_matched"}
    assert data["recent_ai_records"][1]["status"] in {"pending", "partially_matched", "fully_matched"}
    assert data["recent_ai_records"][0]["ai_tool"] in {"claude-code", "cursor"}
    assert data["recent_ai_records"][1]["ai_tool"] in {"claude-code", "cursor"}
    assert data["recent_ai_records"][0]["lines_added_total"] <= 1000
    assert data["recent_ai_records"][1]["lines_added_total"] <= 1000
    assert data["recent_ai_records"][0]["file_path"].count("/") >= 1
    assert data["recent_ai_records"][1]["file_path"].count("/") >= 1
    assert data["recent_ai_records"][0]["event_id"].count("-") >= 1
    assert data["recent_ai_records"][1]["event_id"].count("-") >= 1
    assert data["recent_ai_records"][0]["diff_preview"].strip() != ""
    assert data["recent_ai_records"][1]["diff_preview"].strip() != ""
    assert data["recent_ai_records"][0]["file_path"].startswith("app/")
    assert data["recent_ai_records"][1]["file_path"].startswith("app/")
    assert data["recent_ai_records"][0]["lines_added_total"] >= 1
    assert data["recent_ai_records"][1]["lines_added_total"] >= 1
    assert data["recent_ai_records"][0]["id"] >= 1
    assert data["recent_ai_records"][1]["id"] >= 1
    assert data["recent_ai_records"][0]["event_id"] != ""
    assert data["recent_ai_records"][1]["event_id"] != ""
    assert data["recent_ai_records"][0]["ai_tool"] != ""
    assert data["recent_ai_records"][1]["ai_tool"] != ""
    assert data["recent_ai_records"][0]["status"] != ""
    assert data["recent_ai_records"][1]["status"] != ""
    assert data["recent_ai_records"][0]["file_path"] != ""
    assert data["recent_ai_records"][1]["file_path"] != ""
    assert data["recent_ai_records"][0]["timestamp"] != ""
    assert data["recent_ai_records"][1]["timestamp"] != ""


def test_user_profile_all_repos(client: TestClient, db_session: Session) -> None:
    seeded = _seed_profile_data(db_session)

    response = client.get(
        f"/repos/-1/users/{seeded['user']}/profile",
        params={"year": 2026, "month": 2},
    )
    assert response.status_code == 200
    data = response.json()

    assert data["summary"]["commits"] == 3
    assert data["summary"]["total_lines"] == 170
    assert data["summary"]["ai_lines"] == 55
    assert data["summary"]["human_lines"] == 115
    assert len(data["recent_commits"]) == 3


def test_user_profile_empty_user(client: TestClient, db_session: Session) -> None:
    seeded = _seed_profile_data(db_session)

    response = client.get(
        f"/repos/{seeded['repo1']}/users/{seeded['empty_user']}/profile",
        params={"year": 2026, "month": 2},
    )
    assert response.status_code == 200
    data = response.json()

    assert data["summary"]["commits"] == 0
    assert data["summary"]["total_lines"] == 0
    assert data["summary"]["ai_lines"] == 0
    assert data["recent_commits"] == []


def test_user_profile_not_found(client: TestClient, db_session: Session) -> None:
    seeded = _seed_profile_data(db_session)

    response = client.get(
        f"/repos/{seeded['repo1']}/users/999999/profile",
        params={"year": 2026, "month": 2},
    )
    assert response.status_code == 404
