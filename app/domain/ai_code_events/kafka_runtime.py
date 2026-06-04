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
from app.core.jsonl_archive import append_daily_jsonl_record
from app.domain.ai_code_events.line_extractor import extract_added_lines
from app.domain.ai_code_events.parser import AICodeEventParser
from app.domain.ai_code_events.storage import AICodeEventStorage
from app.domain.commit_ingest import ingest_commit_events
from app.domain.commit_ingest.service import CommitDiffPayload, CommitEventPayload
from app.domain.processor.filters import filter_lines, is_file_excluded

logger = logging.getLogger(__name__)

AI_CODE_EVENT = "ai.code"
GIT_COMMIT_EVENT = "git.commit"


class KafkaRuntimeError(RuntimeError):
    """表示 Kafka 运行时不可用。"""


def _extract_file_extension(file_path: str) -> str | None:
    """提取文件扩展名，供 Kafka 消费阶段执行文件过滤。"""
    if "." not in file_path:
        return None
    return "." + file_path.rsplit(".", maxsplit=1)[-1].lower()


def _apply_ai_content_filters(parsed: Any) -> None:
    """在 Kafka 消费阶段执行文件过滤和注释过滤。"""
    ext = _extract_file_extension(parsed.file_path)
    if is_file_excluded(ext):
        parsed.mark_discarded("Business-discarded: excluded file extension")
        return

    filtered_lines = filter_lines(ext, extract_added_lines(parsed.raw_added_content))
    parsed.diff_content = "\n".join(filtered_lines)
    if not parsed.diff_content:
        parsed.mark_discarded("Business-discarded: no effective added lines after filtering")


