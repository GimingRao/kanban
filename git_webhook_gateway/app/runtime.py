from __future__ import annotations

from fastapi import FastAPI

from git_webhook_gateway.app.core.config import GatewaySettings
from git_webhook_gateway.app.core.repo_matcher import build_repo_index


def replace_runtime_settings(app: FastAPI, settings: GatewaySettings) -> None:
    """原子替换网关运行时配置与索引。"""
    app.state.gateway_settings = settings
    app.state.repo_by_url = build_repo_index(settings.repos)
