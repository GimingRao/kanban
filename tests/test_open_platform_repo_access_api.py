from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.api.dependencies import get_current_active_user
from app.core.db import Base
from app.core.models import CommitStat, Repo, User


@pytest.fixture
def db_session(tmp_path: Path) -> Session:
    db_path = tmp_path / "test_open_platform_repo_access.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    testing_session_local = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    session = testing_session_local()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _build_client(db_session: Session, *, is_admin: bool, user_id: int = 1) -> TestClient:
    from app.api.dependencies import get_db_session

    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_current_active_user] = lambda: User(
        id=user_id,
        status="active",
        is_admin=is_admin,
        password_hash="hashed",
    )
    return TestClient(app)


def test_repo_access_admin_bypass(db_session: Session) -> None:
    repo = Repo(repo_key="group/project", name="project", web_url="https://gitlab.example.com/group/project")
    db_session.add(repo)
    db_session.commit()
    client = _build_client(db_session, is_admin=True)

    response = client.get("/api/v1/open-platform/repo-access", params={"repo_url": "https://gitlab.example.com/group/project.git"})

    assert response.status_code == 200
    assert response.json()["accessible"] is True
    assert response.json()["is_admin"] is True
    assert response.json()["repo_key"] == "group/project"


def test_repo_access_allows_user_with_commit_history(db_session: Session) -> None:
    repo = Repo(repo_key="group/project", name="project", web_url="https://gitlab.example.com/group/project")
    db_session.add(repo)
    db_session.flush()
    db_session.add(
        CommitStat(
            repo_id=repo.id,
            user_id=7,
            commit_url="https://gitlab.example.com/group/project/-/commit/abc123",
            patch_fingerprint="fingerprint-1",
            committed_at=datetime(2026, 4, 18, 10, 0, 0),
            additions=1,
            files_changed=1,
            diff_content="+print(1)",
        )
    )
    db_session.commit()
    client = _build_client(db_session, is_admin=False, user_id=7)

    response = client.get("/api/v1/open-platform/repo-access", params={"repo_url": "https://gitlab.example.com/group/project/"})

    assert response.status_code == 200
    assert response.json()["accessible"] is True
    assert response.json()["repo_key"] == "group/project"


def test_repo_access_rejects_user_without_commit_history(db_session: Session) -> None:
    repo = Repo(repo_key="group/project", name="project", web_url="https://gitlab.example.com/group/project")
    db_session.add(repo)
    db_session.commit()
    client = _build_client(db_session, is_admin=False, user_id=9)

    response = client.get("/api/v1/open-platform/repo-access", params={"repo_url": "https://gitlab.example.com/group/project"})

    assert response.status_code == 200
    assert response.json()["accessible"] is False
    assert response.json()["reason"] == "no_commit_access"


def test_repo_access_matches_alias(db_session: Session) -> None:
    repo = Repo(
        repo_key="group/project",
        name="project",
        web_url="https://gitlab.example.com/group/project",
        aliases_json='["https://legacy.example.com/group/project"]',
    )
    db_session.add(repo)
    db_session.flush()
    db_session.add(
        CommitStat(
            repo_id=repo.id,
            user_id=11,
            commit_url="https://gitlab.example.com/group/project/-/commit/def456",
            patch_fingerprint="fingerprint-2",
            committed_at=datetime(2026, 4, 18, 10, 0, 0),
            additions=2,
            files_changed=1,
            diff_content="+print(2)",
        )
    )
    db_session.commit()
    client = _build_client(db_session, is_admin=False, user_id=11)

    response = client.get("/api/v1/open-platform/repo-access", params={"repo_url": "https://legacy.example.com/group/project.git"})

    assert response.status_code == 200
    assert response.json()["accessible"] is True
    assert response.json()["repo_key"] == "group/project"


def test_repo_access_reports_repo_not_found(db_session: Session) -> None:
    client = _build_client(db_session, is_admin=False, user_id=3)

    response = client.get("/api/v1/open-platform/repo-access", params={"repo_url": "https://gitlab.example.com/group/missing"})

    assert response.status_code == 200
    assert response.json()["accessible"] is False
    assert response.json()["reason"] == "repo_not_found"
