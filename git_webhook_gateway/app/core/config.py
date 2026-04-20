from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from git_webhook_gateway.app.utils import Normalizer

DEFAULT_CONFIG_ENCODING = "utf-8"
DEFAULT_YAML_DUMP_OPTIONS = {
    "allow_unicode": True,
    "sort_keys": False,
}


class RepoUpsertResult(BaseModel):
    """保存仓库配置写回结果。"""

    path: Path
    settings: "GatewaySettings"
    repo: "RepoSettings"
    action: str


class RepoIgnoreUpdateResult(BaseModel):
    """保存仓库 Ignore 配置写回结果。"""

    path: Path
    settings: "GatewaySettings"
    repo: "RepoSettings"
    matched_repo_url: str
    updated_by_pattern: bool


DEFAULT_IGNORE_PATTERNS = [".md", ".markdown", ".json", ".yml", ".yaml"]



class GitLabSettings(BaseModel):
    """GitLab 网关基础配置。"""

    webhook_token: str = Field("", description="GitLab Webhook Token")


class RepoSettings(BaseModel):
    """单仓库配置。"""

    model_config = ConfigDict(populate_by_name=True)

    key: str
    web_url: str
    web_url_pattern: str = Field("", description="仓库 URL 的正则兜底匹配规则")
    token: str
    ignore: list[str] = Field(default_factory=list, alias="Ignore", description="仓库级忽略规则，支持类似 .gitignore 的写法")

    @model_validator(mode="before")
    @classmethod
    def fill_key_from_legacy_fields(cls, data: Any) -> Any:
        """兼容旧配置格式，在缺少 `key` 时自动回填仓库标识。"""
        if not isinstance(data, dict):
            return data

        if data.get("key"):
            return data

        key = cls._normalize_key(data.get("name")) or cls._key_from_web_url(data.get("web_url"))
        if not key:
            return data

        updated = dict(data)
        updated["key"] = key
        return updated

    @staticmethod
    def _normalize_key(value: Any) -> str | None:
        """标准化旧配置里的 `name` 字段，作为仓库标识。"""
        if value is None:
            return None
        normalized = str(value).strip().strip("/")
        return normalized or None

    @staticmethod
    def _key_from_web_url(value: Any) -> str | None:
        """从仓库 URL 中推导仓库标识，兼容旧配置未提供 `name` 的场景。"""
        if value is None:
            return None
        normalized = str(value).strip().rstrip("/")
        if not normalized:
            return None
        if normalized.endswith(".git"):
            normalized = normalized[:-4]
        path = urlsplit(normalized).path.strip("/")
        return path or None


class KafkaSettings(BaseModel):
    """网关 Kafka 生产配置。"""

    enabled: bool = Field(True, description="是否启用 Kafka 投递")
    bootstrap_servers: list[str] = Field(default_factory=list, description="Kafka Broker 地址列表")
    topic_code_events: str = Field("code-events", description="共享代码事件 Topic")
    send_timeout_seconds: float = Field(10.0, description="Kafka 发送确认超时时间")


class MainServiceSettings(BaseModel):
    """主服务去重查询配置。"""

    base_url: str = Field("", description="主服务地址")
    exists_path: str = Field("/api/v1/commits/exists", description="主服务批量查重接口")
    auth_token: str = Field("", description="主服务鉴权 Token")
    timeout_seconds: float = Field(10.0, description="批量查重请求超时时间")


class LoggingSettings(BaseModel):
    """网关日志配置。"""

    level: str = Field("INFO", description="日志级别")
    format: str = Field("%(asctime)s - %(name)s - %(levelname)s - %(message)s", description="日志格式")


class GatewaySettings(BaseModel):
    """网关完整配置。"""

    model_config = ConfigDict(populate_by_name=True)

    gitlab: GitLabSettings = GitLabSettings()
    ignore: list[str] = Field(
        default_factory=lambda: list(DEFAULT_IGNORE_PATTERNS),
        alias="Ignore",
        description="全局忽略规则，支持类似 .gitignore 的写法",
    )
    repos: list[RepoSettings] = []
    kafka: KafkaSettings = KafkaSettings()
    main_service: MainServiceSettings = MainServiceSettings()
    logging: LoggingSettings = LoggingSettings()


def load_settings(config_path: str | Path | None = None) -> GatewaySettings:
    """从候选路径中加载网关配置。"""
    path = _resolve_config_path(config_path)
    with path.open("r", encoding=DEFAULT_CONFIG_ENCODING) as handle:
        raw = yaml.safe_load(handle) or {}
    return GatewaySettings(**raw)


