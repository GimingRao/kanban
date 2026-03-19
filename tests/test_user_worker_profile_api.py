"""Tests for worker profile search and binding APIs."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import User
from app.domain.users.worker_directory import WorkerDirectory, WorkerProfile

TEST_DATABASE_URL = "sqlite:///./test_user_worker_profile.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture
def db_session() -> Session:
    """创建独立的测试会话。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def worker_directory(monkeypatch: pytest.MonkeyPatch) -> WorkerDirectory:
    """为测试注入固定的飞书人员目录。"""
    directory = WorkerDirectory(
        {
            "001508": WorkerProfile(
                worker_id="001508",
                email="raoyu@example.com",
                name="饶宇",
                department_path=("研发中心", "平台开发部"),
            ),
            "900000123": WorkerProfile(
                worker_id="900000123",
                email="longid@example.com",
                name="长工号用户",
                department_path=("研发中心", "平台开发部", "后端组"),
            ),
            "002001": WorkerProfile(
                worker_id="002001",
                email="alice@example.com",
                name="Alice Chen",
                department_path=("海外业务部",),
            ),
        }
    )
    monkeypatch.setattr("app.domain.users.service.get_worker_directory", lambda: directory)
    return directory


@pytest.fixture
def client(db_session: Session, worker_directory: WorkerDirectory) -> TestClient:
    """创建绑定数据库会话的测试客户端。"""
    from app.api.dependencies import get_db_session

    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    return TestClient(app)


def _create_user(
    db_session: Session,
    *,
    git_name: str,
    name: str | None = None,
    email: str | None = None,
    worker_id: str | None = None,
) -> User:
    """创建测试用户。"""
    user = User(git_name=git_name, name=name, email=email, worker_id=worker_id)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def test_search_worker_profiles_matches_by_worker_id(client: TestClient) -> None:
    """按工号搜索应返回匹配结果。"""
    response = client.get("/worker-profiles", params={"query": "0015"})
    assert response.status_code == 200
    assert response.json()["items"][0]["worker_id"] == "001508"


def test_search_worker_profiles_matches_by_name(client: TestClient) -> None:
    """按姓名搜索应返回匹配结果。"""
    response = client.get("/worker-profiles", params={"query": "饶"})
    assert response.status_code == 200
    assert response.json()["items"][0]["name"] == "饶宇"


def test_search_worker_profiles_matches_by_email(client: TestClient) -> None:
    """按邮箱搜索应返回匹配结果。"""
    response = client.get("/worker-profiles", params={"query": "alice@"})
    assert response.status_code == 200
    assert response.json()["items"][0]["email"] == "alice@example.com"


def test_bind_worker_profile_accepts_six_digit_worker_id(client: TestClient, db_session: Session) -> None:
    """应允许绑定合法 6 位工号并回填资料。"""
    user = _create_user(db_session, git_name="raoyu")

    response = client.patch(f"/users/{user.id}/worker-profile", json={"worker_id": "001508"})
    assert response.status_code == 200
    data = response.json()

    assert data["worker_id"] == "001508"
    assert data["name"] == "饶宇"
    assert data["email"] == "raoyu@example.com"

    db_session.refresh(user)
    assert user.department is not None
    assert user.department.name == "平台开发部"


def test_bind_worker_profile_accepts_long_worker_id_starting_with_nine(
    client: TestClient,
    db_session: Session,
) -> None:
    """应允许绑定 9 开头的长工号。"""
    user = _create_user(db_session, git_name="longid")

    response = client.patch(f"/users/{user.id}/worker-profile", json={"worker_id": "900000123"})
    assert response.status_code == 200
    assert response.json()["worker_id"] == "900000123"


def test_bind_worker_profile_populates_name_email_and_department(
    client: TestClient,
    db_session: Session,
) -> None:
    """绑定成功后应从目录回填姓名、邮箱和部门。"""
    user = _create_user(db_session, git_name="longid", name="旧名字", email="old@example.com")

    response = client.patch(f"/users/{user.id}/worker-profile", json={"worker_id": "900000123"})
    assert response.status_code == 200

    db_session.refresh(user)
    assert user.name == "长工号用户"
    assert user.email == "longid@example.com"
    assert user.department is not None
    assert user.department.name == "后端组"


def test_bind_worker_profile_rejects_non_numeric_worker_id(
    client: TestClient,
    db_session: Session,
) -> None:
    """非法工号格式应返回 400。"""
    user = _create_user(db_session, git_name="bad-id")

    response = client.patch(f"/users/{user.id}/worker-profile", json={"worker_id": "abc123"})
    assert response.status_code == 400
    assert "6-digit number or a numeric value starting with 9" in response.json()["detail"]


def test_bind_worker_profile_rejects_unknown_worker_id(
    client: TestClient,
    db_session: Session,
) -> None:
    """目录中不存在的工号应返回 404。"""
    user = _create_user(db_session, git_name="missing")

    response = client.patch(f"/users/{user.id}/worker-profile", json={"worker_id": "001999"})
    assert response.status_code == 404
    assert response.json()["detail"] == "worker_id not found"


def test_bind_worker_profile_rejects_existing_worker_id(
    client: TestClient,
    db_session: Session,
) -> None:
    """已被其他用户占用的工号应返回 400。"""
    _create_user(db_session, git_name="owner", worker_id="001508")
    another_user = _create_user(db_session, git_name="another")

    response = client.patch(f"/users/{another_user.id}/worker-profile", json={"worker_id": "001508"})
    assert response.status_code == 400
    assert response.json()["detail"] == "worker_id already exists"
