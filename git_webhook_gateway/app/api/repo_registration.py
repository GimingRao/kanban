from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field

from git_webhook_gateway.app.core.config import (
    _resolve_config_path,
    get_repo_ignore as get_repo_ignore_config,
    load_settings,
    update_repo_ignore_settings,
    upsert_repo_settings,
)
from git_webhook_gateway.app.core.repo_matcher import match_repo_context
from git_webhook_gateway.app.runtime import replace_runtime_settings
from git_webhook_gateway.app.services.gitlab_client import GitLabService
from git_webhook_gateway.app.services.hook_registration import ensure_target_hook
from git_webhook_gateway.app.utils import Normalizer


class RegisterRepoRequest(BaseModel):
    """注册 GitLab 仓库请求。"""

    repo_url: str = Field(..., description="GitLab 仓库 URL")
    token: str = Field(..., description="GitLab 访问 Token")


class RegisterRepoStepResult(BaseModel):
    """注册流程单步执行结果。"""

    status: str
    action: str = ""
    message: str = ""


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
    steps: dict[str, RegisterRepoStepResult]


class ReloadReposResponse(BaseModel):
    """手动重载网关仓库配置响应。"""

    status: str
    config_path: str
    repo_count: int


class RepoIgnoreResponse(BaseModel):
    """仓库级 Ignore 查询/更新响应。"""

    repo_key: str
    repo_url: str
    ignore: list[str]


class UpdateRepoIgnoreRequest(BaseModel):
    """更新仓库 Ignore 请求。"""

    repo_url: str = Field(..., description="GitLab 仓库 URL")
    ignore: list[str] = Field(default_factory=list, description="仓库级 Ignore 规则")


def _normalize_repo_url_or_raise(repo_url: str) -> str:
    normalized_repo_url = Normalizer.repo_url(repo_url)
    if not normalized_repo_url:
        raise HTTPException(status_code=400, detail="Invalid repo_url")
    return normalized_repo_url


def _normalize_ignore(ignore: list[str]) -> list[str]:
    normalized_ignore: list[str] = []
    for raw_item in ignore:
        normalized_item = Normalizer.optional_string(raw_item)
        if not normalized_item:
            continue
        normalized_ignore.append(normalized_item)
    return normalized_ignore


def _resolve_matched_repo(request: Request, repo_url: str):
    settings = request.app.state.gateway_settings
    repo_by_url = request.app.state.repo_by_url
    matched_repo = match_repo_context(repo_url, repo_by_url, settings.repos)
    if matched_repo is None:
        raise HTTPException(status_code=404, detail="Repo not configured")
    return matched_repo


def _copy_repo_ignore(repo) -> list[str]:
    return get_repo_ignore_config(repo)


