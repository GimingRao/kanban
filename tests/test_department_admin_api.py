"""Tests for admin-only department and user management APIs."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.api.dependencies import get_current_active_user
from app.core.db import Base
from app.core.models import Department, User


@pytest.fixture
def db_session(tmp_path: Path) -> Session:
    """创建隔离的测试数据库会话。"""
    db_path = tmp_path / "test_department_admin_api.db"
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


def _seed_department_data(db_session: Session) -> dict[str, int]:
    root = Department(name="研发中心", parent_id=None, path="1/")
    db_session.add(root)
    db_session.flush()
    user = User(name="Alice", password_hash="hashed", status="active", department_id=root.id)
    db_session.add(user)
    db_session.commit()
    return {"department_id": root.id, "user_id": user.id}


def test_department_and_user_management_read_endpoints_require_admin(
    non_admin_client: TestClient,
    db_session: Session,
) -> None:
    """验证管理页相关读接口要求管理员权限。"""
    seeded = _seed_department_data(db_session)

    assert non_admin_client.get("/departments/tree").status_code == 403
    assert non_admin_client.get(f"/departments/{seeded['department_id']}/users").status_code == 403
    assert non_admin_client.get("/worker-profiles").status_code == 403


def test_department_and_user_management_write_endpoints_require_admin(
    non_admin_client: TestClient,
    db_session: Session,
) -> None:
    """验证管理页相关写接口要求管理员权限。"""
    seeded = _seed_department_data(db_session)

    assert non_admin_client.post("/departments", json={"name": "后端组", "parent_id": seeded["department_id"]}).status_code == 403
    assert non_admin_client.delete(f"/departments/{seeded['department_id']}").status_code == 403
    assert non_admin_client.patch("/users/department", json={"user_ids": [seeded["user_id"]], "department_id": None}).status_code == 403
    assert non_admin_client.patch(
        f"/users/{seeded['user_id']}/worker-profile",
        json={"worker_id": "001508"},
    ).status_code == 403


def test_admin_can_read_departments_tree(admin_client: TestClient, db_session: Session) -> None:
    """验证管理员可访问部门树接口。"""
    seeded = _seed_department_data(db_session)

    response = admin_client.get("/departments/tree")

    assert response.status_code == 200
    assert response.json()[0]["id"] == seeded["department_id"]


def test_admin_can_search_and_paginate_department_users(admin_client: TestClient, db_session: Session) -> None:
    """验证管理员可按关键字搜索并分页读取部门用户。"""
    root = Department(name="研发中心", parent_id=None, path="1/")
    db_session.add(root)
    db_session.flush()
    db_session.add_all(
        [
            User(name="Alice", email="alice@example.com", worker_id="A001", password_hash="hashed", status="active", department_id=root.id),
            User(name="Bob", email="bob@example.com", worker_id="B001", password_hash="hashed", status="active", department_id=root.id),
            User(name="Bobby", email="bobby@example.com", worker_id="B002", password_hash="hashed", status="active", department_id=root.id),
        ]
    )
    db_session.commit()

    response = admin_client.get(f"/departments/{root.id}/users", params={"search": "bob", "page": 1, "page_size": 1})

    assert response.status_code == 200
    payload = response.json()
    assert payload["pagination"] == {"total": 2, "page": 1, "page_size": 1, "total_pages": 2}
    assert len(payload["items"]) == 1
    assert payload["items"][0]["name"] == "Bob"
