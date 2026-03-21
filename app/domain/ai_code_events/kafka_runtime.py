from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import KafkaSettings, get_settings
from app.core.db import get_session_factory
from app.domain.ai_code_events.parser import AICodeEventParser
from app.domain.ai_code_events.storage import AICodeEventStorage

logger = logging.getLogger(__name__)


class KafkaRuntimeError(RuntimeError):
    """表示 Kafka 运行时不可用。"""


def _load_kafka_classes() -> tuple[type[Any], type[Any], type[Any], type[Any]]:
    """延迟导入 Kafka 客户端类型，避免测试环境强依赖。"""
    try:
        from kafka import KafkaConsumer, KafkaProducer, TopicPartition
        from kafka.structs import OffsetAndMetadata
    except ImportError as exc:
        raise KafkaRuntimeError(
            "kafka-python is not installed, AI code event async ingest is unavailable"
        ) from exc
    return KafkaProducer, KafkaConsumer, TopicPartition, OffsetAndMetadata


def _normalize_bootstrap_servers(servers: list[str]) -> list[str]:
    """清理配置中的 Broker 地址列表。"""
    return [item.strip() for item in servers if item and item.strip()]


def _json_serializer(value: dict[str, Any]) -> bytes:
    """使用 UTF-8 编码序列化 Kafka 消息。"""
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def _json_deserializer(value: bytes) -> dict[str, Any]:
    """使用 UTF-8 编码反序列化 Kafka 消息。"""
    return json.loads(value.decode("utf-8"))


def _build_offset_and_metadata(
    offset_and_metadata_cls: type[Any],
    offset: int,
) -> Any:
    """兼容不同 kafka-python 版本的 OffsetAndMetadata 构造签名。"""
    try:
        # 新版 kafka-python 要求显式传入 leader_epoch。
        return offset_and_metadata_cls(offset, None, -1)
    except TypeError:
        return offset_and_metadata_cls(offset, None)


class AICodeEventKafkaProducer:
    """负责将 AI 代码事件投递到 Kafka。"""

    def __init__(
        self,
        settings: KafkaSettings,
        *,
        producer_factory: Callable[..., Any] | None = None,
    ) -> None:
        """初始化生产者，允许测试时注入自定义工厂。"""
        self._settings = settings
        self._producer_factory = producer_factory
        self._producer: Any | None = None
        self._lock = threading.Lock()

    def publish_event(self, *, event_id: str, payload: dict[str, Any]) -> None:
        """将单条 AI 代码事件写入 Kafka 并等待 broker 确认。"""
        if not self._settings.enabled:
            raise KafkaRuntimeError("kafka is disabled")

        bootstrap_servers = _normalize_bootstrap_servers(self._settings.bootstrap_servers)
        if not bootstrap_servers:
            raise KafkaRuntimeError("kafka bootstrap_servers is not configured")

        producer = self._get_or_create_producer(bootstrap_servers)
        message = {
            "event_id": event_id,
            "payload": payload,
            "queued_at": datetime.utcnow().isoformat(),
        }
        future = producer.send(
            self._settings.topic_ai_code_events,
            key=event_id.encode("utf-8"),
            value=message,
        )
        future.get(timeout=10)
        producer.flush()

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
                )
                return self._producer

            KafkaProducer, _, _, _ = _load_kafka_classes()
            self._producer = KafkaProducer(
                bootstrap_servers=bootstrap_servers,
                value_serializer=_json_serializer,
                acks="all",
            )
            return self._producer


