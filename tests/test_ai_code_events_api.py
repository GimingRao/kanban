from __future__ import annotations

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import AICodeRecord, Repo, User

TEST_DATABASE_URL = "sqlite:///./test_ai_code_events.db"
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


@pytest.fixture
def auth_client(db_session: Session) -> TestClient:
    """创建启用登录态中间件的测试客户端，用于验证 AI 入库接口匿名放行。"""
    from app.api.dependencies import get_db_session

    app = create_app(require_auth=True)
    app.dependency_overrides[get_db_session] = lambda: db_session
    return TestClient(app)


def _seed_users(db_session: Session) -> dict[str, int]:
    email_user = User(
        git_name="raoyu",
        name="RaoYu",
        email="2425198313@qq.com",
        worker_id="email-owner",
    )
    worker_user = User(
        git_name="worker-owner",
        name="Worker Owner",
        email="worker@example.com",
        worker_id="001508",
    )
    db_session.add_all([email_user, worker_user])
    db_session.commit()
    return {"email_user_id": email_user.id, "worker_user_id": worker_user.id}


def _build_payload() -> dict[str, object]:
    return {
        "event_id": "fb5c46f5-f687-4d2f-86c9-3e1603319c7a",
        "timestamp": "2026-03-12T07:21:53.950Z",
        "source": "claude",
        "worker_id": "001508",
        "git": {
            "repo_name": "ronds.supercare.backend",
            "remote_url": "http://172.16.0.9:30000/taurus/ronds.supercare.backend.git",
            "user.name": "RaoYu",
            "user.email": "2425198313@qq.com",
        },
        "file": {
            "path": "01.src/supercarecore/Ronds.SuperCare.Diagnosis/Data/DataAppService.cs",
            "operation": "edit",
        },
        "changes": {
            "added_content": 'Logger.LogInformation("done");',
            "added": 1,
            "removed": 1,
        },
    }


def test_ingest_ai_code_event_prefers_email_match(client: TestClient, db_session: Session) -> None:
    seeded = _seed_users(db_session)

    response = client.post("/api/v1/ai-code-events", json=_build_payload())

    assert response.status_code == 201
    data = response.json()
    assert data["status"] == "stored"
    assert data["user_id"] == seeded["email_user_id"]

    record = db_session.execute(
        select(AICodeRecord).where(AICodeRecord.event_id == "fb5c46f5-f687-4d2f-86c9-3e1603319c7a")
    ).scalars().one()
    assert record.user_id == seeded["email_user_id"]
    assert record.user_id != seeded["worker_user_id"]
    assert record.ai_tool == "claude"

    repo = db_session.execute(
        select(Repo).where(Repo.web_url == "http://172.16.0.9:30000/taurus/ronds.supercare.backend")
    ).scalars().one()
    assert repo.repo_key == "taurus/ronds.supercare.backend"
    assert data["repo_id"] == repo.id
    assert record.repo_id == repo.id


def test_ingest_ai_code_event_falls_back_to_git_name(client: TestClient, db_session: Session) -> None:
    seeded = _seed_users(db_session)
    payload = _build_payload()
    payload["event_id"] = "evt-git-name-fallback"
    payload["git"]["user.email"] = "missing@example.com"

    response = client.post("/api/v1/ai-code-events", json=payload)

    assert response.status_code == 201
    data = response.json()
    assert data["user_id"] == seeded["email_user_id"]

    record = db_session.execute(
        select(AICodeRecord).where(AICodeRecord.event_id == "evt-git-name-fallback")
    ).scalars().one()
    assert record.user_id == seeded["email_user_id"]


def test_ai_code_event_endpoint_is_public_when_auth_enabled(auth_client: TestClient, db_session: Session) -> None:
    """验证启用鉴权后，供外部服务写入 AI 记录的接口仍允许匿名访问。"""
    seeded = _seed_users(db_session)
    payload = _build_payload()
    payload["event_id"] = "evt-auth-public-ai-code"

    response = auth_client.post("/api/v1/ai-code-events", json=payload)

    assert response.status_code == 201
    data = response.json()
    assert data["status"] == "stored"
    assert data["user_id"] == seeded["email_user_id"]
