"""认证登录接口测试。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import AuthSession, User
from app.domain.auth import service as auth_service

from tests.auth_test_support import auth_client, create_user, db_session, login, worker_directory


def test_login_auto_registers_new_email(auth_client, db_session: Session) -> None:
    """新邮箱首次登录时应自动注册并写入会话。"""
    response = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "new.user@example.com", "password": auth_service.DEFAULT_PASSWORD},
    )
    assert response.status_code == 200
    payload = response.json()["data"]

    user = db_session.execute(select(User).where(User.email == "new.user@example.com")).scalars().one()
    sessions = db_session.execute(select(AuthSession).where(AuthSession.user_id == user.id)).scalars().all()

    assert payload["email"] == "new.user@example.com"
    assert payload["created"] is True
    assert payload["must_change_password"] is True
    assert payload["has_bound_worker_profile"] is False
    assert payload["login_hint"] == auth_service.LOGIN_EMAIL_HINT
    assert response.cookies.get(auth_service.SESSION_COOKIE_NAME)
    assert len(sessions) == 1


def test_login_existing_email_returns_existing_user(auth_client, db_session: Session) -> None:
    """已存在邮箱登录时应复用原用户而不是重复创建。"""
    create_user(db_session, email="alice@example.com", git_name="alice")

    response = auth_client.post(
        "/api/v1/auth/login",
        json={"email": " Alice@example.com ", "password": auth_service.DEFAULT_PASSWORD},
    )
    assert response.status_code == 200

    users = db_session.execute(select(User).where(User.email == "alice@example.com")).scalars().all()
    assert len(users) == 1
    assert response.json()["data"]["created"] is False


def test_login_rejects_wrong_password(auth_client, db_session: Session) -> None:
    """密码错误时应返回统一认证错误码。"""
    create_user(db_session, email="alice@example.com", password="654321")

    response = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": auth_service.DEFAULT_PASSWORD},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "INVALID_CREDENTIALS"


def test_login_auto_binds_worker_profile_by_directory_email(auth_client, db_session: Session) -> None:
    """目录中存在同邮箱人员时，首次登录应自动补全工号和组织信息。"""
    login(auth_client, email="raoyu@example.com")

    user = db_session.execute(select(User).where(User.email == "raoyu@example.com")).scalars().one()
    assert user.worker_id == "001508"
    assert user.name == "饶宇"
    assert user.department is not None
    assert user.department.name == "平台开发部"
