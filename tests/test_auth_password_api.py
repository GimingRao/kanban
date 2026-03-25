"""认证密码修改接口测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api import create_app
from app.domain.auth import service as auth_service

from tests.auth_test_support import auth_client, create_user, db_session, login, worker_directory


def test_change_password_success_and_old_session_invalidated(
    auth_client,
    db_session: Session,
    monkeypatch,
) -> None:
    """修改密码成功后，旧会话应失效且新密码可继续使用。"""
    from app.api.dependencies import get_db_session

    create_user(db_session, email="alice@example.com", worker_id="002001")
    login(auth_client, worker_id="002001")
    old_token = auth_client.cookies.get(auth_service.SESSION_COOKIE_NAME)

    response = auth_client.patch(
        "/api/v1/auth/me/password",
        json={"old_password": auth_service.DEFAULT_PASSWORD, "new_password": "654321"},
    )
    assert response.status_code == 200
    new_token = auth_client.cookies.get(auth_service.SESSION_COOKIE_NAME)
    assert new_token
    assert new_token != old_token

    other_app = create_app(require_auth=True)
    other_app.dependency_overrides[get_db_session] = lambda: db_session
    monkeypatch.setattr("app.api.auth_runtime.get_session_factory", lambda: (lambda: db_session))
    old_client = TestClient(other_app, base_url="https://testserver")
    old_client.cookies.set(auth_service.SESSION_COOKIE_NAME, old_token)
    expired_response = old_client.get("/api/v1/auth/me")
    assert expired_response.status_code == 401
    assert expired_response.json()["code"] == "UNAUTHORIZED"

    relogin_response = auth_client.post(
        "/api/v1/auth/login",
        json={"worker_id": "002001", "password": "654321"},
    )
    assert relogin_response.status_code == 200


def test_change_password_rejects_wrong_old_password(auth_client, db_session: Session) -> None:
    """旧密码错误时不应允许修改。"""
    create_user(db_session, email="alice@example.com", worker_id="002001")
    login(auth_client, worker_id="002001")

    response = auth_client.patch(
        "/api/v1/auth/me/password",
        json={"old_password": "bad-old-password", "new_password": "654321"},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "INVALID_CREDENTIALS"


def test_logout_clears_session(auth_client, db_session: Session) -> None:
    """登出后应清理当前会话，后续请求不能继续访问受保护接口。"""
    create_user(db_session, email="alice@example.com", worker_id="002001")
    login(auth_client, worker_id="002001")

    response = auth_client.post("/api/v1/auth/logout")
    assert response.status_code == 200

    me_response = auth_client.get("/api/v1/auth/me")
    assert me_response.status_code == 401
    assert me_response.json()["code"] == "UNAUTHORIZED"
