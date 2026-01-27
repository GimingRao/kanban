from __future__ import annotations

from typing import Any, Iterable
from urllib.parse import urlparse

import gitlab


class GitLabClient:
    def __init__(self, token: str, base_url: str) -> None:
        self._client = gitlab.Gitlab(url=base_url, private_token=token)

    def _get_project_path_from_url(self, web_url: str) -> str:
        """从 web_url 中提取项目路径"""
        parsed = urlparse(web_url)
        # 移除开头的 /，得到 "group/project"
        path = parsed.path.lstrip("/")
        # 移除 .git 后缀（如果有）
        if path.endswith(".git"):
            path = path[:-4]
        return path

    def get_project_id(self, web_url: str) -> int:
        """通过项目的 web_url 获取 project_id"""
        project_path = self._get_project_path_from_url(web_url)
        project = self._client.projects.get(project_path)
        return project.id

    def list_commits(
        self,
        project_id: int,
        since: str | None,
        ref_name: str | None = None,
    ) -> Iterable[dict[str, Any]]:
        project = self._client.projects.get(project_id)
        return project.commits.list(all=True, since=since, ref_name=ref_name)

    def get_commit_diff(self, project_id: int, commit_sha: str) -> list[dict[str, Any]]:
        project = self._client.projects.get(project_id)
        commit = project.commits.get(commit_sha)
        return commit.diff(all=True)
