from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from git_webhook_gateway.app.core.config import _resolve_config_path, load_settings, upsert_repo_settings
from git_webhook_gateway.app.runtime import replace_runtime_settings
from git_webhook_gateway.app.services.gitlab_client import GitLabService
from git_webhook_gateway.app.services.hook_registration import ensure_target_hook
from git_webhook_gateway.app.utils import Normalizer


class RegisterRepoRequest(BaseModel):
    """注册 GitLab 仓库请求。"""

    repo_url: str = Field(..., description="GitLab 仓库 URL")
    token: str = Field(..., description="GitLab 访问 Token")


class RegisterRepoResponse(BaseModel):
    """注册 GitLab 仓库响应。"""

    repo_key: str
    repo_url: str
    config_action: str
    config_path: str
    hook_status: str
    hook_action: str
    changed: bool
    message: str
    old_hooks: list[dict[str, object]]
    new_hooks: list[dict[str, object]]
    hook_count: int


class ReloadReposResponse(BaseModel):
    """手动重载网关仓库配置响应。"""

    status: str
    config_path: str
    repo_count: int


def build_router() -> APIRouter:
    """构建仓库注册路由。"""
    router = APIRouter(prefix="/api/repos", tags=["gitlab-webhook-gateway-admin"])

    @router.post("/register", response_model=RegisterRepoResponse, status_code=status.HTTP_200_OK)
    async def register_repo(request: Request, payload: RegisterRepoRequest) -> RegisterRepoResponse:
        normalized_repo_url = Normalizer.repo_url(payload.repo_url)
        normalized_token = Normalizer.optional_string(payload.token)
        if not normalized_repo_url:
            raise HTTPException(status_code=400, detail="Invalid repo_url")
        if not normalized_token:
            raise HTTPException(status_code=400, detail="Invalid token")

        try:
            upsert_result = upsert_repo_settings(repo_url=normalized_repo_url, token=normalized_token)
            gitlab_service = GitLabService(repo_web_url=upsert_result.repo.web_url, token=upsert_result.repo.token)
            hook_result = ensure_target_hook(service=gitlab_service, webhook_token=upsert_result.settings.gitlab.webhook_token)
            replace_runtime_settings(request.app, upsert_result.settings)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to register repo: {exc}") from exc

        return RegisterRepoResponse(
            repo_key=upsert_result.repo.key,
            repo_url=upsert_result.repo.web_url,
            config_action=upsert_result.action,
            config_path=str(upsert_result.path),
            hook_status=hook_result.status,
            hook_action=hook_result.action,
            changed=hook_result.changed,
            message=hook_result.message,
            old_hooks=hook_result.old_hooks,
            new_hooks=hook_result.new_hooks,
            hook_count=len(hook_result.hooks),
        )

    @router.post("/reload", response_model=ReloadReposResponse, status_code=status.HTTP_200_OK)
    async def reload_repos(request: Request) -> ReloadReposResponse:
        try:
            settings = load_settings()
            replace_runtime_settings(request.app, settings)
            config_path = _resolve_config_path(None)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to reload repo config: {exc}") from exc

        return ReloadReposResponse(
            status="reloaded",
            config_path=str(config_path),
            repo_count=len(settings.repos),
        )

    return router
