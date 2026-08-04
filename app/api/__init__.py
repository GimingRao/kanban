from __future__ import annotations

from typing import Any

from fastapi import FastAPI

from .ai_code_events import router as ai_code_events_router
from .ai_usage import router as ai_usage_router
from .bi import router as bi_router
from .auth import router as auth_router
from .auth_runtime import install_auth_middleware, install_exception_handlers
from .commit_ingest import router as commit_ingest_router
from .commits import router as commits_router
from .department_metrics import router as department_metrics_router
from .leaderboards import router as leaderboards_router
from .labels import router as labels_router
from .metrics import router as metrics_router
from .reports import router as reports_router
from .routes import router
from .routes import router as main_router
from .skills import router as skills_router


def create_app(*, require_auth: bool = False, app_kwargs: dict[str, Any] | None = None) -> FastAPI:
    """创建应用，并按需启用正式登录态校验。"""
    fastapi_kwargs = {"title": "Kanban Code Metrics API"}
    if app_kwargs:
        fastapi_kwargs.update(app_kwargs)
    app = FastAPI(**fastapi_kwargs)
    install_exception_handlers(app)
    if require_auth:
        install_auth_middleware(app)

    app.include_router(auth_router)
    app.include_router(main_router)
    app.include_router(ai_code_events_router)
    app.include_router(ai_usage_router)
    app.include_router(bi_router)
    app.include_router(commit_ingest_router)
    app.include_router(department_metrics_router)
    app.include_router(leaderboards_router)
    app.include_router(labels_router)
    app.include_router(reports_router)
    app.include_router(metrics_router)
    app.include_router(commits_router)
    app.include_router(skills_router)
    return app


__all__ = ["router", "create_app"]
