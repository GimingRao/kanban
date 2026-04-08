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

    user = User(git_name="alice", name="Alice", department_id=dept.id)
    user_empty = User(git_name="empty", name="Empty", department_id=dept.id)
    db_session.add_all([user, user_empty])
    db_session.flush()

    db_session.add_all(
        [
            CommitStat(repo_id=repo_1.id, user_id=user.id, commit_url="sha-1", patch_fingerprint="fp-1", committed_at=datetime(2026, 2, 10, 10, 0, 0), additions=100, files_changed=2, message="feat: add dashboard", ai_generated_lines=40),
            CommitStat(repo_id=repo_1.id, user_id=user.id, commit_url="sha-2", patch_fingerprint="fp-2", committed_at=datetime(2026, 2, 11, 11, 0, 0), additions=50, files_changed=1, message="fix: bug", ai_generated_lines=10),
            CommitStat(repo_id=repo_2.id, user_id=user.id, commit_url="sha-3", patch_fingerprint="fp-3", committed_at=datetime(2026, 2, 12, 12, 0, 0), additions=20, files_changed=1, message="chore", ai_generated_lines=5),
        ]
    )

    long_diff = "".join(["+line\n" for _ in range(120)])

    db_session.add_all(
        [
            AICodeRecord(event_id="evt-1", ai_tool="claude-code", timestamp=datetime(2026, 2, 13, 9, 0, 0), repo_id=repo_1.id, user_id=user.id, file_path="app/main.py", diff_content=long_diff, lines_added_total=120, status="partially_matched"),
            AICodeRecord(event_id="evt-2", ai_tool="cursor", timestamp=datetime(2026, 2, 12, 8, 30, 0), repo_id=repo_1.id, user_id=user.id, file_path="app/api/routes.py", diff_content="+short line", lines_added_total=1, status="fully_matched"),
            AICodeRecord(event_id="evt-3", ai_tool="claude-code", timestamp=datetime(2026, 2, 11, 7, 0, 0), repo_id=repo_2.id, user_id=user.id, file_path="worker/task.py", diff_content="+repo2 line", lines_added_total=1, status="pending"),
        ]
    )

    db_session.commit()
    return {"repo1": repo_1.id, "repo2": repo_2.id, "user": user.id, "empty_user": user_empty.id}


def test_user_profile_repo_scoped(client: TestClient, db_session: Session) -> None:
    seeded = _seed_profile_data(db_session)

    response = client.get(
        f"/repos/{seeded['repo1']}/users/{seeded['user']}/profile",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28"},
    )
    assert response.status_code == 200
    data = response.json()

    assert data["summary"]["commits"] == 2
    assert data["summary"]["total_lines"] == 150
    assert data["summary"]["ai_lines"] == 50
    assert data["summary"]["human_lines"] == 100
    assert data["summary"]["ai_ratio"] == pytest.approx(0.3333, 0.0001)
    assert data["period"] == {"start_date": "2026-02-01", "end_date": "2026-02-28"}
    assert len(data["recent_commits"]) == 2
    assert data["recent_commits"][0]["ai_ratio"] == pytest.approx(0.2, 0.0001)
    assert data["ai_records_pagination"]["total"] == 3
    assert len(data["recent_ai_records"]) == 3
    assert data["recent_commits"][0]["committed_at"] == "2026-02-11T19:00:00+08:00"
    assert data["recent_ai_records"][0]["timestamp"] == "2026-02-13T17:00:00+08:00"


def test_user_profile_all_repos(client: TestClient, db_session: Session) -> None:
    seeded = _seed_profile_data(db_session)

    response = client.get(
        f"/repos/-1/users/{seeded['user']}/profile",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28"},
    )
    assert response.status_code == 200
    data = response.json()

    assert data["summary"]["commits"] == 3
    assert data["summary"]["total_lines"] == 170
    assert data["summary"]["ai_lines"] == 55
    assert data["summary"]["human_lines"] == 115
    assert len(data["recent_commits"]) == 3


def test_user_profile_supports_independent_pagination(client: TestClient, db_session: Session) -> None:
    seeded = _seed_profile_data(db_session)

    response = client.get(
        f"/repos/{seeded['repo1']}/users/{seeded['user']}/profile",
        params={
            "start_date": "2026-02-01",
            "end_date": "2026-02-28",
            "commit_page": 2,
            "commit_page_size": 1,
            "ai_page": 1,
            "ai_page_size": 2,
        },
    )
    assert response.status_code == 200
    data = response.json()

    assert data["pagination"] == {"total": 2, "page": 2, "page_size": 1, "total_pages": 2}
    assert len(data["recent_commits"]) == 1
    assert data["recent_commits"][0]["commit_url"] == "sha-1"

    assert data["ai_records_pagination"] == {
        "total": 3,
        "page": 1,
        "page_size": 2,
        "total_pages": 2,
    }
    assert len(data["recent_ai_records"]) == 2
    assert data["recent_ai_records"][0]["event_id"] == "evt-1"
    assert data["recent_ai_records"][1]["event_id"] == "evt-2"


def test_user_profile_empty_user(client: TestClient, db_session: Session) -> None:
    seeded = _seed_profile_data(db_session)

    response = client.get(
        f"/repos/{seeded['repo1']}/users/{seeded['empty_user']}/profile",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28"},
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
        params={"start_date": "2026-02-01", "end_date": "2026-02-28"},
    )
    assert response.status_code == 404


def test_user_profile_rejects_invalid_date_range(client: TestClient, db_session: Session) -> None:
    seeded = _seed_profile_data(db_session)

    response = client.get(
        f"/repos/{seeded['repo1']}/users/{seeded['user']}/profile",
        params={"start_date": "2026-02-28", "end_date": "2026-02-01"},
    )

    assert response.status_code == 400
    assert "must be before or equal to end_date" in response.json()["detail"]


def test_ai_record_detail_returns_full_content(client: TestClient, db_session: Session) -> None:
    """验证 AI 记录详情接口会返回完整编辑内容。"""
    _seed_profile_data(db_session)

    response = client.get("/ai-records/1")

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == 1
    assert data["event_id"] == "evt-1"
    assert data["file_path"] == "app/main.py"
    assert data["lines_added_total"] == 120
    assert data["diff_content"].count("+line\n") == 120


def test_ai_record_detail_returns_404_for_unknown_record(client: TestClient, db_session: Session) -> None:
    """验证未知的 AI 记录会返回 404。"""
    _seed_profile_data(db_session)

    response = client.get("/ai-records/999999")

    assert response.status_code == 404
