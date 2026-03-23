from __future__ import annotations

import logging

from fastapi import FastAPI

from git_webhook_gateway.app.api.webhooks import build_router
from git_webhook_gateway.app.core.config import GatewaySettings, load_settings


def create_app() -> FastAPI:
    """创建轻量 Git Webhook 网关应用。"""
    settings = load_settings()
    _configure_logging(settings)
    app = FastAPI(title="Git Webhook Gateway")
    app.include_router(build_router(settings))
    return app


def _configure_logging(settings: GatewaySettings) -> None:
    """初始化网关日志，确保应用自身的 debug 日志可见。"""
    level_name = (settings.logging.level or "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format=settings.logging.format,
        force=True,
        handlers=[logging.StreamHandler()],
    )


app = create_app()
