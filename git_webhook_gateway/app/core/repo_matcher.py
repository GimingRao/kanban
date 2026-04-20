from __future__ import annotations

import re
from dataclasses import dataclass

from git_webhook_gateway.app.core.config import RepoSettings
from git_webhook_gateway.app.utils import Normalizer


@dataclass(frozen=True)
class MatchedRepoContext:
    """保存仓库匹配结果以及本次请求应使用的仓库标识。"""

    settings: RepoSettings
    repo_key: str
    repo_url: str


def build_repo_index(repos: list[RepoSettings]) -> dict[str, RepoSettings]:
    """根据仓库配置构建精确匹配索引。"""
    return {(Normalizer.repo_url(item.web_url) or ""): item for item in repos}


def match_repo_context(project_web_url: str, repo_by_url: dict[str, RepoSettings], repos: list[RepoSettings]) -> MatchedRepoContext | None:
    """先按精确 URL 匹配仓库，未命中时再使用正则规则兜底。"""
    normalized_project_url = Normalizer.repo_url(project_web_url) or ""
    if not normalized_project_url:
        return None

    exact_repo = repo_by_url.get(normalized_project_url)
    if exact_repo is not None:
        return MatchedRepoContext(
            settings=exact_repo,
            repo_key=exact_repo.key,
            repo_url=Normalizer.repo_url(exact_repo.web_url) or exact_repo.web_url,
        )

    for repo in repos:
        pattern = Normalizer.optional_string(repo.web_url_pattern)
        if not pattern:
            continue
        if re.fullmatch(pattern, normalized_project_url):
            fallback_repo_key = Normalizer.repo_key_from_url(normalized_project_url)
            if not fallback_repo_key:
                continue
            return MatchedRepoContext(
                settings=repo,
                repo_key=fallback_repo_key,
                repo_url=normalized_project_url,
            )

    return None
