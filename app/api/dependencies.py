from __future__ import annotations

from collections.abc import Generator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_session
from app.core.models import User
from app.domain.auth import service as auth_service
from app.api.errors import raise_api_error
from app.domain.skills.storage import MinioSkillPackageStorage, SkillPackageStorage


def get_db_session() -> Generator[Session, None, None]:
    """提供数据库会话依赖。"""
    yield from get_session()


def get_current_user(
    request: Request,
    session: Session = Depends(get_db_session),
) -> User:
    """根据请求上下文中的用户标识加载当前登录用户。"""
    current_user = get_optional_current_user(request=request, session=session)
    if current_user is None:
        raise_api_error(status_code=401, code="UNAUTHORIZED", message="请先登录。")
    return current_user


def get_optional_current_user(
    request: Request,
    session: Session = Depends(get_db_session),
) -> User | None:
    """在存在登录态时返回当前用户，否则返回 None。"""
    user_id = getattr(request.state, "current_user_id", None)
    user_status = getattr(request.state, "current_user_status", None)

    if user_id is not None:
        user = session.get(User, user_id)
        if user is None:
            return None
        if user_status is not None and user.status != user_status:
            return None
        return user

    raw_token = get_current_session_token(request)
    auth_context = auth_service.get_session_auth_context(session, raw_token)
    if auth_context.user_id is None:
        return None

    user = session.get(User, auth_context.user_id)
    if user is None:
        return None
    if user.status != auth_context.status:
        return None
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


def require_admin_user(current_user: User = Depends(get_current_active_user)) -> User:
    """要求当前用户具备管理员权限。"""
    if not bool(getattr(current_user, "is_admin", False)):
        from app.api.errors import raise_api_error

        raise_api_error(status_code=403, code="FORBIDDEN", message="当前用户没有权限执行该操作。")
    return current_user


def get_skill_package_storage() -> SkillPackageStorage:
    """提供 Skill 压缩包存储依赖。"""
    settings = get_settings()
    if settings.minio is None:
        from app.api.errors import raise_api_error

        raise_api_error(status_code=500, code="MINIO_SETTINGS_MISSING", message="MinIO 配置缺失。")
    return MinioSkillPackageStorage(settings.minio)
