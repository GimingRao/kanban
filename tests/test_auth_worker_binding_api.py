"""认证工号绑定接口测试。"""

from __future__ import annotations

from sqlalchemy.orm import Session

from tests.auth_test_support import auth_client, create_user, db_session, login, worker_directory


def test_unbound_user_is_blocked_from_main_business_api(auth_client, db_session: Session) -> None:
    """未绑定工号的已登录用户访问主业务接口时应被拦截。"""
    create_user(db_session, email="new.user@example.com")
    login(auth_client, email="new.user@example.com")

    response = auth_client.get("/repos")
    assert response.status_code == 403
    assert response.json()["code"] == "PROFILE_INCOMPLETE"


def test_bind_worker_profile_success(auth_client, db_session: Session) -> None:
    """未绑定用户应可通过认证接口补绑工号。"""
    create_user(db_session, email="new.user@example.com")
    login(auth_client, email="new.user@example.com")

    response = auth_client.patch("/api/v1/auth/me/worker-profile", json={"worker_id": "001508"})
    assert response.status_code == 200
    data = response.json()["data"]

    assert data["worker_id"] == "001508"
    assert data["has_bound_worker_profile"] is True

    me_response = auth_client.get("/api/v1/auth/me")
    assert me_response.status_code == 200
    assert me_response.json()["data"]["worker_id"] == "001508"


def test_bind_worker_profile_rejects_unknown_worker_id(auth_client, db_session: Session) -> None:
    """不存在的工号应返回统一错误码。"""
    create_user(db_session, email="new.user@example.com")
    login(auth_client, email="new.user@example.com")

    response = auth_client.patch("/api/v1/auth/me/worker-profile", json={"worker_id": "001999"})
    assert response.status_code == 404
    assert response.json()["code"] == "WORKER_ID_NOT_FOUND"


def test_bind_worker_profile_rejects_already_bound_worker_id(auth_client, db_session: Session) -> None:
    """已被其他用户占用的工号不允许重复绑定。"""
    create_user(db_session, email="owner@example.com", worker_id="001508")
    create_user(db_session, email="new.user@example.com")
    login(auth_client, email="new.user@example.com")

    response = auth_client.patch("/api/v1/auth/me/worker-profile", json={"worker_id": "001508"})
    assert response.status_code == 400
    assert response.json()["code"] == "WORKER_ID_ALREADY_BOUND"
