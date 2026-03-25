"""Tests for daily trend metrics APIs."""

from __future__ import annotations

from datetime import date, datetime

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import CommitStat, DailyStat, Department, Repo, User

TEST_DATABASE_URL = "sqlite:///./test_metrics_trend.db"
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


def _seed_trend_data(db_session: Session) -> dict[str, int]:
    """准备仓库、部门、用户及按日趋势测试数据。"""
    repo = Repo(repo_key="repo-trend", name="Repo Trend", web_url="https://example.com/repo")
    department = Department(name="Engineering", parent_id=None, path="1/")
    db_session.add_all([repo, department])
    db_session.flush()

    alice = User(git_name="alice", name="Alice", department_id=department.id)
    bob = User(git_name="bob", name="Bob", department_id=department.id)
    db_session.add_all([alice, bob])
    db_session.flush()

    db_session.add_all(
        [
            DailyStat(repo_id=repo.id, user_id=alice.id, day=date(2026, 2, 10), added=100, commits_count=2),
            DailyStat(repo_id=repo.id, user_id=alice.id, day=date(2026, 2, 11), added=40, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=bob.id, day=date(2026, 2, 10), added=60, commits_count=1),
        ]
    )
    db_session.add_all(
        [
            CommitStat(
                repo_id=repo.id,
                user_id=alice.id,
                commit_url="alice-1",
                patch_fingerprint="alice-fp-1",
                committed_at=datetime(2026, 2, 10, 9, 0, 0),
                additions=100,
                files_changed=2,
                message="feat: alice day1",
                ai_generated_lines=30,
            ),
            CommitStat(
                repo_id=repo.id,
                user_id=alice.id,
                commit_url="alice-2",
                patch_fingerprint="alice-fp-2",
                committed_at=datetime(2026, 2, 11, 10, 0, 0),
                additions=40,
                files_changed=1,
                message="feat: alice day2",
                ai_generated_lines=10,
            ),
            CommitStat(
                repo_id=repo.id,
                user_id=bob.id,
                commit_url="bob-1",
                patch_fingerprint="bob-fp-1",
                committed_at=datetime(2026, 2, 10, 11, 0, 0),
                additions=60,
                files_changed=1,
                message="feat: bob day1",
                ai_generated_lines=15,
            ),
        ]
    )
    db_session.commit()
    return {"repo_id": repo.id, "department_id": department.id, "alice_id": alice.id}


def test_repo_trend_returns_daily_points(client: TestClient, db_session: Session) -> None:
    """仓库趋势接口应按真实日期区间返回连续日点。"""
    seeded = _seed_trend_data(db_session)

    response = client.get(
        "/metrics/repos/trend",
        params={
            "repo_id": seeded["repo_id"],
            "start_date": "2026-02-10",
            "end_date": "2026-02-11",
        },
    )
    assert response.status_code == 200
    data = response.json()

    assert data["period"] == {"start": "2026-02-10", "end": "2026-02-11"}
    assert [point["date"] for point in data["data_points"]] == ["2026-02-10", "2026-02-11"]
    day10 = next(point for point in data["data_points"] if point["date"] == "2026-02-10")
    day11 = next(point for point in data["data_points"] if point["date"] == "2026-02-11")
    assert day10["total_lines"] == 160
    assert day10["ai_lines"] == 45
    assert day10["day"] == 10
    assert day11["total_lines"] == 40
    assert day11["ai_lines"] == 10


def test_user_trend_returns_only_selected_user_data(client: TestClient, db_session: Session) -> None:
    """个人趋势接口应只返回当前用户的日趋势。"""
    seeded = _seed_trend_data(db_session)

    response = client.get(
        "/metrics/users/trend",
        params={
            "user_id": seeded["alice_id"],
            "repo_id": seeded["repo_id"],
            "start_date": "2026-02-10",
            "end_date": "2026-02-11",
        },
    )
    assert response.status_code == 200
    data = response.json()

    day10 = next(point for point in data["data_points"] if point["date"] == "2026-02-10")
    day11 = next(point for point in data["data_points"] if point["date"] == "2026-02-11")
    assert data["entity"]["type"] == "user"
    assert data["entity"]["id"] == seeded["alice_id"]
    assert day10["total_lines"] == 100
    assert day10["ai_lines"] == 30
    assert day10["active_users"] == 1
    assert day11["total_lines"] == 40
    assert day11["ai_lines"] == 10


def test_department_trend_includes_end_date(client: TestClient, db_session: Session) -> None:
    """部门趋势接口应按包含尾日的真实日期区间返回数据。"""
    seeded = _seed_trend_data(db_session)

    response = client.get(
        "/metrics/departments/trend",
        params={
            "department_id": seeded["department_id"],
            "start_date": "2026-02-10",
            "end_date": "2026-02-10",
        },
    )
    assert response.status_code == 200
    data = response.json()

    assert data["period"] == {"start": "2026-02-10", "end": "2026-02-10"}
    assert [point["date"] for point in data["data_points"]] == ["2026-02-10"]
    assert data["data_points"][0]["total_lines"] == 160
    assert data["data_points"][0]["ai_lines"] == 45


def test_repo_trend_rejects_future_end_date(client: TestClient, db_session: Session) -> None:
    """仓库趋势接口不允许结束日期晚于今天。"""
    seeded = _seed_trend_data(db_session)

    response = client.get(
        "/metrics/repos/trend",
        params={
            "repo_id": seeded["repo_id"],
            "start_date": "2026-03-24",
            "end_date": "2026-03-26",
        },
    )
    assert response.status_code == 400
    assert "cannot be later than today" in response.json()["detail"]


def test_repo_trend_rejects_start_date_after_end_date(client: TestClient, db_session: Session) -> None:
    """仓库趋势接口不允许开始日期晚于结束日期。"""
    seeded = _seed_trend_data(db_session)

    response = client.get(
        "/metrics/repos/trend",
        params={
            "repo_id": seeded["repo_id"],
            "start_date": "2026-02-12",
            "end_date": "2026-02-11",
        },
    )
    assert response.status_code == 400
    assert "must be before or equal to end_date" in response.json()["detail"]