class AICodeEventKafkaConsumerRunner:
    """在后台线程中消费 Kafka AI 代码事件并异步落库。"""

    def __init__(
        self,
        settings: KafkaSettings,
        *,
        session_factory: sessionmaker[Session] | Callable[[], Session] | None = None,
        consumer_factory: Callable[..., Any] | None = None,
    ) -> None:
        """初始化消费者运行器。"""
        self._settings = settings
        self._session_factory = session_factory or get_session_factory()
        self._consumer_factory = consumer_factory
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._consumer: Any | None = None

    def start(self) -> None:
        """启动后台消费线程。"""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="ai-code-event-kafka-consumer",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        """停止后台消费线程并关闭底层消费者。"""
        self._stop_event.set()
        if self._consumer is not None:
            try:
                self._consumer.wakeup()
            except Exception:
                logger.debug("Kafka consumer wakeup failed during shutdown", exc_info=True)
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        if self._consumer is not None:
            try:
                self._consumer.close()
            except Exception:
                logger.warning("Failed to close AI code event Kafka consumer", exc_info=True)
            finally:
                self._consumer = None

    def process_message(self, message: Any) -> bool:
        """处理单条 Kafka 消息，成功或幂等重复时返回 True。"""
        event_id = self._extract_event_id(message)
        try:
            value = self._extract_message_value(message)
            payload = value.get("payload")
            if not isinstance(payload, dict):
                raise ValueError("payload must be an object")

            parser = AICodeEventParser()
            parsed = parser.parse_payload(
                payload,
                raw_payload=value,
                fallback_event_id=value.get("event_id"),
            )

            if parsed.is_discarded:
                logger.info(
                    "Discarded AI code event from Kafka event_id=%s topic=%s partition=%s offset=%s reason=%s",
                    parsed.event_id,
                    getattr(message, "topic", ""),
                    getattr(message, "partition", ""),
                    getattr(message, "offset", ""),
                    parsed.discard_reason,
                )
                return True

            if not parsed.is_valid:
                raise ValueError(f"invalid AI code event: {parsed.validation_errors}")

            with self._session_factory() as session:
                storage = AICodeEventStorage()
                record = storage.store_ai_code_event(session, parsed)
                session.commit()

            if record is None:
                logger.info(
                    "Skipped duplicate AI code event event_id=%s topic=%s partition=%s offset=%s",
                    parsed.event_id,
                    getattr(message, "topic", ""),
                    getattr(message, "partition", ""),
                    getattr(message, "offset", ""),
                )
            else:
                logger.info(
                    "Stored AI code event from Kafka event_id=%s topic=%s partition=%s offset=%s",
                    parsed.event_id,
                    getattr(message, "topic", ""),
                    getattr(message, "partition", ""),
                    getattr(message, "offset", ""),
                )
            return True
        except Exception as exc:
            archived_path = self._archive_failed_message(message=message, event_id=event_id, error=exc)
            logger.error(
                "Failed to process AI code event from Kafka event_id=%s topic=%s partition=%s offset=%s error=%s archived_path=%s",
                event_id,
                getattr(message, "topic", ""),
                getattr(message, "partition", ""),
                getattr(message, "offset", ""),
                exc,
                archived_path,
                exc_info=True,
            )
            return True

    def _run(self) -> None:
        """持续轮询 Kafka，并在成功后按消息粒度提交 offset。"""
        if not self._settings.enabled:
            logger.info("Kafka AI code event consumer is disabled")
            return

        bootstrap_servers = _normalize_bootstrap_servers(self._settings.bootstrap_servers)
        if not bootstrap_servers:
            logger.warning("Kafka AI code event consumer skipped because bootstrap_servers is empty")
            return

        try:
            consumer, topic_partition_cls, offset_and_metadata_cls = self._create_consumer(
                bootstrap_servers
            )
        except KafkaRuntimeError:
            logger.warning("Kafka library unavailable, AI code event consumer not started", exc_info=True)
            return
        except Exception:
            logger.exception("Failed to start AI code event Kafka consumer")
            return

        self._consumer = consumer
        logger.info("AI code event Kafka consumer started topic=%s", self._settings.topic_ai_code_events)
        try:
            while not self._stop_event.is_set():
                polled = consumer.poll(timeout_ms=1000, max_records=10)
                for topic_partition, messages in polled.items():
                    for message in messages:
                        if self._stop_event.is_set():
                            break
                        if self.process_message(message):
                            self._commit_message(
                                consumer,
                                topic_partition_cls,
                                offset_and_metadata_cls,
                                message,
                            )
                            continue
        finally:
            logger.info("AI code event Kafka consumer stopped")

    def _create_consumer(self, bootstrap_servers: list[str]) -> tuple[Any, type[Any], type[Any]]:
        """创建底层 KafkaConsumer。"""
        if self._consumer_factory is not None:
            consumer = self._consumer_factory(
                bootstrap_servers=bootstrap_servers,
                topic=self._settings.topic_ai_code_events,
                group_id=self._settings.consumer_group,
                value_deserializer=_json_deserializer,
                enable_auto_commit=False,
                auto_offset_reset="earliest",
            )
            return consumer, _SimpleTopicPartition, _SimpleOffsetAndMetadata

        _, KafkaConsumer, TopicPartition, OffsetAndMetadata = _load_kafka_classes()
        consumer = KafkaConsumer(
            self._settings.topic_ai_code_events,
            bootstrap_servers=bootstrap_servers,
            group_id=self._settings.consumer_group,
            value_deserializer=_json_deserializer,
            enable_auto_commit=False,
            auto_offset_reset="earliest",
        )
        return consumer, TopicPartition, OffsetAndMetadata

    def _commit_message(
        self,
        consumer: Any,
        topic_partition_cls: type[Any],
        offset_and_metadata_cls: type[Any],
        message: Any,
    ) -> None:
        """按单条消息提交 offset，避免跨失败消息一起确认。"""
        partition = topic_partition_cls(message.topic, message.partition)
        metadata = _build_offset_and_metadata(offset_and_metadata_cls, message.offset + 1)
        consumer.commit({partition: metadata})

    def _extract_message_value(self, message: Any) -> dict[str, Any]:
        """兼容 bytes 和对象两种消息值表示。"""
        value = getattr(message, "value", None)
        if isinstance(value, dict):
            return value
        if isinstance(value, bytes):
            return _json_deserializer(value)
        raise ValueError("message value is invalid")

    def _extract_event_id(self, message: Any) -> str:
        """尽量从消息体中提取 event_id，便于日志定位。"""
        try:
            value = self._extract_message_value(message)
        except Exception:
            return ""
        event_id = value.get("event_id")
        return str(event_id) if event_id else ""

    def _archive_failed_message(self, *, message: Any, event_id: str, error: Exception) -> str:
        """将处理失败的消息按天写入目录，避免单条坏消息反复阻塞消费。"""
        archive_dir = self._build_failed_messages_dir()
        archive_dir.mkdir(parents=True, exist_ok=True)

        now = datetime.now()
        day_dir = archive_dir / now.strftime("%Y-%m-%d")
        day_dir.mkdir(parents=True, exist_ok=True)
        file_path = day_dir / (
            f"failed_{now.strftime('%Y%m%d_%H%M%S_%f')}"
            f"_{self._sanitize_file_component(event_id or 'unknown')}.json"
        )

        with file_path.open("w", encoding="utf-8") as handle:
            json.dump(
                {
                    "archived_at": now.isoformat(),
                    "event_id": event_id,
                    "error": str(error),
                    "message": {
                        "topic": getattr(message, "topic", ""),
                        "partition": getattr(message, "partition", ""),
                        "offset": getattr(message, "offset", ""),
                        "key": self._normalize_message_key(getattr(message, "key", None)),
                        "value": self._serialize_message_value(getattr(message, "value", None)),
                    },
                },
                handle,
                ensure_ascii=False,
                indent=2,
            )
        return str(file_path)

    def _build_failed_messages_dir(self) -> Path:
        """解析失败消息落盘目录，支持相对路径自动落到项目根目录。"""
        configured_dir = Path(self._settings.failed_messages_dir)
        if configured_dir.is_absolute():
            return configured_dir
        project_root = Path(__file__).resolve().parents[3]
        return project_root / configured_dir

    def _normalize_message_key(self, value: Any) -> Any:
        """将 Kafka key 转成可 JSON 序列化的结构。"""
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return value

    def _serialize_message_value(self, value: Any) -> Any:
        """将 Kafka value 转成适合落盘的 JSON 值。"""
        if isinstance(value, bytes):
            try:
                return _json_deserializer(value)
            except Exception:
                return value.decode("utf-8", errors="replace")
        if isinstance(value, dict):
            return value
        return repr(value)

    def _sanitize_file_component(self, value: str) -> str:
        """清理文件名片段，避免 event_id 中的非法字符影响落盘。"""
        sanitized = "".join(char if char.isalnum() or char in {"-", "_"} else "_" for char in value)
        return sanitized[:80] or "unknown"


