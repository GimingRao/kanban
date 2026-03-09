from __future__ import annotations

from typing import Any, Iterable
from urllib.parse import urlparse

import gitlab


class GitLabClient:
    def __init__(self, token: str, repo_web_url: str) -> None:
        self._client = gitlab.Gitlab(
            url=self._get_base_url_from_web_url(repo_web_url),
            private_token=token,
        )

    def _get_base_url_from_web_url(self, web_url: str) -> str:
        parsed = urlparse(web_url)
        if not parsed.scheme or not parsed.netloc:
            raise ValueError(f"invalid GitLab web_url: {web_url}")
        return f"{parsed.scheme}://{parsed.netloc}"

    def _get_project_path_from_url(self, web_url: str) -> str:
        parsed = urlparse(web_url)
        if not parsed.scheme or not parsed.netloc:
            raise ValueError(f"invalid GitLab web_url: {web_url}")
        path = parsed.path.lstrip("/")
        if path.endswith(".git"):
            path = path[:-4]
        if not path:
            raise ValueError(f"invalid GitLab project path in web_url: {web_url}")
        return path

    def get_project_id(self, web_url: str) -> int:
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

    def get_commit(self, project_id: int, commit_sha: str) -> Any:
        project = self._client.projects.get(project_id)
        return project.commits.get(commit_sha)

    def list_compare_commit_shas(
        self,
        project_id: int,
        from_sha: str,
        to_sha: str,
    ) -> list[str]:
        if not from_sha or not to_sha:
            return []
        project = self._client.projects.get(project_id)
        result = project.repository_compare(from_=from_sha, to=to_sha)
        commits = result.get("commits") if isinstance(result, dict) else []
        shas: list[str] = []
        for commit in commits or []:
            sha = (commit.get("id") or "").strip()
            if sha:
                shas.append(sha)
        return shas
