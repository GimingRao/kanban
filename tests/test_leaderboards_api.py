"""Tests for leaderboard API pagination/search behavior."""

from __future__ import annotations

from datetime import date, datetime

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import CommitStat, DailyStat, Department, Repo, User

TEST_DATABASE_URL = "sqlite:///./test_leaderboards.db"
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


def _seed_base_data(db_session: Session) -> dict[str, int]:
    repo = Repo(repo_key="repo-1", name="Repo 1", web_url="https://example.com/repo-1")
    db_session.add(repo)
    db_session.flush()

    dept_a = Department(name="Dept A", parent_id=None, path="/1")
    dept_b = Department(name="Dept B", parent_id=None, path="/2")
    dept_zero = Department(name="Dept Zero", parent_id=None, path="/3")
    db_session.add_all([dept_a, dept_b, dept_zero])
    db_session.flush()

    users = [
        User(gitlab_user_id=101, username="alice", name="Alice Chen", department_id=dept_a.id),
        User(gitlab_user_id=102, username="bob", name="Bob Li", department_id=dept_a.id),
        User(gitlab_user_id=103, username="charlie", name="Charlie Wang", department_id=dept_b.id),
        User(gitlab_user_id=104, username="delta_x", name="Delta", department_id=dept_b.id),
        User(gitlab_user_id=105, username="zero_user", name="Zero User", department_id=dept_zero.id),
    ]
    db_session.add_all(users)
    db_session.flush()

    target_day = date(2026, 2, 10)
    db_session.add_all(
        [
            DailyStat(repo_id=repo.id, user_id=users[0].id, day=target_day, added=100, commits_count=2),
            DailyStat(repo_id=repo.id, user_id=users[1].id, day=target_day, added=50, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=users[2].id, day=target_day, added=30, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=users[3].id, day=target_day, added=20, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=users[4].id, day=target_day, added=0, commits_count=1),
        ]
    )

    commit_time = datetime(2026, 2, 10, 10, 0, 0)
    db_session.add_all(
        [
            CommitStat(
                repo_id=repo.id,
                user_id=users[0].id,
                commit_sha="sha-1",
                patch_fingerprint="fp-1",
                committed_at=commit_time,
                additions=100,
                files_changed=1,
                message="c1",
                ai_generated_lines=60,
            ),
            CommitStat(
                repo_id=repo.id,
                user_id=users[1].id,
                commit_sha="sha-2",
                patch_fingerprint="fp-2",
                committed_at=commit_time,
                additions=50,
                files_changed=1,
                message="c2",
                ai_generated_lines=10,
            ),
            CommitStat(
                repo_id=repo.id,
                user_id=users[2].id,
                commit_sha="sha-3",
                patch_fingerprint="fp-3",
                committed_at=commit_time,
                additions=30,
                files_changed=1,
                message="c3",
                ai_generated_lines=15,
            ),
            CommitStat(
                repo_id=repo.id,
                user_id=users[3].id,
                commit_sha="sha-4",
                patch_fingerprint="fp-4",
                committed_at=commit_time,
                additions=20,
                files_changed=1,
                message="c4",
                ai_generated_lines=10,
            ),
            CommitStat(
                repo_id=repo.id,
                user_id=users[4].id,
                commit_sha="sha-5",
                patch_fingerprint="fp-5",
                committed_at=commit_time,
                additions=0,
                files_changed=1,
                message="c5",
                ai_generated_lines=0,
            ),
        ]
    )

    db_session.commit()

    return {
        "dept_zero_id": dept_zero.id,
        "zero_user_id": users[4].id,
    }


def test_users_search_match_name(client: TestClient, db_session: Session) -> None:
    _seed_base_data(db_session)

    response = client.get("/leaderboards/users", params={"year": 2026, "month": 2, "search": "Alice"})
    assert response.status_code == 200
    data = response.json()

    assert data["pagination"]["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["user"]["name"] == "Alice Chen"


def test_users_search_match_username(client: TestClient, db_session: Session) -> None:
    _seed_base_data(db_session)

    response = client.get("/leaderboards/users", params={"year": 2026, "month": 2, "search": "delta_"})
    assert response.status_code == 200
    data = response.json()

    assert data["pagination"]["total"] == 1
    assert data["items"][0]["user"]["username"] == "delta_x"


def test_users_empty_search_equals_no_search(client: TestClient, db_session: Session) -> None:
    _seed_base_data(db_session)

    base_resp = client.get("/leaderboards/users", params={"year": 2026, "month": 2, "page_size": 50})
    empty_resp = client.get("/leaderboards/users", params={"year": 2026, "month": 2, "search": "   ", "page_size": 50})

    assert base_resp.status_code == 200
    assert empty_resp.status_code == 200

    base_data = base_resp.json()
    empty_data = empty_resp.json()

    assert empty_data["pagination"] == base_data["pagination"]
    assert [item["user"]["id"] for item in empty_data["items"]] == [
        item["user"]["id"] for item in base_data["items"]
    ]


def test_users_exclude_zero_total_lines(client: TestClient, db_session: Session) -> None:
    seeded = _seed_base_data(db_session)

    response = client.get("/leaderboards/users", params={"year": 2026, "month": 2, "page_size": 50})
    assert response.status_code == 200
    data = response.json()

    user_ids = [item["user"]["id"] for item in data["items"]]
    assert seeded["zero_user_id"] not in user_ids


def test_departments_exclude_zero_total_lines(client: TestClient, db_session: Session) -> None:
    seeded = _seed_base_data(db_session)

    response = client.get("/leaderboards/departments", params={"year": 2026, "month": 2, "page_size": 50})
    assert response.status_code == 200
    data = response.json()

    dept_ids = [item["department"]["id"] for item in data["items"]]
    assert seeded["dept_zero_id"] not in dept_ids


def test_users_pagination_fields_and_rank_offset(client: TestClient, db_session: Session) -> None:
    _seed_base_data(db_session)

    response = client.get(
        "/leaderboards/users",
        params={"year": 2026, "month": 2, "sort": "total_lines", "page": 2, "page_size": 2},
    )
    assert response.status_code == 200
    data = response.json()

    assert data["pagination"] == {"total": 4, "page": 2, "page_size": 2, "total_pages": 2}
    assert len(data["items"]) == 2
    assert data["items"][0]["rank"] == 3
    assert data["items"][1]["rank"] == 4


def test_departments_pagination_fields_and_rank_offset(client: TestClient, db_session: Session) -> None:
    _seed_base_data(db_session)

    response = client.get(
        "/leaderboards/departments",
        params={"year": 2026, "month": 2, "sort": "total_lines", "page": 2, "page_size": 1},
    )
    assert response.status_code == 200
    data = response.json()

    assert data["pagination"] == {"total": 2, "page": 2, "page_size": 1, "total_pages": 2}
    assert len(data["items"]) == 1
    assert data["items"][0]["rank"] == 2


def test_users_sort_by_ai_ratio_desc(client: TestClient, db_session: Session) -> None:
    _seed_base_data(db_session)

    response = client.get(
        "/leaderboards/users",
        params={"year": 2026, "month": 2, "sort": "ai_ratio", "page_size": 50},
    )
    assert response.status_code == 200
    data = response.json()

    ratios = [item["metrics"]["ai_ratio"] for item in data["items"]]
    assert ratios == sorted(ratios, reverse=True)
