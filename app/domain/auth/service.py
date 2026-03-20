from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.models import AuthSession, User
from app.domain.auth.security import (
    generate_session_token,
    hash_password,
    hash_session_token,
    verify_password,
)
from app.domain.users.service import bind_user_worker_profile, update_user_from_worker_profile
from app.domain.users.worker_directory import get_worker_directory
from app.utils import Normalizer


DEFAULT_PASSWORD = "123456"
ACTIVE_USER_STATUS = "active"
SESSION_COOKIE_NAME = "kanban_session"
SESSION_TTL_DAYS = 7
LOGIN_EMAIL_HINT = (
    "开发机上执行 git config user.email 得到的邮箱即为登录邮箱；"
    "该邮箱已用于 AI 记录分析，后续请勿更改。"
)


@dataclass(slots=True)
class LoginResult:
    """封装登录结果，便于接口层设置 cookie。"""

    user: User
    session_token: str
    created: bool


@dataclass(slots=True)
class SessionUserResult:
    """封装 session 解析结果。"""

    user: User | None
    auth_session: AuthSession | None


@dataclass(slots=True)
class SessionAuthContext:
    """封装请求鉴权阶段需要的轻量用户上下文。"""

    user_id: int | None
    status: str | None
    worker_id: str | None


def normalize_login_email(email: str | None) -> str | None:
    """统一邮箱标准化逻辑。"""
    return Normalizer.email(email)


def login_with_email(session: Session, *, email: str, password: str) -> LoginResult:
    """按邮箱登录，未命中用户时自动注册并创建会话。"""
    normalized_email = normalize_login_email(email)
    if not normalized_email:
        raise ValueError("invalid_credentials")

    user = session.execute(select(User).where(User.email == normalized_email)).scalars().first()
    created = False
    if user is None:
        user = _create_user_for_login(session, normalized_email)
        created = True

    if user.status != ACTIVE_USER_STATUS:
        raise ValueError("unauthorized")

    if not user.password_hash:
        user.password_hash = hash_password(DEFAULT_PASSWORD)
        user.must_change_password = True

    if not verify_password(password, user.password_hash):
        raise ValueError("invalid_credentials")

    user.last_login_at = datetime.utcnow()
    session_token = create_session(session, user)
    session.flush()
    return LoginResult(user=user, session_token=session_token, created=created)


def create_session(session: Session, user: User) -> str:
    """创建新的服务端会话并返回原始 token。"""
    raw_token = generate_session_token()
    now = datetime.utcnow()
    auth_session = AuthSession(
        user_id=user.id,
        session_token_hash=hash_session_token(raw_token),
        expires_at=now + timedelta(days=SESSION_TTL_DAYS),
        created_at=now,
        last_accessed_at=now,
    )
    session.add(auth_session)
    return raw_token


def get_session_user(session: Session, raw_token: str | None) -> SessionUserResult:
    """根据 cookie 中的 token 查找当前会话用户。"""
    if not raw_token:
        return SessionUserResult(user=None, auth_session=None)

    now = datetime.utcnow()
    auth_session = session.execute(
        select(AuthSession)
        .where(AuthSession.session_token_hash == hash_session_token(raw_token))
        .where(AuthSession.expires_at > now)
    ).scalars().first()
    if auth_session is None:
        return SessionUserResult(user=None, auth_session=None)

    user = session.get(User, auth_session.user_id)
    if user is None:
        return SessionUserResult(user=None, auth_session=None)

    auth_session.last_accessed_at = now
    session.flush()
    return SessionUserResult(user=user, auth_session=auth_session)


def get_session_auth_context(session: Session, raw_token: str | None) -> SessionAuthContext:
    """获取请求鉴权阶段需要的轻量用户上下文。"""
    session_result = get_session_user(session, raw_token)
    user = session_result.user
    if user is None:
        return SessionAuthContext(user_id=None, status=None, worker_id=None)
    return SessionAuthContext(
        user_id=int(user.id),
        status=user.status,
        worker_id=user.worker_id,
    )


def invalidate_session(session: Session, raw_token: str | None) -> None:
    """让当前会话失效。"""
    if not raw_token:
        return
    session.execute(delete(AuthSession).where(AuthSession.session_token_hash == hash_session_token(raw_token)))
    session.flush()


def invalidate_user_sessions(session: Session, user_id: int) -> None:
    """在改密后清理该用户所有历史会话。"""
    session.execute(delete(AuthSession).where(AuthSession.user_id == user_id))
    session.flush()


def change_password(session: Session, *, user: User, old_password: str, new_password: str) -> User:
    """校验旧密码后修改用户密码，并使历史会话失效。"""
    if not verify_password(old_password, user.password_hash):
        raise ValueError("invalid_credentials")
    if old_password == new_password:
        raise ValueError("password_not_changed")

    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    invalidate_user_sessions(session, user.id)
    session.flush()
    return user


def bind_current_user_worker_profile(session: Session, *, user: User, worker_id: str) -> User:
    """为当前登录用户绑定工号。"""
    return bind_user_worker_profile(session, user=user, worker_id=worker_id)


def _create_user_for_login(session: Session, email: str) -> User:
    """首次登录自动创建用户，并尽量按邮箱补齐工号与组织信息。"""
    user = User(
        email=email,
        password_hash=hash_password(DEFAULT_PASSWORD),
        must_change_password=True,
        status=ACTIVE_USER_STATUS,
    )
    session.add(user)
    session.flush()

    profile = get_worker_directory().get_by_email(email)
    if profile is not None:
        user.git_name = user.git_name or email.split("@", 1)[0]
        bind_user_worker_profile(session, user=user, worker_id=profile.worker_id)
        update_user_from_worker_profile(session, user, profile.worker_id)
    return user
