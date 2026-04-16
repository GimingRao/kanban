from __future__ import annotations

from fastapi import FastAPI

from git_webhook_gateway.app.core.config import GatewaySettings, RepoSettings
from git_webhook_gateway.app.utils import Normalizer


def build_repo_index(repos: list[RepoSettings]) -> dict[str, RepoSettings]:
    """根据仓库配置构建精确匹配索引。"""
    return {(Normalizer.repo_url(item.web_url) or ""): item for item in repos}


def replace_runtime_settings(app: FastAPI, settings: GatewaySettings) -> None:
    """原子替换网关运行时配置与索引。"""
    app.state.gateway_settings = settings
    app.state.repo_by_url = build_repo_index(settings.repos)