class _SimpleTopicPartition:
    """测试环境使用的轻量 TopicPartition 替身。"""

    def __init__(self, topic: str, partition: int) -> None:
        """记录 topic 与 partition。"""
        self.topic = topic
        self.partition = partition

    def __hash__(self) -> int:
        """支持作为字典键提交 offset。"""
        return hash((self.topic, self.partition))

    def __eq__(self, other: object) -> bool:
        """按 topic 与 partition 比较是否相等。"""
        if not isinstance(other, _SimpleTopicPartition):
            return False
        return (self.topic, self.partition) == (other.topic, other.partition)


class _SimpleOffsetAndMetadata:
    """测试环境使用的轻量 OffsetAndMetadata 替身。"""

    def __init__(self, offset: int, metadata: Any) -> None:
        """记录提交 offset。"""
        self.offset = offset
        self.metadata = metadata


_producer_instance: AICodeEventKafkaProducer | None = None
_runtime_lock = threading.Lock()


def get_ai_code_event_producer() -> AICodeEventKafkaProducer:
    """返回全局 AI 代码事件 Kafka 生产者实例。"""
    global _producer_instance
    with _runtime_lock:
        if _producer_instance is None:
            settings = get_settings()
            kafka_settings = settings.kafka
            if kafka_settings is None:
                raise KafkaRuntimeError("kafka config is missing")
            _producer_instance = AICodeEventKafkaProducer(kafka_settings)
        return _producer_instance


def close_ai_code_event_producer() -> None:
    """关闭全局 AI 代码事件 Kafka 生产者实例。"""
    global _producer_instance
    with _runtime_lock:
        if _producer_instance is None:
            return
        _producer_instance.close()
        _producer_instance = None


def build_ai_code_event_consumer_runner() -> AICodeEventKafkaConsumerRunner | None:
    """根据配置创建 AI 代码事件消费者运行器。"""
    settings = get_settings()
    if settings.kafka is None or not settings.kafka.enabled:
        return None
    return AICodeEventKafkaConsumerRunner(settings.kafka)
