from __future__ import annotations

import logging
from typing import Any
from urllib.parse import quote_plus

import gitlab
from gitlab.exceptions import GitlabGetError

HOOK_FIELD_NAMES = (
    "id",
    "url",
    "push_events",
    "tag_push_events",
    "merge_requests_events",
    "repository_update_events",
    "enable_ssl_verification",
    "created_at",
)

logger = logging.getLogger(__name__)


class GitLabService:
    """基于 python-gitlab 的轻量封装。"""

    def __init__(self, repo_web_url: str, token: str) -> None:
        """初始化 GitLab 客户端，并记录当前命中的仓库配置。"""
        self._repo_web_url = repo_web_url.rstrip("/")
        base_url = self._build_base_url(repo_web_url)
        project_path = self._build_project_path(repo_web_url)
        logger.info(
            "initialize gitlab client repo_web_url=%s base_url=%s project_path=%s token=%s",
            self._repo_web_url,
            base_url,
            project_path,
            self._mask_token(token),
        )
        self._client = gitlab.Gitlab(base_url, private_token=token)
        self._project = self._client.projects.get(project_path, lazy=False)

    @staticmethod
    def _build_base_url(repo_web_url: str) -> str:
        """从仓库地址提取 GitLab 站点地址。"""
        marker = "/-/"
        cleaned = repo_web_url.rstrip("/")
        if marker in cleaned:
            cleaned = cleaned.split(marker, 1)[0]
        parts = cleaned.split("/")
        return "/".join(parts[:3])

    @staticmethod
    def _build_project_path(repo_web_url: str) -> str:
        """从仓库 URL 提取项目路径。"""
        cleaned = repo_web_url.rstrip("/")
        if cleaned.endswith(".git"):
            cleaned = cleaned[:-4]
        path = "/".join(cleaned.split("/")[3:])
        return path

    @staticmethod
    def _mask_token(token: str) -> str:
        """对 token 做脱敏，便于排查同时避免完整泄露。"""
        if len(token) <= 8:
            return "*" * len(token)
        return f"{token[:4]}...{token[-4:]}"

    def list_compare_commit_shas(self, before: str, after: str) -> list[str]:
        """使用 compare API 补全被截断的提交列表。"""
        try:
            compare = self._project.repository_compare(before, after)
        except GitlabGetError as exc:
            # 新分支等边界场景会出现 404 Ref Not Found，降级为空列表避免网关 500。
            if getattr(exc, "response_code", None) == 404:
                logger.warning("compare API returned 404, before=%s after=%s", before, after)
                return []
            raise

        commits = compare.get("commits") or []
        return [item.get("id") for item in commits if item.get("id")]

    def get_commit(self, commit_sha: str) -> Any:
        """获取单个提交详情。"""
        return self._project.commits.get(commit_sha)

    def get_commit_diff(self, commit_sha: str) -> list[dict[str, Any]]:
        """获取提交的 diff 明细。"""
        commit = self._project.commits.get(commit_sha)
        return commit.diff(get_all=True)

    def list_project_hooks(self) -> list[dict[str, Any]]:
        """列出当前仓库的 project hooks，并整理为稳定字段集合。"""
        hooks = self._project.hooks.list(get_all=True)
        return [self._normalize_hook(item) for item in hooks]

    def find_project_hooks_by_url(self, url: str) -> list[dict[str, Any]]:
        """按 URL 查找当前仓库中的 project hooks。"""
        return [item for item in self.list_project_hooks() if item.get("url") == url]

    def update_project_hook(
        self,
        hook_id: int,
        *,
        url: str,
        push_events: bool = True,
        tag_push_events: bool = False,
        merge_requests_events: bool = False,
        enable_ssl_verification: bool = False,
        token: str = "",
    ) -> dict[str, Any]:
        """更新指定 project hook 的地址和关键事件配置。"""
        hook = self._project.hooks.get(hook_id)
        hook.url = url
        hook.push_events = push_events
        hook.tag_push_events = tag_push_events
        hook.merge_requests_events = merge_requests_events
        hook.enable_ssl_verification = enable_ssl_verification
        if token:
            hook.token = token
        hook.save()
        refreshed_hook = self._project.hooks.get(hook_id)
        return self._normalize_hook(refreshed_hook)

    def create_project_hook(
        self,
        *,
        url: str,
        push_events: bool = True,
        tag_push_events: bool = False,
        merge_requests_events: bool = False,
        enable_ssl_verification: bool = False,
        token: str = "",
    ) -> dict[str, Any]:
        """创建新的 project hook，并写入关键事件配置。"""
        payload = {
            "url": url,
            "push_events": push_events,
            "tag_push_events": tag_push_events,
            "merge_requests_events": merge_requests_events,
            "enable_ssl_verification": enable_ssl_verification,
        }
        if token:
            payload["token"] = token
        hook = self._project.hooks.create(payload)
        return self._normalize_hook(hook)

    def resolve_project_name(self) -> str | None:
        """解析当前仓库所属项目名，Fork 仓库优先返回上游主仓库路径。"""
        forked_from_project = getattr(self._project, "forked_from_project", None) or {}
        if isinstance(forked_from_project, dict):
            upstream_project_name = self._pick_project_name(forked_from_project)
            if upstream_project_name:
                return upstream_project_name

        current_project_name = self._pick_project_name(self._project)
        if current_project_name:
            return current_project_name
        fallback_project_name = self._build_project_path(self._repo_web_url)
        return fallback_project_name or None

    def _normalize_hook(self, hook: Any) -> dict[str, Any]:
        """提取脚本需要的稳定 hook 字段。"""
        return {field_name: self._get_project_field(hook, field_name) for field_name in HOOK_FIELD_NAMES}

    def _pick_project_name(self, project: Any) -> str | None:
        """从 GitLab 项目对象或字典中提取稳定的项目标识。"""
        for field_name in ("path_with_namespace", "path", "name"):
            field_value = self._get_project_field(project, field_name)
            if isinstance(field_value, str) and field_value.strip():
                return field_value.strip()
        return None

    @staticmethod
    def _get_project_field(project: Any, field_name: str) -> Any:
        """兼容对象与字典两种项目结构的字段读取。"""
        if isinstance(project, dict):
            return project.get(field_name)
        return getattr(project, field_name, None)
