"""认证接口测试支持工具。"""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import AICodeRecord, CommitStat, Department, Repo, User
from app.domain.auth import service as auth_service
from app.domain.auth.security import hash_password
from app.domain.users.worker_directory import WorkerDirectory, WorkerProfile

TEST_DATABASE_URL = "sqlite:///./test_auth_api.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    """创建独立的认证测试数据库会话。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def worker_directory(monkeypatch: pytest.MonkeyPatch) -> WorkerDirectory:
    """注入固定的人员目录数据，覆盖登录自动绑定与工号绑定场景。"""
    directory = WorkerDirectory(
        {
            "001508": WorkerProfile(
                worker_id="001508",
                email="raoyu@example.com",
                name="饶宇",
                department_path=("研发中心", "平台开发部"),
            ),
            "002001": WorkerProfile(
                worker_id="002001",
                email="alice@example.com",
                name="Alice Chen",
                department_path=("海外业务部",),
            ),
            "900000123": WorkerProfile(
                worker_id="900000123",
                email="longid@example.com",
                name="长工号用户",
                department_path=("研发中心", "平台开发部", "后端组"),
            ),
        }
    )
    monkeypatch.setattr("app.domain.users.service.get_worker_directory", lambda: directory)
    return directory


@pytest.fixture
def auth_client(
    db_session: Session,
    worker_directory: WorkerDirectory,
    monkeypatch: pytest.MonkeyPatch,
) -> TestClient:
    """创建启用认证中间件的测试客户端，并让中间件与接口共用同一测试数据库。"""
    from app.api.dependencies import get_db_session

    app = create_app(require_auth=True)
    app.dependency_overrides[get_db_session] = lambda: db_session
    monkeypatch.setattr("app.api.auth_runtime.get_session_factory", lambda: (lambda: db_session))
    return TestClient(app, base_url="https://testserver")


def create_user(
    db_session: Session,
    *,
    email: str | None = None,
    git_name: str | None = None,
    name: str | None = None,
    worker_id: str | None = None,
    password: str = auth_service.DEFAULT_PASSWORD,
    must_change_password: bool = True,
    status: str = auth_service.ACTIVE_USER_STATUS,
) -> User:
    """创建带认证字段的测试用户。"""
    user = User(
        email=email,
        git_name=git_name,
        name=name,
        worker_id=worker_id,
        password_hash=hash_password(password),
        must_change_password=must_change_password,
        status=status,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def login(
    client: TestClient,
    *,
    worker_id: str,
    password: str = auth_service.DEFAULT_PASSWORD,
) -> dict:
    """调用登录接口并返回响应对象的 JSON 数据。"""
    response = client.post("/api/v1/auth/login", json={"worker_id": worker_id, "password": password})
    assert response.status_code == 200
    return response.json()


def seed_profile_data(db_session: Session, *, email: str, worker_id: str = "001508") -> User:
    """为个人主页接口准备仓库、提交与 AI 记录测试数据。"""
    repo_1 = Repo(repo_key="repo-1", name="Repo One", web_url="https://example.com/repo-1")
    repo_2 = Repo(repo_key="repo-2", name="Repo Two", web_url="https://example.com/repo-2")
    department = Department(name="平台开发部", parent_id=None, path="1/")
    user = User(
        email=email,
        git_name="raoyu",
        name="饶宇",
        worker_id=worker_id,
        department=department,
        password_hash=hash_password(auth_service.DEFAULT_PASSWORD),
        must_change_password=True,
        status=auth_service.ACTIVE_USER_STATUS,
    )
    db_session.add_all([repo_1, repo_2, department, user])
    db_session.flush()

    db_session.add_all(
        [
            CommitStat(
                repo_id=repo_1.id,
                user_id=user.id,
                commit_url="sha-1",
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
                commit_url="sha-2",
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
                commit_url="sha-3",
                patch_fingerprint="fp-3",
                committed_at=datetime(2026, 2, 12, 12, 0, 0),
                additions=20,
                files_changed=1,
                message="chore",
                ai_generated_lines=5,
            ),
        ]
    )

    db_session.add_all(
        [
            AICodeRecord(
                event_id="evt-1",
                ai_tool="claude-code",
                timestamp=datetime(2026, 2, 13, 9, 0, 0),
                repo_id=repo_1.id,
                user_id=user.id,
                file_path="app/main.py",
                diff_content="+line\n" * 120,
                lines_added_total=120,
                status="partially_matched",
            ),
            AICodeRecord(
                event_id="evt-2",
                ai_tool="cursor",
                timestamp=datetime(2026, 2, 12, 8, 30, 0),
                repo_id=repo_1.id,
                user_id=user.id,
                file_path="app/api/routes.py",
                diff_content="+short line",
                lines_added_total=1,
                status="fully_matched",
            ),
        ]
    )
    db_session.commit()
    db_session.refresh(user)
    return user
