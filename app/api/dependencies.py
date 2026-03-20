from __future__ import annotations

from collections.abc import Generator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.models import User


def get_db_session() -> Generator[Session, None, None]:
    """提供数据库会话依赖。"""
    yield from get_session()


def get_current_user(
    request: Request,
    session: Session = Depends(get_db_session),
) -> User:
    """根据请求上下文中的用户标识加载当前登录用户。"""
    user_id = getattr(request.state, "current_user_id", None)
    if user_id is None:
        from app.api.errors import raise_api_error

        raise_api_error(status_code=401, code="UNAUTHORIZED", message="请先登录。")

    user = session.get(User, user_id)
    if user is None:
        from app.api.errors import raise_api_error

        raise_api_error(status_code=401, code="UNAUTHORIZED", message="请先登录。")
    return user


def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    """确保当前用户处于可登录状态。"""
    if current_user.status != "active":
        from app.api.errors import raise_api_error

        raise_api_error(status_code=401, code="UNAUTHORIZED", message="当前用户状态不可用。")
    return current_user


def require_bound_worker_profile(current_user: User = Depends(get_current_active_user)) -> User:
    """要求当前用户已绑定工号。"""
    if not current_user.worker_id:
        from app.api.errors import raise_api_error

        raise_api_error(status_code=403, code="PROFILE_INCOMPLETE", message="请先绑定工号后再访问该功能。")
    return current_user


def get_current_session_token(request: Request) -> str | None:
    """读取当前请求携带的 session cookie。"""
    return request.cookies.get("kanban_session")
