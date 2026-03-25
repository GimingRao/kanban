"""认证工号绑定接口测试。"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.domain.auth import service as auth_service

from tests.auth_test_support import auth_client, create_user, db_session, login, worker_directory


def test_unbound_user_is_blocked_from_main_business_api(auth_client, db_session: Session) -> None:
    """未绑定工号的已登录用户访问主业务接口时应被拦截。"""
    user = create_user(db_session, email="new.user@example.com")
    raw_token = auth_service.create_session(db_session, user)
    db_session.commit()
    auth_client.cookies.set(auth_service.SESSION_COOKIE_NAME, raw_token)

    response = auth_client.get("/repos")
    assert response.status_code == 403
    assert response.json()["code"] == "PROFILE_INCOMPLETE"


def test_bind_worker_profile_success(auth_client, db_session: Session) -> None:
    """未绑定用户应可通过认证接口直接补绑工号。"""
    create_user(db_session, email="alice@example.com", worker_id="001508", password="654321")
    login(auth_client, worker_id="001508", password="654321")

    response = auth_client.patch("/api/v1/auth/me/worker-profile", json={"worker_id": "002001"})
    assert response.status_code == 200
    data = response.json()["data"]

    assert data["worker_id"] == "002001"
    assert data["name"] == "Alice Chen"
    assert data["department"] == "海外业务部"
    assert data["has_bound_worker_profile"] is True


def test_bind_worker_profile_rejects_worker_id_without_directory_record(
    auth_client,
    db_session: Session,
) -> None:
    """当前用户绑定工号时不应再依赖人员目录。"""
    create_user(db_session, email="alice@example.com", worker_id="001508", password="654321")
    login(auth_client, worker_id="001508", password="654321")

    response = auth_client.patch("/api/v1/auth/me/worker-profile", json={"worker_id": "001999"})
    assert response.status_code == 404
    assert response.json()["code"] == "WORKER_ID_NOT_FOUND"


def test_bind_worker_profile_rejects_invalid_worker_id(auth_client, db_session: Session) -> None:
    """非法工号格式应返回统一错误码。"""
    create_user(db_session, email="alice@example.com", worker_id="001508", password="654321")
    login(auth_client, worker_id="001508", password="654321")

    response = auth_client.patch("/api/v1/auth/me/worker-profile", json={"worker_id": "abc123"})
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_WORKER_ID"


def test_bind_worker_profile_rejects_already_bound_worker_id(auth_client, db_session: Session) -> None:
    """已被其他用户占用的工号不允许重复绑定。"""
    create_user(db_session, email="owner@example.com", worker_id="001508", password="654321")
    create_user(db_session, email="alice@example.com", worker_id="002001", password="654321")
    login(auth_client, worker_id="002001", password="654321")

    response = auth_client.patch("/api/v1/auth/me/worker-profile", json={"worker_id": "001508"})
    assert response.status_code == 400
    assert response.json()["code"] == "WORKER_ID_ALREADY_BOUND"
