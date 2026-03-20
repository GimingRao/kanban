from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_current_session_token
from app.core.db import get_session_factory
from app.domain.auth import service as auth_service


PUBLIC_PATHS = {
    "/api/v1/auth/login",
    "/api/v1/ai-code-events",
    "/api/v1/commits/exists",
    "/api/v1/commits/ingest",
    "/docs",
    "/openapi.json",
    "/redoc",
}
UNBOUND_ALLOWED_PREFIXES = (
    "/api/v1/auth/",
    "/worker-profiles",
    "/users/",
)


def install_auth_middleware(app: FastAPI) -> None:
    """为正式应用安装登录态与工号完整性校验。"""

    @app.middleware("http")
    async def auth_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        path = request.url.path
        if _is_public_path(path):
            return await call_next(request)

        raw_token = get_current_session_token(request)
        auth_context = await run_in_threadpool(_load_auth_context, raw_token)
        request.state.current_user_id = auth_context.user_id
        request.state.current_user_status = auth_context.status
        request.state.current_worker_id = auth_context.worker_id

        if auth_context.user_id is None or auth_context.status != auth_service.ACTIVE_USER_STATUS:
            return _error_response(401, "UNAUTHORIZED", "请先登录。")

        if not auth_context.worker_id and not _is_unbound_allowed_path(path):
            return _error_response(403, "PROFILE_INCOMPLETE", "请先绑定工号后再访问该功能。")

        return await call_next(request)


def install_exception_handlers(app: FastAPI) -> None:
    """安装统一错误响应处理器。"""
    from fastapi import HTTPException
    from fastapi.exceptions import RequestValidationError

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_: Any, exc: HTTPException) -> JSONResponse:
        detail = exc.detail
        if isinstance(detail, dict) and "code" in detail and "message" in detail:
            return JSONResponse(status_code=exc.status_code, content=detail)
        message = detail if isinstance(detail, str) else "请求失败。"
        return JSONResponse(status_code=exc.status_code, content={"code": "HTTP_ERROR", "message": message})

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_: Any, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"code": "VALIDATION_ERROR", "message": str(exc)})


def _is_public_path(path: str) -> bool:
    """判断路径是否允许匿名访问。"""
    return path in PUBLIC_PATHS


def _is_unbound_allowed_path(path: str) -> bool:
    """判断未绑定工号的用户是否仍可访问。"""
    if path == "/users/department":
        return False
    return any(path.startswith(prefix) for prefix in UNBOUND_ALLOWED_PREFIXES)


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    """输出统一结构的鉴权错误响应。"""
    return JSONResponse(status_code=status_code, content={"code": code, "message": message})


def _load_auth_context(raw_token: str | None) -> auth_service.SessionAuthContext:
    """在线程池中加载请求鉴权上下文，避免阻塞事件循环。"""
    session_factory = get_session_factory()
    session = session_factory()
    try:
        auth_context = auth_service.get_session_auth_context(session, raw_token)
        session.commit()
        return auth_context
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
