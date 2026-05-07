from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_current_active_user,
    get_current_session_token,
    get_current_user,
    get_db_session,
)
from app.api.errors import raise_api_error, success_response
from app.api.validators import validate_real_date_range
from app.core.models import User
from app.domain.auth import service as auth_service
from app.domain.auth.schemas import (
    LoginRequest,
    LoginResolveRequest,
    PasswordChangeRequest,
    WorkerProfileBindRequest,
)
from app.domain.users.profile_service import get_user_profile_payload

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login")
def login(
    payload: LoginRequest,
    response: Response,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """使用工号和密码登录，未绑定工号时返回分流结果。"""
    try:
        result = auth_service.login_with_worker_id(
            session,
            worker_id=payload.worker_id,
            password=payload.password,
        )
    except ValueError as exc:
        if str(exc) == "invalid_worker_id":
            raise_api_error(status_code=400, code="INVALID_WORKER_ID", message="工号格式不正确。")
        if str(exc) == "invalid_credentials":
            raise_api_error(status_code=401, code="INVALID_CREDENTIALS", message="工号或密码错误。")
        raise_api_error(status_code=401, code="UNAUTHORIZED", message="当前用户不可登录。")

    if isinstance(result, auth_service.LoginResolution):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LOGIN_RESOLUTION_REQUIRED",
                "message": "该工号尚未绑定登录账号，请先认领历史账号或新建账号。",
                "data": {"worker_id": result.worker_id},
            },
        )

    session.commit()
    response.set_cookie(
        key=auth_service.SESSION_COOKIE_NAME,
        value=result.session_token,
        httponly=True,
        samesite="none",
        secure=True,
        max_age=auth_service.SESSION_TTL_DAYS * 24 * 60 * 60,
        path="/",
    )
    return success_response(message="登录成功。", data=_serialize_me(result.user, created=result.created))


@router.get("/login/candidates")
def search_login_candidates(
    query: str | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """搜索未绑定工号的历史账号候选列表。"""
    items = auth_service.search_login_candidates(session, query=query, limit=limit)
    return success_response(data={"items": items})


@router.post("/login/resolve")
def resolve_login(
    payload: LoginResolveRequest,
    response: Response,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """处理工号登录的认领或新建分流。"""
    try:
        result = auth_service.resolve_login(
            session,
            worker_id=payload.worker_id,
            password=payload.password,
            action=payload.action,
            candidate_user_id=payload.candidate_user_id,
        )
    except ValueError as exc:
        message = str(exc)
        if message == "invalid_worker_id":
            raise_api_error(status_code=400, code="INVALID_WORKER_ID", message="工号格式不正确。")
        if message == "worker_id_already_bound":
            raise_api_error(status_code=400, code="WORKER_ID_ALREADY_BOUND", message="该工号已被其他账号绑定。")
        if message == "candidate_not_found":
            raise_api_error(status_code=404, code="CANDIDATE_NOT_FOUND", message="待认领账号不存在。")
        if message == "invalid_action":
            raise_api_error(status_code=400, code="INVALID_ACTION", message="不支持的分流动作。")
        raise_api_error(status_code=401, code="UNAUTHORIZED", message="当前用户不可登录。")

    session.commit()
    response.set_cookie(
        key=auth_service.SESSION_COOKIE_NAME,
        value=result.session_token,
        httponly=True,
        samesite="none",
        secure=True,
        max_age=auth_service.SESSION_TTL_DAYS * 24 * 60 * 60,
        path="/",
    )
    return success_response(message="登录成功。", data=_serialize_me(result.user, created=result.created))


@router.post("/logout")
def logout(
    response: Response,
    session: Session = Depends(get_db_session),
    raw_token: str | None = Depends(get_current_session_token),
) -> dict[str, Any]:
    """退出当前登录会话。"""
    auth_service.invalidate_session(session, raw_token)
    session.commit()
    response.delete_cookie(key=auth_service.SESSION_COOKIE_NAME, path="/")
    return success_response(message="已退出登录。")


@router.get("/me")
def get_me(current_user: User = Depends(get_current_active_user)) -> dict[str, Any]:
    """获取当前登录用户的基础信息。"""
    return success_response(data=_serialize_me(current_user, created=False))


@router.patch("/me/worker-profile")
def bind_worker_profile(
    payload: WorkerProfileBindRequest,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_active_user),
) -> dict[str, Any]:
    """为当前登录用户绑定工号。"""
    try:
        user = auth_service.bind_current_user_worker_profile(session, user=current_user, worker_id=payload.worker_id)
    except ValueError as exc:
        message = str(exc)
        if message == "invalid_worker_id":
            raise_api_error(status_code=400, code="INVALID_WORKER_ID", message="工号格式不正确。")
        if message == "worker_id_not_found":
            raise_api_error(status_code=404, code="WORKER_ID_NOT_FOUND", message="未找到对应工号。")
        if message == "worker_id_already_exists":
            raise_api_error(status_code=400, code="WORKER_ID_ALREADY_BOUND", message="该工号已被其他用户绑定。")
        raise

    session.commit()
    return success_response(message="绑定工号成功。", data=_serialize_me(user, created=False))


@router.patch("/me/password")
def change_password(
    payload: PasswordChangeRequest,
    response: Response,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_active_user),
    raw_token: str | None = Depends(get_current_session_token),
) -> dict[str, Any]:
    """修改当前用户密码，并清理旧会话。"""
    try:
        auth_service.change_password(
            session,
            user=current_user,
            old_password=payload.old_password,
            new_password=payload.new_password,
        )
    except ValueError as exc:
        if str(exc) == "invalid_credentials":
            raise_api_error(status_code=401, code="INVALID_CREDENTIALS", message="旧密码错误。")
        raise_api_error(status_code=400, code="INVALID_CREDENTIALS", message="新旧密码不能相同。")

    auth_service.invalidate_session(session, raw_token)
    new_token = auth_service.create_session(session, current_user)
    session.commit()
    response.set_cookie(
        key=auth_service.SESSION_COOKIE_NAME,
        value=new_token,
        httponly=True,
        samesite="lax",
        max_age=auth_service.SESSION_TTL_DAYS * 24 * 60 * 60,
        path="/",
    )
    return success_response(message="密码修改成功。", data=_serialize_me(current_user, created=False))


@router.get("/me/profile")
def get_my_profile(
    start_date: date = Query(...),
    end_date: date = Query(...),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """获取当前用户的个人主页信息。"""
    validate_real_date_range(start_date, end_date)
    profile_payload = get_user_profile_payload(
        session,
        user_id=current_user.id,
        repo_id=-1,
        start_date=start_date,
        end_date=end_date,
        commit_page=page,
        commit_page_size=page_size,
        ai_page=page,
        ai_page_size=page_size,
    )
    profile_payload.update(
        {
            "email": current_user.email,
            "worker_id": current_user.worker_id,
            "git_name": current_user.git_name,
            "department": profile_payload["user"]["department"]["name"],
        }
    )
    return success_response(data=profile_payload)


def _serialize_me(user: User, *, created: bool) -> dict[str, Any]:
    """序列化当前用户信息，供登录与 me 接口复用。"""
    return {
        "id": int(user.id),
        "email": user.email,
        "git_name": user.git_name,
        "name": user.name,
        "worker_id": user.worker_id,
        "status": user.status,
        "is_admin": bool(user.is_admin),
        "department_id": user.department_id,
        "department": user.department.name if user.department is not None else None,
        "must_change_password": bool(user.must_change_password),
        "has_bound_worker_profile": bool(user.worker_id),
        "created": created,
    }
