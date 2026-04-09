"""Tests for admin label management APIs."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.api.dependencies import get_current_active_user
from app.core.db import Base
from app.core.models import Label, ProjectLabel, Skill, User


@pytest.fixture
def db_session(tmp_path: Path) -> Session:
    """创建隔离的测试数据库会话。"""
    db_path = tmp_path / "test_labels_api.db"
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


def _build_client(db_session: Session, *, is_admin: bool) -> TestClient:
    from app.api.dependencies import get_db_session

    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_current_active_user] = lambda: User(
        id=1 if is_admin else 2,
        status="active",
        is_admin=is_admin,
        password_hash="hashed",
    )
    return TestClient(app)


@pytest.fixture
def admin_client(db_session: Session) -> TestClient:
    return _build_client(db_session, is_admin=True)


@pytest.fixture
def non_admin_client(db_session: Session) -> TestClient:
    return _build_client(db_session, is_admin=False)


def _seed_label_usage(db_session: Session) -> None:
    owner = User(id=10, email="owner@example.com", password_hash="hashed", status="active")
    label_platform = Label(name="平台")
    label_skill = Label(name="技能")
    db_session.add_all([owner, label_platform, label_skill])
    db_session.flush()

    skill = Skill(
        name="Platform Helper",
        version="1.0.0",
        user_id=owner.id,
        description="desc",
        path="skills/1/platform-helper.zip",
        download_count=0,
    )
    skill.labels = [label_skill]
    db_session.add(skill)
    db_session.add(ProjectLabel(project_name="Platform/Kanban", label_id=label_platform.id))
    db_session.commit()


def test_list_labels_returns_usage_counts(admin_client: TestClient, db_session: Session) -> None:
    """验证标签列表返回 skills 和 projects 引用统计。"""
    _seed_label_usage(db_session)

    response = admin_client.get("/api/v1/labels")

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {"id": 1, "name": "平台", "skill_count": 0, "project_count": 1},
            {"id": 2, "name": "技能", "skill_count": 1, "project_count": 0},
        ]
    }


def test_create_update_delete_label_require_admin(non_admin_client: TestClient, db_session: Session) -> None:
    """验证标签管理写接口要求管理员权限。"""
    db_session.add(Label(name="已有"))
    db_session.commit()

    assert non_admin_client.post("/api/v1/labels", json={"name": "新标签"}).status_code == 403
    assert non_admin_client.patch("/api/v1/labels/1", json={"name": "重命名"}).status_code == 403
    assert non_admin_client.delete("/api/v1/labels/1").status_code == 403


def test_create_and_rename_label(admin_client: TestClient, db_session: Session) -> None:
    """验证管理员可创建和重命名标签。"""
    create_response = admin_client.post("/api/v1/labels", json={"name": " 新标签 "})

    assert create_response.status_code == 200
    created = create_response.json()
    assert created == {"id": 1, "name": "新标签", "skill_count": 0, "project_count": 0}

    update_response = admin_client.patch(f"/api/v1/labels/{created['id']}", json={"name": "平台标签"})

    assert update_response.status_code == 200
    assert update_response.json() == {"id": 1, "name": "平台标签", "skill_count": 0, "project_count": 0}


def test_delete_label_rejects_when_referenced(admin_client: TestClient, db_session: Session) -> None:
    """验证已被引用的标签不能删除。"""
    _seed_label_usage(db_session)

    response = admin_client.delete("/api/v1/labels/1")

    assert response.status_code == 409
    assert response.json()["code"] == "LABEL_IN_USE"
