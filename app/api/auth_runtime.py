from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_current_session_token
from app.core.db import get_session_factory
from app.core.jsonl_archive import append_daily_jsonl_record
from app.domain.auth import service as auth_service


PUBLIC_PATHS = {
    "/api/v1/auth/login",
    "/api/v1/auth/login/candidates",
    "/api/v1/auth/login/resolve",
    "/api/v1/ai-code-events",
    "/api/v1/commits/exists",
    "/docs",
    "/openapi.json",
    "/redoc",
}
PUBLIC_PATH_PREFIXES = (
    "/api/v1/skills/download/",
)
UNBOUND_ALLOWED_PREFIXES = (
    "/api/v1/auth/",
    "/worker-profiles",
    "/users/",
)
FAILED_REQUESTS_DIR = Path("logs/ai_code_consumer/failed_request")


def install_auth_middleware(app: FastAPI) -> None:
    """为正式应用安装登录态与工号完整性校验。"""

    @app.middleware("http")
    async def auth_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """校验登录态，并阻止未登录或未绑定工号的访问。"""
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
    """安装统一异常处理，并归档所有 422 请求体。"""
    from fastapi import HTTPException
    from fastapi.exceptions import RequestValidationError

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        """处理 HTTPException，并在 422 时落盘请求体。"""
        if exc.status_code == 422:
            await _archive_failed_request(request, reason="http_exception_422", detail=exc.detail)

        detail = exc.detail
        if isinstance(detail, dict) and "code" in detail and "message" in detail:
            return JSONResponse(status_code=exc.status_code, content=detail)
        return JSONResponse(status_code=exc.status_code, content={"detail": detail})

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        """处理请求体验证失败，并归档原始请求体。"""
        await _archive_failed_request(
            request,
            reason="request_validation_error",
            detail={"errors": exc.errors()},
        )
        return JSONResponse(status_code=422, content={"code": "VALIDATION_ERROR", "message": str(exc)})


def _is_public_path(path: str) -> bool:
    """判断路径是否允许匿名访问。"""
    return path in PUBLIC_PATHS or any(path.startswith(prefix) for prefix in PUBLIC_PATH_PREFIXES)


def _is_unbound_allowed_path(path: str) -> bool:
    """判断未绑定工号的用户是否仍可访问当前路径。"""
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


async def _archive_failed_request(request: Request, *, reason: str, detail: Any) -> None:
    """将 422 请求的原始 body 与上下文按 UTF-8 落盘。"""
    archive_dir = _build_failed_request_dir()
    now = datetime.now()

    body_bytes = await request.body()
    body_text = body_bytes.decode("utf-8", errors="replace")
    parsed_body: Any = body_text
    if body_text:
        try:
            parsed_body = json.loads(body_text)
        except json.JSONDecodeError:
            parsed_body = body_text

    append_daily_jsonl_record(
        archive_dir,
        {
            "archived_at": now.isoformat(),
            "reason": reason,
            "method": request.method,
            "path": request.url.path,
            "query": request.url.query,
            "detail": _make_json_safe(detail),
            "body": _make_json_safe(parsed_body),
            "request_key": (
                f"{_sanitize_file_component(request.method)}"
                f"_{_sanitize_file_component(request.url.path.strip('/') or 'root')}"
            ),
        },
        now=now,
    )


def _build_failed_request_dir() -> Path:
    """解析 422 失败请求的落盘目录。"""
    if FAILED_REQUESTS_DIR.is_absolute():
        return FAILED_REQUESTS_DIR
    project_root = Path(__file__).resolve().parents[2]
    return project_root / FAILED_REQUESTS_DIR


def _sanitize_file_component(value: str) -> str:
    """清理文件名片段，避免路径字符影响落盘。"""
    sanitized = "".join(char if char.isalnum() or char in {"-", "_"} else "_" for char in value)
    return sanitized[:80] or "unknown"


def _make_json_safe(value: Any) -> Any:
    """将异常细节递归转换为可 JSON 序列化的结构。"""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): _make_json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_make_json_safe(item) for item in value]
    return str(value)
