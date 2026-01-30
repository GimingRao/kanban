from fastapi import FastAPI

from .routes import router as main_router
from .department_metrics import router as department_metrics_router


def create_app() -> FastAPI:
    """创建并配置 FastAPI 应用，合并所有路由。"""
    app = FastAPI(title="Kanban Code Metrics API")
    app.include_router(main_router)
    app.include_router(department_metrics_router)
    return app


# 向后兼容：直接导出主路由
__all__ = ['router', 'create_app']
from .routes import router
