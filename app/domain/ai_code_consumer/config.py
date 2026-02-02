"""AI 代码 Kafka 消费者配置。"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class AICodeConsumerConfig:
    """AI 代码 Kafka 消费者配置。

    Attributes:
        kafka_brokers: Kafka 代理地址（逗号分隔）
        kafka_topic: 要消费的 Kafka 主题
        consumer_group: 消费者组 ID
        failed_messages_path: 存储失败消息的目录路径
        poll_timeout_ms: 轮询消息的超时时间（毫秒）
        max_poll_records: 单次轮询获取的最大记录数
    """

    def __init__(
        self,
        kafka_brokers: str,
        kafka_topic: str = "code-changes",
        consumer_group: str = "ai-code-consumer-group",
        failed_messages_path: str = "/var/log/ai_code_consumer/failed_messages",
        poll_timeout_ms: int = 1000,
        max_poll_records: int = 100,
    ) -> None:
        """初始化消费者配置。

        Args:
            kafka_brokers: Kafka 代理地址（逗号分隔，例如 "localhost:9092"）
            kafka_topic: 要消费的 Kafka 主题
            consumer_group: 用于偏移量管理的消费者组 ID
            failed_messages_path: 存储失败消息的目录路径
            poll_timeout_ms: 轮询消息的超时时间（毫秒）
            max_poll_records: 单次轮询获取的最大记录数

        Raises:
            ValueError: 如果 kafka_brokers 或 kafka_topic 为空
        """
        # 验证 kafka_brokers
        if not kafka_brokers or not kafka_brokers.strip():
            raise ValueError("kafka_brokers must not be empty")

        # 验证 kafka_topic
        if not kafka_topic or not kafka_topic.strip():
            raise ValueError("kafka_topic must not be empty")

        self.kafka_brokers = kafka_brokers.strip()
        self.kafka_topic = kafka_topic.strip()
        self.consumer_group = consumer_group
        self.failed_messages_path = failed_messages_path
        self.poll_timeout_ms = poll_timeout_ms
        self.max_poll_records = max_poll_records

    def ensure_failed_messages_dir(self) -> Path:
        """确保失败消息目录存在。

        Returns:
            Path: 失败消息目录的路径
        """
        path = Path(self.failed_messages_path)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @classmethod
    def from_dict(cls, config_dict: dict[str, Any]) -> "AICodeConsumerConfig":
        """从字典创建配置。

        Args:
            config_dict: 包含配置值的字典

        Returns:
            AICodeConsumerConfig: 配置实例
        """
        return cls(
            kafka_brokers=config_dict.get("kafka_brokers", ""),
            kafka_topic=config_dict.get("kafka_topic", "code-changes"),
            consumer_group=config_dict.get(
                "consumer_group", "ai-code-consumer-group"
            ),
            failed_messages_path=config_dict.get(
                "failed_messages_path",
                "/var/log/ai_code_consumer/failed_messages",
            ),
            poll_timeout_ms=config_dict.get("poll_timeout_ms", 1000),
            max_poll_records=config_dict.get("max_poll_records", 100),
        )

    @classmethod
    def from_pydantic_settings(
        cls,
        settings: "AICodeConsumerSettings",  # noqa: F821
    ) -> "AICodeConsumerConfig":
        """从 pydantic 设置创建配置。

        Args:
            settings: 来自 app.core.config 的 AICodeConsumerSettings 实例

        Returns:
            AICodeConsumerConfig: 配置实例
        """
        return cls(
            kafka_brokers=settings.kafka_brokers,
            kafka_topic=settings.kafka_topic,
            consumer_group=settings.consumer_group,
            failed_messages_path=settings.failed_messages_path,
            poll_timeout_ms=settings.poll_timeout_ms,
            max_poll_records=settings.max_poll_records,
        )
