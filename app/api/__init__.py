from fastapi import FastAPI

from .ai_code_events import router as ai_code_events_router
from .commits import router as commits_router
from .department_metrics import router as department_metrics_router
from .leaderboards import router as leaderboards_router
from .mcp import router as mcp_router
from .mcpcatalog import router as mcpcatalog_router
from .metrics import router as metrics_router
from .routes import router as main_router
from .skills import router as skills_router


def create_app() -> FastAPI:
    """创建并配置 FastAPI 应用，合并所有路由。"""
    app = FastAPI(title="Kanban Code Metrics API")
    app.include_router(main_router)
    app.include_router(ai_code_events_router)
    app.include_router(department_metrics_router)
    app.include_router(leaderboards_router)
    app.include_router(metrics_router)
    app.include_router(commits_router)
    app.include_router(skills_router, prefix="/api/v1")
    app.include_router(mcpcatalog_router)
    app.include_router(mcp_router, prefix="/api/v1")
    return app


# 向后兼容：直接导出主路由
__all__ = ["router", "create_app"]
from .routes import router