def save_settings(settings: GatewaySettings, *, config_path: str | Path | None = None) -> Path:
    """将网关配置写回目标 YAML 文件。"""
    explicit_path = config_path or os.getenv("GATEWAY_CONFIG_PATH")
    path = Path(explicit_path) if explicit_path else _resolve_config_path(config_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = settings.model_dump(by_alias=True, exclude_none=True)
    with path.open("w", encoding=DEFAULT_CONFIG_ENCODING) as handle:
        yaml.safe_dump(raw, handle, **DEFAULT_YAML_DUMP_OPTIONS)
    return path


def ensure_settings_file(config_path: str | Path | None = None) -> Path:
    """确保配置文件存在，不存在时写入默认配置。"""
    explicit_path = config_path or os.getenv("GATEWAY_CONFIG_PATH")
    path = Path(explicit_path) if explicit_path else _resolve_config_path(config_path)
    if path.exists():
        return path
    save_settings(GatewaySettings(), config_path=path)
    return path




def upsert_repo_settings(*, repo_url: str, token: str, config_path: str | Path | None = None) -> RepoUpsertResult:
    """按归一化仓库地址新增或更新仓库配置。"""
    normalized_repo_url = Normalizer.repo_url(repo_url)
    normalized_token = Normalizer.optional_string(token)
    if not normalized_repo_url:
        raise ValueError("repo_url 不能为空")
    if not normalized_token:
        raise ValueError("token 不能为空")

    resolved_path = ensure_settings_file(config_path) if config_path is not None else _resolve_config_path(config_path)
    settings = load_settings(resolved_path).model_copy(deep=True)
    action = "created"
    updated_repo: RepoSettings | None = None

    for index, repo in enumerate(settings.repos):
        if Normalizer.repo_url(repo.web_url) != normalized_repo_url:
            continue
        updated_repo = repo.model_copy(update={"web_url": normalized_repo_url, "token": normalized_token})
        settings.repos[index] = updated_repo
        action = "updated"
        break

    if updated_repo is None:
        repo_key = Normalizer.repo_key_from_url(normalized_repo_url)
        if not repo_key:
            raise ValueError("无法从 repo_url 推导 repo.key")
        updated_repo = RepoSettings(key=repo_key, web_url=normalized_repo_url, token=normalized_token)
        settings.repos.append(updated_repo)

    path = save_settings(settings, config_path=resolved_path)
    return RepoUpsertResult(path=path, settings=settings, repo=updated_repo, action=action)


def update_repo_ignore_settings(
    *,
    repo_url: str,
    ignore: list[str],
    config_path: str | Path | None = None,
) -> RepoIgnoreUpdateResult:
    """按归一化仓库地址或正则匹配规则更新仓库 Ignore 配置。"""
    normalized_repo_url = Normalizer.repo_url(repo_url)
    if not normalized_repo_url:
        raise ValueError("repo_url 不能为空")

    resolved_path = ensure_settings_file(config_path) if config_path is not None else _resolve_config_path(config_path)
    settings = load_settings(resolved_path).model_copy(deep=True)

    updated_repo, updated_by_pattern = _update_repo_ignore_by_match(
        settings.repos,
        normalized_repo_url=normalized_repo_url,
        ignore=ignore,
    )
    if updated_repo is None:
        raise ValueError("repo 未配置")

    path = save_settings(settings, config_path=resolved_path)
    return RepoIgnoreUpdateResult(
        path=path,
        settings=settings,
        repo=updated_repo,
        matched_repo_url=normalized_repo_url,
        updated_by_pattern=updated_by_pattern,
    )


def _update_repo_ignore_by_match(
    repos: list[RepoSettings],
    *,
    normalized_repo_url: str,
    ignore: list[str],
) -> tuple[RepoSettings | None, bool]:
    normalized_ignore = [item for item in (Normalizer.optional_string(raw) for raw in ignore) if item]

    for index, repo in enumerate(repos):
        if Normalizer.repo_url(repo.web_url) != normalized_repo_url:
            continue
        updated_repo = repo.model_copy(update={"ignore": normalized_ignore})
        repos[index] = updated_repo
        return updated_repo, False

    pattern_repo, pattern_index = _find_repo_by_pattern(repos, normalized_repo_url)
    if pattern_repo is None or pattern_index is None:
        return None, False

    updated_repo = pattern_repo.model_copy(update={"ignore": normalized_ignore})
    repos[pattern_index] = updated_repo
    return updated_repo, True


def _find_repo_by_pattern(repos: list[RepoSettings], normalized_repo_url: str) -> tuple[RepoSettings | None, int | None]:
    import re

    for index, repo in enumerate(repos):
        pattern = Normalizer.optional_string(repo.web_url_pattern)
        if not pattern:
            continue
        if re.fullmatch(pattern, normalized_repo_url):
            return repo, index
    return None, None


def find_repo_settings_by_url(
    repos: list[RepoSettings],
    *,
    repo_url: str,
) -> RepoSettings | None:
    """按归一化 URL 或 regex fallback 查找 repo 配置项。"""
    normalized_repo_url = Normalizer.repo_url(repo_url)
    if not normalized_repo_url:
        return None

    for repo in repos:
        if Normalizer.repo_url(repo.web_url) == normalized_repo_url:
            return repo

    pattern_repo, _ = _find_repo_by_pattern(repos, normalized_repo_url)
    return pattern_repo


def get_repo_ignore(repo: RepoSettings) -> list[str]:
    """返回仓库级 Ignore，保持拷贝语义避免意外共享。"""
    return list(repo.ignore)


def _resolve_config_path(config_path: str | Path | None) -> Path:
    """解析配置文件真实路径。"""
    gateway_root = Path(__file__).resolve().parents[2]
    workspace_root = Path(__file__).resolve().parents[3]

    explicit_path = config_path or os.getenv("GATEWAY_CONFIG_PATH")
    candidates: list[Path] = []

    if explicit_path:
        candidates.extend(_build_candidates(Path(explicit_path), gateway_root, workspace_root))
    else:
        candidates.extend(
            [
                gateway_root / "config/settings.yaml",
                workspace_root / "git_webhook_gateway/config/settings.yaml",
                workspace_root / "config/settings.yaml",
            ]
        )

    for path in candidates:
        if path.exists():
            return path

    searched = "\n".join(f"- {item}" for item in candidates)
    raise FileNotFoundError(f"Gateway config not found. searched:\n{searched}")


def _build_candidates(path: Path, gateway_root: Path, workspace_root: Path) -> list[Path]:
    """为相对路径生成候选列表。"""
    if path.is_absolute():
        return [path]
    cwd = Path.cwd()
    return [cwd / path, gateway_root / path, workspace_root / path]
