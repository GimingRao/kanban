from fastapi import FastAPI

from .commits import router as commits_router
from .department_metrics import router as department_metrics_router
from .leaderboards import router as leaderboards_router
from .metrics import router as metrics_router
from .routes import router as main_router


def create_app() -> FastAPI:
    """创建并配置 FastAPI 应用，合并所有路由。"""
    app = FastAPI(title="Kanban Code Metrics API")
    app.include_router(main_router)
    app.include_router(department_metrics_router)
    app.include_router(leaderboards_router)
    app.include_router(metrics_router)
    app.include_router(commits_router)
    return app


# 向后兼容：直接导出主路由
__all__ = ['router', 'create_app']
from .routes import router
