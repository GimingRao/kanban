"""Configuration for AI Code Kafka Consumer."""

from __future__ import annotations

from pathlib import Path
from typing import Any


class AICodeConsumerConfig:
    """Configuration for AI Code Kafka Consumer.

    Attributes:
        kafka_brokers: Kafka broker addresses (comma-separated)
        kafka_topic: Kafka topic to consume from
        consumer_group: Consumer group ID
        failed_messages_path: Directory path for storing failed messages
        poll_timeout_ms: Timeout in milliseconds for polling messages
        max_poll_records: Maximum number of records to fetch in a single poll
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
        """Initialize the consumer configuration.

        Args:
            kafka_brokers: Kafka broker addresses (comma-separated, e.g. "localhost:9092")
            kafka_topic: Kafka topic to consume from
            consumer_group: Consumer group ID for offset management
            failed_messages_path: Directory path for storing failed messages
            poll_timeout_ms: Timeout in milliseconds for polling messages
            max_poll_records: Maximum number of records to fetch in a single poll

        Raises:
            ValueError: If kafka_brokers or kafka_topic is empty
        """
        # Validate kafka_brokers
        if not kafka_brokers or not kafka_brokers.strip():
            raise ValueError("kafka_brokers must not be empty")

        # Validate kafka_topic
        if not kafka_topic or not kafka_topic.strip():
            raise ValueError("kafka_topic must not be empty")

        self.kafka_brokers = kafka_brokers.strip()
        self.kafka_topic = kafka_topic.strip()
        self.consumer_group = consumer_group
        self.failed_messages_path = failed_messages_path
        self.poll_timeout_ms = poll_timeout_ms
        self.max_poll_records = max_poll_records

    def ensure_failed_messages_dir(self) -> Path:
        """Ensure the failed messages directory exists.

        Returns:
            Path: The path to the failed messages directory
        """
        path = Path(self.failed_messages_path)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @classmethod
    def from_dict(cls, config_dict: dict[str, Any]) -> "AICodeConsumerConfig":
        """Create configuration from a dictionary.

        Args:
            config_dict: Dictionary containing configuration values

        Returns:
            AICodeConsumerConfig: Configuration instance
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
        """Create configuration from pydantic settings.

        Args:
            settings: AICodeConsumerSettings instance from app.core.config

        Returns:
            AICodeConsumerConfig: Configuration instance
        """
        return cls(
            kafka_brokers=settings.kafka_brokers,
            kafka_topic=settings.kafka_topic,
            consumer_group=settings.consumer_group,
            failed_messages_path=settings.failed_messages_path,
            poll_timeout_ms=settings.poll_timeout_ms,
            max_poll_records=settings.max_poll_records,
        )
