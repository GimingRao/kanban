"""Tests for commits API date range behavior."""

from __future__ import annotations

from datetime import date, datetime

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from app.api import create_app
from app.core.db import Base
from app.core.models import CommitStat, Department, Repo, User

TEST_DATABASE_URL = "sqlite:///./test_commit_range_api.db"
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


def _seed_commit_data(db_session: Session) -> dict[str, int]:
    """构造用于提交明细日期区间测试的数据。"""
    repo = Repo(repo_key="repo-commit-range", name="Repo Commit Range", web_url="https://example.com/repo")
    department = Department(name="Dept Commit", parent_id=None, path="/1")
    user = User(git_name="commit-user", name="Commit User", department_id=None)
    db_session.add_all([repo, department, user])
    db_session.flush()
    user.department_id = department.id

    db_session.add_all(
        [
            CommitStat(
                repo_id=repo.id,
                user_id=user.id,
                commit_url="sha-in-1",
                patch_fingerprint="fp-in-1",
                committed_at=datetime(2026, 3, 1, 10, 0, 0),
                additions=10,
                files_changed=1,
                message="in 1",
                ai_generated_lines=4,
            ),
            CommitStat(
                repo_id=repo.id,
                user_id=user.id,
                commit_url="sha-in-2",
                patch_fingerprint="fp-in-2",
                committed_at=datetime(2026, 3, 5, 10, 0, 0),
                additions=20,
                files_changed=1,
                message="in 2",
                ai_generated_lines=8,
            ),
            CommitStat(
                repo_id=repo.id,
                user_id=user.id,
                commit_url="sha-out",
                patch_fingerprint="fp-out",
                committed_at=datetime(2026, 3, 6, 10, 0, 0),
                additions=30,
                files_changed=1,
                message="out",
                ai_generated_lines=12,
            ),
        ]
    )
    db_session.commit()
    return {"repo_id": repo.id, "department_id": department.id, "user_id": user.id}


def test_commits_by_user_filters_by_date_range(client: TestClient, db_session: Session) -> None:
    seeded = _seed_commit_data(db_session)

    response = client.get(
        "/commits/by-user",
        params={
            "repo_id": seeded["repo_id"],
            "user_id": seeded["user_id"],
            "start_date": "2026-03-01",
            "end_date": "2026-03-05",
            "page_size": 50,
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["period"] == {"start_date": "2026-03-01", "end_date": "2026-03-05"}
    assert data["pagination"]["total"] == 2
    assert [item["commit"]["url"] for item in data["items"]] == ["sha-in-2", "sha-in-1"]


def test_commits_by_department_filters_by_date_range(client: TestClient, db_session: Session) -> None:
    seeded = _seed_commit_data(db_session)

    response = client.get(
        "/commits/by-department",
        params={
            "repo_id": seeded["repo_id"],
            "department_id": seeded["department_id"],
            "start_date": "2026-03-01",
            "end_date": "2026-03-05",
            "page_size": 50,
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["pagination"]["total"] == 2
    assert all(item["commit"]["url"] != "sha-out" for item in data["items"])


def test_commits_reject_invalid_date_range(client: TestClient, db_session: Session) -> None:
    seeded = _seed_commit_data(db_session)

    response = client.get(
        "/commits/by-user",
        params={
            "repo_id": seeded["repo_id"],
            "user_id": seeded["user_id"],
            "start_date": "2026-03-06",
            "end_date": "2026-03-05",
        },
    )

    assert response.status_code == 400
    assert "must be before or equal to end_date" in response.json()["detail"]


def test_commits_reject_future_end_date(client: TestClient, db_session: Session) -> None:
    seeded = _seed_commit_data(db_session)

    response = client.get(
        "/commits/by-user",
        params={
            "repo_id": seeded["repo_id"],
            "user_id": seeded["user_id"],
            "start_date": "2026-03-01",
            "end_date": "2026-03-27",
        },
    )

    assert response.status_code == 400
    assert "cannot be later than today" in response.json()["detail"]


def test_commits_reject_too_large_date_range(client: TestClient, db_session: Session) -> None:
    seeded = _seed_commit_data(db_session)

    response = client.get(
        "/commits/by-user",
        params={
            "repo_id": seeded["repo_id"],
            "user_id": seeded["user_id"],
            "start_date": "2025-12-01",
            "end_date": "2026-03-26",
        },
    )

    assert response.status_code == 400
    assert "cannot exceed 93 days" in response.json()["detail"]