def _load_kafka_classes() -> tuple[type[Any], type[Any], type[Any], type[Any]]:
    """延迟导入 Kafka 客户端类型，避免测试环境强依赖。"""
    try:
        from kafka import KafkaConsumer, KafkaProducer, TopicPartition
        from kafka.structs import OffsetAndMetadata
    except ImportError as exc:
        raise KafkaRuntimeError(
            "kafka-python is not installed, shared code event async ingest is unavailable"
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
        return offset_and_metadata_cls(offset, None, -1)
    except TypeError:
        return offset_and_metadata_cls(offset, None)


def _encode_message_key(key: str | dict[str, Any] | bytes | None) -> bytes | None:
    """将业务 key 转换为 Kafka 可接受的 bytes。"""
    if key is None:
        return None
    if isinstance(key, bytes):
        return key
    if isinstance(key, dict):
        return json.dumps(key, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return str(key).encode("utf-8")


class AICodeEventKafkaProducer:
    """负责将共享代码事件投递到 Kafka。"""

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

    def publish_event(
        self,
        *,
        event: str,
        body: dict[str, Any],
        key: str | dict[str, Any] | bytes | None = None,
    ) -> None:
        """将单条共享代码事件写入 Kafka 并等待 broker 确认。"""
        if not self._settings.enabled:
            raise KafkaRuntimeError("kafka is disabled")

        bootstrap_servers = _normalize_bootstrap_servers(self._settings.bootstrap_servers)
        if not bootstrap_servers:
            raise KafkaRuntimeError("kafka bootstrap_servers is not configured")

        producer = self._get_or_create_producer(bootstrap_servers)
        future = producer.send(
            self._settings.topic_code_events,
            key=_encode_message_key(key),
            value={"event": event, "body": body},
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
                    acks=1,
                    retries=5,
                    retry_backoff_ms=100,
                    max_request_size=10 * 1024 * 1024,
                )
                return self._producer

            KafkaProducer, _, _, _ = _load_kafka_classes()
            self._producer = KafkaProducer(
                bootstrap_servers=bootstrap_servers,
                value_serializer=_json_serializer,
                acks=1,
                retries=5,
                retry_backoff_ms=100,
                max_request_size=10 * 1024 * 1024,
            )
            return self._producer


class AICodeEventKafkaConsumerRunner:
    """在后台线程中消费共享代码事件并分发到对应入库流程。"""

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
        self._threads: list[threading.Thread] = []
        self._consumers: list[Any] = []
        self._consumer_lock = threading.Lock()

    def start(self) -> None:
        """启动后台消费线程。"""
        if any(thread.is_alive() for thread in self._threads):
            return
        self._stop_event.clear()
        self._threads = []
        for consumer_index in range(self._settings.consumer_count):
            thread = threading.Thread(
                target=self._run,
                args=(consumer_index,),
                name=f"shared-code-event-kafka-consumer-{consumer_index + 1}",
                daemon=True,
            )
            self._threads.append(thread)
            thread.start()

    def stop(self) -> None:
        """停止后台消费线程并关闭底层消费者。"""
        self._stop_event.set()
        with self._consumer_lock:
            consumers = list(self._consumers)
        for consumer in consumers:
            try:
                consumer.wakeup()
            except Exception:
                logger.debug("Kafka consumer wakeup failed during shutdown", exc_info=True)
            try:
                consumer.close()
            except Exception:
                logger.warning("Failed to close shared code event Kafka consumer", exc_info=True)
        for thread in self._threads:
            thread.join(timeout=5)
        self._threads = []
        with self._consumer_lock:
            self._consumers.clear()

    def process_message(self, message: Any) -> bool:
        """处理单条 Kafka 消息，成功或归档失败消息后返回 True。"""
        event_id = self._extract_event_id(message)
        try:
            envelope = self._extract_message_envelope(message)
            event = envelope["event"]
            body = envelope["body"]
            if not isinstance(body, dict):
                raise ValueError("body must be an object")

            if event == AI_CODE_EVENT:
                return self._process_ai_code_message(message=message, envelope=envelope, body=body)
            if event == GIT_COMMIT_EVENT:
                return self._process_git_commit_message(message=message, body=body)

            raise ValueError(f"unsupported event type: {event}")
        except Exception as exc:
            archived_path = self._archive_failed_message(message=message, event_id=event_id, error=exc)
            logger.error(
                "Failed to process shared code event from Kafka event_id=%s topic=%s partition=%s offset=%s error=%s archived_path=%s",
                event_id,
                getattr(message, "topic", ""),
                getattr(message, "partition", ""),
                getattr(message, "offset", ""),
                exc,
                archived_path,
                exc_info=True,
            )
            return True

    def _process_ai_code_message(
        self,
        *,
        message: Any,
        envelope: dict[str, Any],
        body: dict[str, Any],
    ) -> bool:
        """处理 AI 代码事件消息。"""
        parser = AICodeEventParser()
        parsed = parser.parse_payload(
            body,
            raw_payload=envelope,
            fallback_event_id=body.get("event_id"),
        )
        _apply_ai_content_filters(parsed)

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

    def _process_git_commit_message(self, *, message: Any, body: dict[str, Any]) -> bool:
        """处理 Git 提交事件消息。"""
        event_payload = _build_commit_event_payload(body)

        with self._session_factory() as session:
            result = ingest_commit_events(session, [event_payload])
            session.commit()

        logger.info(
            "Processed git commit event from Kafka event_id=%s topic=%s partition=%s offset=%s processed=%s duplicates=%s failed=%s",
            event_payload.event_id,
            getattr(message, "topic", ""),
            getattr(message, "partition", ""),
            getattr(message, "offset", ""),
            result.processed,
            result.duplicates,
            result.failed,
        )
        return True

    def _run(self, consumer_index: int = 0) -> None:
        """持续轮询 Kafka，并在成功后按消息粒度提交 offset。"""
        if not self._settings.enabled:
            logger.info("Shared code event Kafka consumer is disabled")
            return

        bootstrap_servers = _normalize_bootstrap_servers(self._settings.bootstrap_servers)
        if not bootstrap_servers:
            logger.warning("Shared code event Kafka consumer skipped because bootstrap_servers is empty")
            return

        try:
            consumer, topic_partition_cls, offset_and_metadata_cls = self._create_consumer(
                bootstrap_servers
            )
        except KafkaRuntimeError:
            logger.warning("Kafka library unavailable, shared code event consumer not started", exc_info=True)
            return
        except Exception:
            logger.exception("Failed to start shared code event Kafka consumer")
            return

        with self._consumer_lock:
            self._consumers.append(consumer)
        logger.info(
            "Shared code event Kafka consumer started topic=%s consumer_index=%s",
            self._settings.topic_code_events,
            consumer_index + 1,
        )
        try:
            while not self._stop_event.is_set():
                polled = consumer.poll(timeout_ms=1000, max_records=10)
                for topic_partition, messages in polled.items():
                    del topic_partition
                    for message in messages:
                        if self._stop_event.is_set():
                            break
                        if self.process_message(message):
                            try:
                                self._commit_message(
                                    consumer,
                                    topic_partition_cls,
                                    offset_and_metadata_cls,
                                    message,
                                )
                            except Exception:
                                logger.exception(
                                    "Failed to commit Kafka offset topic=%s partition=%s offset=%s consumer_index=%s",
                                    getattr(message, "topic", ""),
                                    getattr(message, "partition", ""),
                                    getattr(message, "offset", ""),
                                    consumer_index + 1,
                                )
        finally:
            with self._consumer_lock:
                if consumer in self._consumers:
                    self._consumers.remove(consumer)
            logger.info(
                "Shared code event Kafka consumer stopped topic=%s consumer_index=%s",
                self._settings.topic_code_events,
                consumer_index + 1,
            )

    def _create_consumer(self, bootstrap_servers: list[str]) -> tuple[Any, type[Any], type[Any]]:
        """创建底层 KafkaConsumer。"""
        if self._consumer_factory is not None:
            consumer = self._consumer_factory(
                bootstrap_servers=bootstrap_servers,
                topic=self._settings.topic_code_events,
                group_id=self._settings.consumer_group,
                value_deserializer=_json_deserializer,
                enable_auto_commit=False,
                auto_offset_reset="earliest",
            )
            return consumer, _SimpleTopicPartition, _SimpleOffsetAndMetadata

        _, KafkaConsumer, TopicPartition, OffsetAndMetadata = _load_kafka_classes()
        consumer = KafkaConsumer(
            self._settings.topic_code_events,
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

    def _extract_message_envelope(self, message: Any) -> dict[str, Any]:
        """解析共享事件 envelope，并兼容旧版 AI Kafka 消息格式。"""
        value = self._extract_message_value(message)
        if "event" in value and "body" in value:
            return value
        if "payload" in value:
            return {"event": AI_CODE_EVENT, "body": value["payload"]}
        raise ValueError("message envelope is invalid")

    def _extract_event_id(self, message: Any) -> str:
        """尽量从消息体中提取 event_id，便于日志定位。"""
        try:
            envelope = self._extract_message_envelope(message)
        except Exception:
            return ""

        body = envelope.get("body")
        if isinstance(body, dict):
            event_id = body.get("event_id")
            if event_id:
                return str(event_id)
        return ""

    def _archive_failed_message(self, *, message: Any, event_id: str, error: Exception) -> str:
        """将处理失败的消息按天写入目录，避免单条坏消息反复阻塞消费。"""
        archive_dir = self._build_failed_messages_dir()
        now = datetime.now()

        file_path = append_daily_jsonl_record(
            archive_dir,
            {
                "archived_at": now.isoformat(),
                "event_id": event_id,
                "error": str(error),
                "message_key": self._sanitize_file_component(event_id or "unknown"),
                "message": {
                    "topic": getattr(message, "topic", ""),
                    "partition": getattr(message, "partition", ""),
                    "offset": getattr(message, "offset", ""),
                    "key": self._normalize_message_key(getattr(message, "key", None)),
                    "value": self._serialize_message_value(getattr(message, "value", None)),
                },
            },
            now=now,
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


def _build_commit_event_payload(data: dict[str, Any]) -> CommitEventPayload:
    """将 Kafka 中的 Git 提交消息转换为领域层 payload。"""
    repo_payload = data.get("repo")
    commit_payload = data.get("commit")
    author_payload = data.get("author")
    diffs_payload = data.get("diffs")

    if not isinstance(repo_payload, dict):
        raise ValueError("repo must be an object")
    if not isinstance(commit_payload, dict):
        raise ValueError("commit must be an object")
    if not isinstance(author_payload, dict):
        raise ValueError("author must be an object")
    if not isinstance(diffs_payload, list) or not diffs_payload:
        raise ValueError("diffs must be a non-empty array")

    committed_at_value = commit_payload.get("committed_at")
    if not committed_at_value:
        raise ValueError("commit.committed_at is required")

    committed_at = datetime.fromisoformat(str(committed_at_value).replace("Z", "+00:00"))
    diffs = [
        CommitDiffPayload(
            file_path=str(item.get("file_path") or ""),
            old_path=item.get("old_path"),
            new_path=item.get("new_path"),
            diff=str(item.get("diff") or ""),
        )
        for item in diffs_payload
        if isinstance(item, dict) and item.get("file_path")
    ]
    if not diffs:
        raise ValueError("diffs must contain valid file_path values")

    event_id = str(data.get("event_id") or "").strip()
    if not event_id:
        raise ValueError("event_id is required")

    repo_key = str(repo_payload.get("key") or "").strip()
    if not repo_key:
        raise ValueError("repo.key is required")

    commit_url = str(commit_payload.get("url") or "").strip()
    if not commit_url:
        raise ValueError("commit.url is required")

    return CommitEventPayload(
        event_id=event_id,
        repo_key=repo_key,
        repo_url=repo_payload.get("url"),
        project_name=repo_payload.get("project_name"),
        commit_url=commit_url,
        message=commit_payload.get("message"),
        committed_at=committed_at,
        author_name=author_payload.get("name"),
        author_email=author_payload.get("email"),
        diffs=diffs,
    )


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
    """返回全局共享代码事件 Kafka 生产者实例。"""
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
    """关闭全局共享代码事件 Kafka 生产者实例。"""
    global _producer_instance
    with _runtime_lock:
        if _producer_instance is None:
            return
        _producer_instance.close()
        _producer_instance = None


def build_ai_code_event_consumer_runner() -> AICodeEventKafkaConsumerRunner | None:
    """根据配置创建共享代码事件消费者运行器。"""
    settings = get_settings()
    if settings.kafka is None or not settings.kafka.enabled:
        return None
    return AICodeEventKafkaConsumerRunner(settings.kafka)
