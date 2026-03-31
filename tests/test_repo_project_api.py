"""Tests for repo project_name management API."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import Repo

TEST_DATABASE_URL = "sqlite:///./test_repo_project_api.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture
def db_session() -> Session:
    """创建测试数据库会话。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(db_session: Session) -> TestClient:
    """创建使用测试数据库的 FastAPI 客户端。"""
    from app.api.dependencies import get_db_session

    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    return TestClient(app)


def test_list_repos_returns_project_name(client: TestClient, db_session: Session) -> None:
    """验证仓库列表接口会返回 project_name 字段。"""
    db_session.add(
        Repo(
            repo_key="group/repo-a",
            name="Repo A",
            project_name="Project Alpha",
            web_url="https://example.com/group/repo-a",
        )
    )
    db_session.commit()

    response = client.get("/repos")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": 1,
            "name": "Repo A",
            "repo_key": "group/repo-a",
            "project_name": "Project Alpha",
            "web_url": "https://example.com/group/repo-a",
        }
    ]


def test_patch_repo_updates_project_name(client: TestClient, db_session: Session) -> None:
    """验证可以为仓库设置项目名。"""
    repo = Repo(repo_key="group/repo-b", name="Repo B", web_url="https://example.com/group/repo-b")
    db_session.add(repo)
    db_session.commit()

    response = client.patch(f"/repos/{repo.id}", json={"project_name": "Shared Project"})

    assert response.status_code == 200
    assert response.json()["project_name"] == "Shared Project"
    db_session.refresh(repo)
    assert repo.project_name == "Shared Project"


def test_patch_repo_can_clear_project_name(client: TestClient, db_session: Session) -> None:
    """验证可以清空仓库项目名。"""
    repo = Repo(
        repo_key="group/repo-c",
        name="Repo C",
        project_name="Legacy Project",
        web_url="https://example.com/group/repo-c",
    )
    db_session.add(repo)
    db_session.commit()

    response = client.patch(f"/repos/{repo.id}", json={"project_name": "   "})

    assert response.status_code == 200
    assert response.json()["project_name"] is None
    db_session.refresh(repo)
    assert repo.project_name is None
