"""Tests for repo metadata management API."""

from __future__ import annotations

from fastapi.testclient import TestClient
import json
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import Repo
from app.domain.users.service import _clear_repo_resolution_cache, _get_repo_resolution_cache_snapshot, resolve_repo

TEST_DATABASE_URL = "sqlite:///./test_repo_project_api.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(autouse=True)
def clear_repo_cache_after_test() -> None:
    """每个测试前后清空仓库解析缓存，避免相互影响。"""
    _clear_repo_resolution_cache()
    yield
    _clear_repo_resolution_cache()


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
        _clear_repo_resolution_cache()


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
            "aliases": [],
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
    assert response.json()["aliases"] == []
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
    assert response.json()["aliases"] == []
    db_session.refresh(repo)
    assert repo.project_name is None


def test_patch_repo_normalizes_and_deduplicates_aliases(client: TestClient, db_session: Session) -> None:
    """验证仓库 alias 会标准化、去重并排除主地址。"""
    repo = Repo(
        repo_key="group/repo-d",
        name="Repo D",
        web_url="https://example.com/group/repo-d",
    )
    db_session.add(repo)
    db_session.commit()

    response = client.patch(
        f"/repos/{repo.id}",
        json={
            "aliases": [
                "https://example.com/group/repo-d.git/",
                " https://example.com/group/repo-d-alias.git ",
                "https://example.com/group/repo-d-alias/",
                "",
                "https://example.com/group/repo-d-second",
            ]
        },
    )

    assert response.status_code == 200
    assert response.json()["aliases"] == [
        "https://example.com/group/repo-d-alias",
        "https://example.com/group/repo-d-second",
    ]
    db_session.refresh(repo)
    assert json.loads(repo.aliases_json or "[]") == [
        "https://example.com/group/repo-d-alias",
        "https://example.com/group/repo-d-second",
    ]


def test_patch_repo_refreshes_resolution_cache_immediately(client: TestClient, db_session: Session) -> None:
    """验证更新 alias 后无需重启即可命中新 alias。"""
    _clear_repo_resolution_cache()
    repo = Repo(
        repo_key="group/repo-e",
        name="Repo E",
        web_url="https://example.com/group/repo-e",
    )
    db_session.add(repo)
    db_session.commit()

    response = client.patch(
        f"/repos/{repo.id}",
        json={"aliases": ["https://example.com/legacy/repo-e.git"]},
    )

    assert response.status_code == 200
    assert _get_repo_resolution_cache_snapshot()["https://example.com/legacy/repo-e"] == repo.id
    resolved_repo = resolve_repo(
        db_session,
        repo_key="legacy/repo-e",
        repo_url="https://example.com/legacy/repo-e/",
    )
    assert resolved_repo is not None
    assert resolved_repo.id == repo.id


def test_patch_repo_returns_existing_aliases_when_only_project_name_changes(client: TestClient, db_session: Session) -> None:
    """验证只更新项目名时仍返回已存在的 alias。"""
    repo = Repo(
        repo_key="group/repo-f",
        name="Repo F",
        project_name="Legacy Project",
        web_url="https://example.com/group/repo-f",
        aliases_json='["https://example.com/legacy/repo-f"]',
    )
    db_session.add(repo)
    db_session.commit()

    response = client.patch(f"/repos/{repo.id}", json={"project_name": "Shared Project"})

    assert response.status_code == 200
    assert response.json()["project_name"] == "Shared Project"
    assert response.json()["aliases"] == ["https://example.com/legacy/repo-f"]
    db_session.refresh(repo)
    assert repo.project_name == "Shared Project"
    assert repo.aliases == ("https://example.com/legacy/repo-f",)






































































































