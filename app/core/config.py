from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml
from pydantic import BaseModel, Field, model_validator

if TYPE_CHECKING:
    from app.domain.ai_code_cleanup.config import AICodeCleanupConfig


def load_yaml_config(config_path: str | Path = "config/settings.yaml") -> dict[str, Any]:
    """从 YAML 文件加载应用配置。"""
    config_file = Path(config_path)
    if not config_file.is_absolute():
        project_root = Path(__file__).parent.parent.parent
        config_file = project_root / config_path

    if not config_file.exists():
        raise FileNotFoundError(f"配置文件不存在: {config_file}")

    with config_file.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


class GitLabSettings(BaseModel):
    """GitLab 相关配置。"""

    webhook_token: str = Field("", description="GitLab Push Webhook Secret Token")


class DatabaseSettings(BaseModel):
    """数据库连接配置。"""

    host: str = Field("localhost", description="数据库主机")
    port: int = Field(5432, description="数据库端口")
    username: str = Field(..., description="数据库用户名")
    password: str = Field(..., description="数据库密码")
    database: str = Field(..., description="数据库名称")

    @property
    def dsn(self) -> str:
        """生成 PostgreSQL DSN。"""
        return (
            f"postgresql://{self.username}:{self.password}"
            f"@{self.host}:{self.port}/{self.database}"
        )


class AppSettings(BaseModel):
    """应用基础配置。"""

    timezone: str = Field("Asia/Shanghai", description="时区")
    root_path: str = Field("/api", description="反向代理部署时的 URL 前缀")


class LoggingSettings(BaseModel):
    """日志配置。"""

    level: str = Field("INFO", description="日志级别")
    format: str = Field(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        description="日志格式",
    )
    directory: str = Field("Logs", description="日志文件目录")
    error_filename: str = Field("error.log", description="错误日志文件名")
    rotation_when: str = Field("midnight", description="日志轮转周期")
    rotation_interval: int = Field(1, description="日志轮转间隔")
    backup_count: int = Field(30, description="保留的历史日志数量")


class FeishuSettings(BaseModel):
    """飞书通讯录导入配置。"""

    app_id: str = Field(..., description="飞书应用 ID")
    app_secret: str = Field(..., description="飞书应用密钥")
    root_department_id: str = Field(..., description="根部门 ID")


class KafkaSettings(BaseModel):
    """Kafka 相关配置。"""

    enabled: bool = Field(False, description="是否启用 Kafka 事件链路")
    bootstrap_servers: list[str] = Field(default_factory=list, description="Kafka Broker 地址列表")
    topic_code_events: str = Field("code-events", description="共享代码事件 Topic")
    topic_ai_code_events: str | None = Field(
        default=None,
        description="兼容旧配置字段，未设置 topic_code_events 时回退使用",
    )
    consumer_group: str = Field("kanban-code-events", description="共享代码事件消费组")
    consumer_count: int = Field(3, ge=1, description="消费实例数量")
    failed_messages_dir: str = Field(
        "logs/ai_code_consumer/failed_messages",
        description="Kafka 消费失败消息的落盘目录",
    )

    @model_validator(mode="before")
    @classmethod
    def fill_shared_topic_from_legacy_field(cls, data: Any) -> Any:
        """兼容旧版 topic_ai_code_events 配置字段。"""
        if not isinstance(data, dict):
            return data

        if data.get("topic_code_events"):
            return data

        legacy_topic = data.get("topic_ai_code_events")
        if not legacy_topic:
            return data

        updated = dict(data)
        updated["topic_code_events"] = legacy_topic
        return updated


class MinioSettings(BaseModel):
    """MinIO 对象存储配置。"""

    endpoint: str = Field(..., description="MinIO 服务地址")
    access_key: str = Field(..., description="MinIO 访问密钥")
    secret_key: str = Field(..., description="MinIO 密钥")
    bucket: str = Field(..., description="Skill 压缩包存储桶")
    secure: bool = Field(False, description="是否使用 HTTPS")


class LangfuseSettings(BaseModel):
    """Langfuse 公开 API 配置。"""

    base_url: str = Field("", description="Langfuse 公开 API 基础地址")
    api_key: str = Field("", description="Langfuse 公开 API 密钥，格式为 pk:sk")


class Settings(BaseModel):
    """应用总配置。"""

    gitlab: GitLabSettings | None = None
    database: DatabaseSettings
    app: AppSettings
    logging: LoggingSettings
    ai_code_cleanup: AICodeCleanupConfig | None = None
    feishu: FeishuSettings | None = None
    kafka: KafkaSettings | None = None
    minio: MinioSettings | None = None
    langfuse: LangfuseSettings | None = None


@lru_cache
def get_settings(config_path: str | Path = "config/settings.yaml") -> Settings:
    """获取配置实例并缓存结果。"""
    from app.domain.ai_code_cleanup.config import AICodeCleanupConfig

    Settings.model_rebuild()
    config_data = load_yaml_config(config_path)
    gitlab_config = config_data.get("gitlab")
    return Settings(
        gitlab=GitLabSettings(**gitlab_config) if gitlab_config else None,
        database=DatabaseSettings(**config_data.get("database", {})),
        app=AppSettings(**config_data.get("app", {})),
        logging=LoggingSettings(**config_data.get("logging", {})),
        ai_code_cleanup=_load_ai_code_cleanup_config(config_data),
        feishu=_load_feishu_config(config_data),
        kafka=_load_kafka_config(config_data),
        minio=_load_minio_config(config_data),
        langfuse=_load_langfuse_config(config_data),
    )


def _load_ai_code_cleanup_config(config_data: dict[str, Any]) -> AICodeCleanupConfig | None:
    """按需加载 AI 代码清理配置。"""
    cleanup_config = config_data.get("ai_code_cleanup")
    if not cleanup_config:
        return None

    from app.domain.ai_code_cleanup.config import AICodeCleanupConfig

    return AICodeCleanupConfig(**cleanup_config)


def _load_feishu_config(config_data: dict[str, Any]) -> FeishuSettings | None:
    """按需加载飞书配置。"""
    feishu_config = config_data.get("feishu")
    if not feishu_config:
        return None
    return FeishuSettings(**feishu_config)


def _load_kafka_config(config_data: dict[str, Any]) -> KafkaSettings | None:
    """按需加载 Kafka 配置。"""
    kafka_config = config_data.get("kafka")
    if not kafka_config:
        return None
    return KafkaSettings(**kafka_config)


def _load_minio_config(config_data: dict[str, Any]) -> MinioSettings | None:
    """按需加载 MinIO 配置。"""
    minio_config = config_data.get("minio")
    if not minio_config:
        return None
    return MinioSettings(**minio_config)


def _load_langfuse_config(config_data: dict[str, Any]) -> LangfuseSettings | None:
    """按需加载 Langfuse 配置。"""
    langfuse_config = config_data.get("langfuse")
    if not langfuse_config:
        return None
    return LangfuseSettings(**langfuse_config)
