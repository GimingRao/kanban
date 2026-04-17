from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from git_webhook_gateway.app.api.repo_registration import build_router as build_repo_registration_router
from git_webhook_gateway.app.api.webhooks import build_router as build_webhook_router
from git_webhook_gateway.app.core.config import GatewaySettings, load_settings
from git_webhook_gateway.app.runtime import replace_runtime_settings


def create_app(settings: GatewaySettings | None = None) -> FastAPI:
    """创建轻量 Git Webhook 网关应用。"""
    resolved_settings = settings or load_settings()
    _configure_logging(resolved_settings)
    app = FastAPI(title="Git Webhook Gateway")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://192.168.2.121:3000",
            "http://192.168.2.121:13136",
            "https://aihub.ronds.com",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    replace_runtime_settings(app, resolved_settings)
    app.include_router(build_webhook_router())
    app.include_router(build_repo_registration_router())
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
