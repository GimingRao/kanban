from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml
from pydantic import BaseModel, Field, root_validator

if TYPE_CHECKING:
    from app.domain.ai_code_cleanup.config import AICodeCleanupConfig


def load_yaml_config(config_path: str | Path = "config/settings.yaml") -> dict[str, Any]:
    """
    从YAML文件加载配置
    """
    config_file = Path(config_path)

    # 如果指定的配置文件不存在，尝试从项目根目录查找
    if not config_file.is_absolute():
        # config.py 位于 app/core/ 下，需要向上三级到项目根目录
        project_root = Path(__file__).parent.parent.parent
        config_file = project_root / config_path

    if not config_file.exists():
        raise FileNotFoundError(f"配置文件不存在: {config_file}")

    with open(config_file, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


class GitLabSettings(BaseModel):
    """GitLab 配置"""
    token: str = Field(..., description="GitLab 访问令牌")
    base_url: str = Field("https://gitlab.com", description="GitLab 基础 URL")
    webhook_token: str = Field(..., description="GitLab Push Webhook Secret Token")


class DatabaseSettings(BaseModel):
    """数据库配置"""
    host: str = Field("localhost", description="数据库主机")
    port: int = Field(5432, description="数据库端口")
    username: str = Field(..., description="数据库用户名")
    password: str = Field(..., description="数据库密码")
    database: str = Field(..., description="数据库名称")

    @property
    def dsn(self) -> str:
        """生成 PostgreSQL DSN 连接字符串"""
        return (
            f"postgresql://{self.username}:{self.password}"
            f"@{self.host}:{self.port}/{self.database}"
        )


class AppSettings(BaseModel):
    """应用配置"""
    timezone: str = Field("Asia/Shanghai", description="时区")
    schedule_time: str = Field("01:00", description="定时任务执行时间")


class LoggingSettings(BaseModel):
    """日志配置"""
    level: str = Field("INFO", description="日志级别")
    format: str = Field(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        description="日志格式"
    )


class RepoConfig(BaseModel):
    """单个仓库配置"""
    name: str
    web_url: str
    branches: list[str] = Field(default_factory=list)
    branch: str | None = None

    @root_validator(pre=True)
    def normalize_branches(cls, values: dict[str, Any]) -> dict[str, Any]:
        branches = values.get("branches")
        if branches is None:
            branch = values.get("branch")
            if branch:
                branches = [branch]
        if isinstance(branches, str):
            branches = [branches]

        if branches is None:
            raise ValueError("branches must not be empty")

        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in branches:
            branch = (raw or "").strip()
            if not branch:
                continue
            if branch in seen:
                continue
            seen.add(branch)
            cleaned.append(branch)

        if not cleaned:
            raise ValueError("branches must not be empty")

        values["branches"] = cleaned
        return values


class AICodeConsumerSettings(BaseModel):
    """AI Code Kafka Consumer 配置"""
    kafka_brokers: str = Field(..., description="Kafka broker addresses")
    kafka_topic: str = Field("code-changes", description="Kafka topic to consume from")
    consumer_group: str = Field("ai-code-consumer-group", description="Consumer group ID")
    failed_messages_path: str = Field(
        "/var/log/ai_code_consumer/failed_messages",
        description="Directory path for storing failed messages"
    )
    poll_timeout_ms: int = Field(1000, description="Timeout in milliseconds for polling")
    max_poll_records: int = Field(100, description="Maximum records to fetch per poll")


class Settings(BaseModel):
    """应用总配置"""
    gitlab: GitLabSettings
    database: DatabaseSettings
    app: AppSettings
    logging: LoggingSettings
    repos: list[RepoConfig]
    ai_code_consumer: AICodeConsumerSettings | None = None
    ai_code_cleanup: AICodeCleanupConfig | None = None


@lru_cache
def get_settings(config_path: str | Path = "config/settings.yaml") -> Settings:
    """
    获取配置实例（带缓存）

    Args:
        config_path: 配置文件路径，默认为 config/settings.yaml

    Returns:
        Settings: 配置实例
    """
    # Import at runtime to enable Pydantic model rebuild
    from app.domain.ai_code_cleanup.config import AICodeCleanupConfig

    # Rebuild Settings model to include AICodeCleanupConfig type
    Settings.model_rebuild()

    config_data = load_yaml_config(config_path)

    return Settings(
        gitlab=GitLabSettings(**config_data.get("gitlab", {})),
        database=DatabaseSettings(**config_data.get("database", {})),
        app=AppSettings(**config_data.get("app", {})),
        logging=LoggingSettings(**config_data.get("logging", {})),
        repos=[RepoConfig(**repo) for repo in config_data.get("repos", [])],
        ai_code_consumer=_load_ai_code_consumer_config(config_data),
        ai_code_cleanup=_load_ai_code_cleanup_config(config_data),
    )


def _load_ai_code_consumer_config(config_data: dict[str, Any]) -> AICodeConsumerSettings | None:
    """Load AI code consumer configuration if present.

    Args:
        config_data: Raw configuration data from YAML

    Returns:
        AICodeConsumerSettings | None: Configuration instance or None
    """
    consumer_config = config_data.get("ai_code_consumer")
    if not consumer_config:
        return None

    return AICodeConsumerSettings(**consumer_config)


def _load_ai_code_cleanup_config(
    config_data: dict[str, Any]
) -> AICodeCleanupConfig | None:
    """Load AI code cleanup configuration if present.

    Args:
        config_data: Raw configuration data from YAML

    Returns:
        AICodeCleanupConfig | None: Configuration instance or None
    """
    cleanup_config = config_data.get("ai_code_cleanup")
    if not cleanup_config:
        return None

    # Import at runtime to avoid circular import
    from app.domain.ai_code_cleanup.config import AICodeCleanupConfig

    return AICodeCleanupConfig(**cleanup_config)
