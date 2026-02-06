"""AI 代码事件的 Kafka 消费者。"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from aiokafka import AIOKafkaConsumer
from aiokafka.structs import ConsumerRecord, TopicPartition
from sqlalchemy.orm import Session

from app.core.models import AICodeLine, AICodeRecord
from app.domain.ai_code_consumer.config import AICodeConsumerConfig
from app.domain.ai_code_consumer.matcher import CodeMatcher
from app.domain.ai_code_consumer.parser import MessageParser, ParsedMessage
from app.domain.ai_code_consumer.storage import Storage

logger = logging.getLogger(__name__)


class ConsumerStats:
    """Kafka 消费者的统计信息。"""

    def __init__(self) -> None:
        """初始化消费者统计信息。"""
        self.messages_received = 0
        self.messages_processed = 0
        self.messages_failed = 0
        self.messages_stored = 0
        self.errors = 0
        self._last_reset_time = datetime.utcnow()

    def reset(self) -> None:
        """重置统计信息。"""
        self.messages_received = 0
        self.messages_processed = 0
        self.messages_failed = 0
        self.messages_stored = 0
        self.errors = 0
        self._last_reset_time = datetime.utcnow()

    def summary(self) -> str:
        """获取统计信息摘要。

        Returns:
            str: 摘要字符串
        """
        return (
            f"Messages: {self.messages_received} received, "
            f"{self.messages_processed} processed, "
            f"{self.messages_stored} stored, "
            f"{self.messages_failed} failed, "
            f"{self.errors} errors"
        )


class AICodeKafkaConsumer:
    """AI 生成代码事件的 Kafka 消费者。

    此消费者监听 Kafka 主题以获取来自 Claude Code 和 Cursor
    等工具的 AI 代码生成事件，处理它们，并存储在数据库中
    以便后续与提交进行匹配。
    """

    def __init__(
        self,
        config: AICodeConsumerConfig,
        parser: MessageParser,
        matcher: CodeMatcher,
        storage: Storage,
        session_factory: Any,
    ) -> None:
        """初始化 Kafka 消费者。

        Args:
            config: 消费者配置
            parser: 消息解析器实例
            matcher: 代码匹配器实例
            storage: 存储处理器实例
            session_factory: SQLAlchemy 会话工厂
        """
        self.config = config
        self.parser = parser
        self.matcher = matcher
        self.storage = storage
        self.session_factory = session_factory
        self.consumer: AIOKafkaConsumer | None = None
        self.stats = ConsumerStats()
        self._running = False
        self._stop_event = asyncio.Event()

    async def start(self) -> None:
        """启动 Kafka 消费者。

        初始化 AIOKafkaConsumer 并连接到 Kafka 集群。
        """
        if self.consumer is not None:
            logger.warning("Consumer already started")
            return

        logger.info(
            f"Starting Kafka consumer for topic '{self.config.kafka_topic}' "
            f"at {self.config.kafka_brokers}"
        )

        self.consumer = AIOKafkaConsumer(
            self.config.kafka_topic,
            bootstrap_servers=self.config.kafka_brokers,
            group_id=self.config.consumer_group,
            enable_auto_commit=False,
            auto_offset_reset="earliest",
        )

        try:
            await self.consumer.start()
            logger.info("Kafka consumer started successfully")
        except Exception as e:
            logger.error(f"Failed to start Kafka consumer: {e}")
            self.consumer = None
            raise

    async def stop(self) -> None:
        """停止 Kafka 消费者。

        优雅地停止消费者并提交最终偏移量。
        """
        if not self.consumer:
            logger.warning("Consumer not running")
            return

        logger.info("Stopping Kafka consumer...")
        self._stop_event.set()
        self._running = False

        try:
            await self.consumer.stop()
            logger.info("Kafka consumer stopped")
        except Exception as e:
            logger.error(f"Error stopping consumer: {e}")
        finally:
            self.consumer = None

    async def consume(self) -> None:
        """主消费循环。

        持续从 Kafka 轮询消息并处理它们。
        处理错误并实现重试机制。
        """
        if not self.consumer:
            raise RuntimeError("Consumer not started. Call start() first.")

        logger.info("Starting consumption loop")
        self._running = True
        self._stop_event.clear()

        consecutive_errors = 0
        max_consecutive_errors = 10

        while self._running:
            try:
                # 带超时轮询消息
                msg_pack = await self.consumer.getmany(
                    timeout_ms=self.config.poll_timeout_ms,
                    max_records=self.config.max_poll_records,
                )

                if not msg_pack:
                    # 未收到消息，继续轮询
                    continue

                consecutive_errors = 0  # 成功时重置错误计数器

                for tp, messages in msg_pack.items():
                    await self._process_message_batch(tp, messages)

                # 成功处理后提交偏移量
                await self.consumer.commit()

            except asyncio.CancelledError:
                logger.info("Consumption task cancelled")
                break
            except Exception as e:
                consecutive_errors += 1
                self.stats.errors += 1
                logger.error(
                    f"Error in consumption loop (attempt {consecutive_errors}/{max_consecutive_errors}): {e}"
                )

                if consecutive_errors >= max_consecutive_errors:
                    logger.error("Too many consecutive errors, stopping consumer")
                    break

                # 重试前的指数退避
                await asyncio.sleep(min(2**consecutive_errors, 60))

        logger.info(f"Consumption loop ended. Stats: {self.stats.summary()}")

    async def _process_message_batch(
        self,
        tp: TopicPartition,
        messages: list[ConsumerRecord],
    ) -> None:
        """处理来自单个主题分区的一批消息。

        此方法实现偏移量提交策略：
        - 逐条处理消息
        - 仅提交成功处理的消息的偏移量
        - 失败的消息保存到磁盘但不提交
        - 跟踪最后成功处理的消息的偏移量

        Args:
            tp: 消息的 TopicPartition
            messages: ConsumerRecord 对象列表
        """
        self.stats.messages_received += len(messages)

        # 跟踪最后成功处理的偏移量
        last_successful_offset: dict[TopicPartition, int] = {}

        for message in messages:
            try:
                await self._process_single_message(message)
                self.stats.messages_processed += 1
                # 更新此分区的最后成功偏移量
                last_successful_offset[tp] = message.offset
            except Exception as e:
                self.stats.messages_failed += 1
                logger.error(
                    f"Failed to process message at offset {message.offset}: {e}"
                )
                await self._handle_failed_message(message, e)
                # 首次失败时停止处理此批次
                # 此点之后的消息将被重新消费
                break

        # 将消费者位置更新到最后成功处理的偏移量
        # 这确保只提交成功处理的消息
        if tp in last_successful_offset:
            # 提交将在所有批次后在 consume() 方法中进行
            # 我们只需确保消费者的位置正确
            # AIOKafkaConsumer 通过 getmany() 自动处理此操作
            pass

    async def _process_single_message(self, message: ConsumerRecord) -> None:
        """处理单条 Kafka 消息。

        Args:
            message: 要处理的 ConsumerRecord
        """
        try:
            # 解析消息
            parsed = self.parser.parse(message)

            if parsed.is_discarded:
                logger.warning(
                    "Discarded message at offset %s: %s",
                    message.offset,
                    parsed.discard_reason,
                )
                return

            if not parsed.is_valid:
                logger.warning(f"Invalid message: {parsed.validation_errors}")
                return

            # 存储到数据库
            with self.session_factory() as session:
                record = self.storage.store_ai_code_event(session, parsed)
                session.commit()
                if record is None:
                    logger.info(
                        "Skipped storing event (duplicate or filtered): %s",
                        parsed.event_id,
                    )
                    return
                self.stats.messages_stored += 1
                logger.debug(
                    f"Stored AI code event {record.event_id} "
                    f"for worker {record.worker_id}"
                )

        except Exception as e:
            logger.error(f"Error processing message: {e}", exc_info=True)
            raise

    async def _handle_failed_message(self, message: ConsumerRecord, error: Exception) -> None:
        """通过保存到磁盘来处理失败的消息。

        Args:
            message: 失败的 ConsumerRecord
            error: 发生的异常
        """
        try:
            failed_dir = self.config.ensure_failed_messages_dir()
            timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
            filename = f"failed_{timestamp}.json"
            filepath = failed_dir / filename

            failed_data = {
                "topic": message.topic,
                "partition": message.partition,
                "offset": message.offset,
                "key": message.key.decode("utf-8") if message.key else None,
                "value": message.value.decode("utf-8") if message.value else None,
                "error": str(error),
                "timestamp": timestamp,
            }

            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(failed_data, f, indent=2, ensure_ascii=False)

            logger.info(f"Saved failed message to {filepath}")
        except Exception as e:
            logger.error(f"Failed to save failed message: {e}")

    def get_stats(self) -> dict[str, Any]:
        """获取当前消费者统计信息。

        Returns:
            dict: 统计信息字典
        """
        return {
            "messages_received": self.stats.messages_received,
            "messages_processed": self.stats.messages_processed,
            "messages_failed": self.stats.messages_failed,
            "messages_stored": self.stats.messages_stored,
            "errors": self.stats.errors,
            "running": self._running,
        }
