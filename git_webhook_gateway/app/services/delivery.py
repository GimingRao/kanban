from __future__ import annotations

import json
import threading
from collections.abc import Callable
from typing import Any

from git_webhook_gateway.app.core.config import KafkaSettings
from git_webhook_gateway.app.schemas import CommitEvent


class KafkaDeliveryError(RuntimeError):
    """表示 Kafka 投递不可用。"""


def _load_kafka_producer_class() -> type[Any]:
    """延迟导入 KafkaProducer，避免测试环境强依赖。"""
    try:
        from kafka import KafkaProducer
    except ImportError as exc:
        raise KafkaDeliveryError("kafka-python is not installed, gateway Kafka delivery is unavailable") from exc
    return KafkaProducer


def _json_serializer(value: dict[str, Any]) -> bytes:
    """使用 UTF-8 编码序列化 Kafka 消息。"""
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def _normalize_bootstrap_servers(servers: list[str]) -> list[str]:
    """清理配置中的 Broker 地址列表。"""
    return [item.strip() for item in servers if item and item.strip()]


class KafkaEventProducer:
    """将 Git 提交事件投递到共享 Kafka Topic。"""

    def __init__(
        self,
        settings: KafkaSettings,
        *,
        producer_factory: Callable[..., Any] | None = None,
    ) -> None:
        """初始化 Kafka 生产者。"""
        self._settings = settings
        self._producer_factory = producer_factory
        self._producer: Any | None = None
        self._lock = threading.Lock()

    def publish_commit_events(self, events: list[CommitEvent]) -> dict[str, int]:
        """按 commit 单条投递消息，并使用作者信息作为分区 key。"""
        if not self._settings.enabled:
            raise KafkaDeliveryError("kafka delivery is disabled")

        bootstrap_servers = _normalize_bootstrap_servers(self._settings.bootstrap_servers)
        if not bootstrap_servers:
            raise KafkaDeliveryError("kafka bootstrap_servers is not configured")

        producer = self._get_or_create_producer(bootstrap_servers)
        queued = 0
        for event in events:
            future = producer.send(
                self._settings.topic_code_events,
                key=self._build_key(event.author),
                value={
                    "event": "git.commit",
                    "body": event.model_dump(mode="json"),
                },
            )
            future.get(timeout=self._settings.send_timeout_seconds)
            queued += 1
        producer.flush()
        return {"queued": queued}

    def close(self) -> None:
        """关闭底层 Kafka 生产者。"""
        with self._lock:
            if self._producer is None:
                return
            self._producer.close()
            self._producer = None

    def _get_or_create_producer(self, bootstrap_servers: list[str]) -> Any:
        """懒加载 KafkaProducer，避免应用启动时强依赖连接可用。"""
        with self._lock:
            if self._producer is not None:
                return self._producer

            if self._producer_factory is not None:
                self._producer = self._producer_factory(
                    bootstrap_servers=bootstrap_servers,
                    value_serializer=_json_serializer,
                    acks="all",
                    max_request_size=10 * 1024 * 1024,
                )
                return self._producer

            kafka_producer_cls = _load_kafka_producer_class()
            self._producer = kafka_producer_cls(
                bootstrap_servers=bootstrap_servers,
                value_serializer=_json_serializer,
                acks="all",
                max_request_size=10 * 1024 * 1024,  # 10MB，避免大 commit diff 超限
            )
            return self._producer

    def _build_key(self, author: Any) -> bytes:
        """将作者信息序列化为稳定的 Kafka key。"""
        # 网关侧只使用作者邮箱作为 Kafka key，和消费侧分区规则保持一致。
        email = (getattr(author, "email", None) or "").strip()
        return email.encode("utf-8")