def build_router() -> APIRouter:
    """构建仓库注册与 Ignore 管理路由。"""
    router = APIRouter(prefix="/api/repos", tags=["gitlab-webhook-gateway-admin"])

    @router.post("/register", response_model=RegisterRepoResponse, status_code=status.HTTP_200_OK)
    async def register_repo(request: Request, payload: RegisterRepoRequest, response: Response) -> RegisterRepoResponse:
        normalized_repo_url = _normalize_repo_url_or_raise(payload.repo_url)
        normalized_token = Normalizer.optional_string(payload.token)
        if not normalized_token:
            raise HTTPException(status_code=400, detail="Invalid token")

        # 先验证 web_url 和 token 的连通性，通过后再写入配置
        try:
            gitlab_service = GitLabService(repo_web_url=normalized_repo_url, token=normalized_token)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"无法访问仓库，请检查 web_url 和 token：{exc}") from exc

        steps: dict[str, RegisterRepoStepResult] = {
            "config": RegisterRepoStepResult(status="skipped"),
            "webhook": RegisterRepoStepResult(status="skipped"),
            "runtime_reload": RegisterRepoStepResult(status="skipped"),
        }
        repo_key = ""
        config_action = ""
        config_path = ""
        hook_status = ""
        hook_action = ""
        changed = False
        message = "仓库注册失败"
        old_hooks: list[dict[str, object]] = []
        new_hooks: list[dict[str, object]] = []
        hook_count = 0

        try:
            upsert_result = upsert_repo_settings(repo_url=normalized_repo_url, token=normalized_token)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except HTTPException:
            raise
        except Exception as exc:
            response.status_code = status.HTTP_207_MULTI_STATUS
            steps["config"] = RegisterRepoStepResult(status="failed", message=f"配置写入失败：{exc}")
            message = "仓库注册失败，配置未写入"
            return RegisterRepoResponse(
                repo_key=repo_key,
                repo_url=normalized_repo_url,
                config_action=config_action,
                config_path=config_path,
                hook_status=hook_status,
                hook_action=hook_action,
                changed=changed,
                message=message,
                old_hooks=old_hooks,
                new_hooks=new_hooks,
                hook_count=hook_count,
                steps=steps,
            )

        repo_key = upsert_result.repo.key
        config_action = upsert_result.action
        config_path = str(upsert_result.path)
        steps["config"] = RegisterRepoStepResult(
            status="success",
            action=upsert_result.action,
            message="配置写入成功",
        )

        try:
            replace_runtime_settings(request.app, upsert_result.settings)
        except Exception as exc:
            response.status_code = status.HTTP_207_MULTI_STATUS
            steps["runtime_reload"] = RegisterRepoStepResult(status="failed", message=f"运行时刷新失败：{exc}")
            message = "仓库已写入配置，但运行时刷新失败"
            return RegisterRepoResponse(
                repo_key=repo_key,
                repo_url=upsert_result.repo.web_url,
                config_action=config_action,
                config_path=config_path,
                hook_status=hook_status,
                hook_action=hook_action,
                changed=changed,
                message=message,
                old_hooks=old_hooks,
                new_hooks=new_hooks,
                hook_count=hook_count,
                steps=steps,
            )

        steps["runtime_reload"] = RegisterRepoStepResult(
            status="success",
            message="运行时配置已刷新",
        )

        try:
            hook_result = ensure_target_hook(service=gitlab_service, webhook_token=upsert_result.settings.gitlab.webhook_token)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except HTTPException:
            raise
        except Exception as exc:
            response.status_code = status.HTTP_207_MULTI_STATUS
            steps["webhook"] = RegisterRepoStepResult(status="failed", message=f"WebHook 写入失败：{exc}")
            message = "仓库与运行时已处理，但 WebHook 创建失败"
            return RegisterRepoResponse(
                repo_key=repo_key,
                repo_url=upsert_result.repo.web_url,
                config_action=config_action,
                config_path=config_path,
                hook_status=hook_status,
                hook_action=hook_action,
                changed=changed,
                message=message,
                old_hooks=old_hooks,
                new_hooks=new_hooks,
                hook_count=hook_count,
                steps=steps,
            )

        hook_status = hook_result.status
        hook_action = hook_result.action
        changed = hook_result.changed
        old_hooks = hook_result.old_hooks
        new_hooks = hook_result.new_hooks
        hook_count = len(hook_result.hooks)
        steps["webhook"] = RegisterRepoStepResult(
            status="success",
            action=hook_result.action,
            message=hook_result.message,
        )
        message = "仓库注册成功"

        return RegisterRepoResponse(
            repo_key=repo_key,
            repo_url=upsert_result.repo.web_url,
            config_action=config_action,
            config_path=config_path,
            hook_status=hook_status,
            hook_action=hook_action,
            changed=changed,
            message=message,
            old_hooks=old_hooks,
            new_hooks=new_hooks,
            hook_count=hook_count,
            steps=steps,
        )

    @router.get("/ignore", response_model=RepoIgnoreResponse, status_code=status.HTTP_200_OK)
    async def read_repo_ignore(request: Request, repo_url: str = Query(..., description="GitLab 仓库 URL")) -> RepoIgnoreResponse:
        normalized_repo_url = _normalize_repo_url_or_raise(repo_url)
        matched_repo = _resolve_matched_repo(request, normalized_repo_url)
        return RepoIgnoreResponse(
            repo_key=matched_repo.repo_key,
            repo_url=matched_repo.repo_url,
            ignore=_copy_repo_ignore(matched_repo.settings),
        )

    @router.put("/ignore", response_model=RepoIgnoreResponse, status_code=status.HTTP_200_OK)
    async def update_repo_ignore(request: Request, payload: UpdateRepoIgnoreRequest) -> RepoIgnoreResponse:
        normalized_repo_url = _normalize_repo_url_or_raise(payload.repo_url)
        normalized_ignore = _normalize_ignore(payload.ignore)
        matched_repo = _resolve_matched_repo(request, normalized_repo_url)

        try:
            update_result = update_repo_ignore_settings(repo_url=normalized_repo_url, ignore=normalized_ignore)
        except ValueError as exc:
            if str(exc) == "repo 未配置":
                raise HTTPException(status_code=404, detail="Repo not configured") from exc
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        replace_runtime_settings(request.app, update_result.settings)
        return RepoIgnoreResponse(
            repo_key=matched_repo.repo_key,
            repo_url=matched_repo.repo_url,
            ignore=_copy_repo_ignore(update_result.repo),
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
