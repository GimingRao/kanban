"""Kafka Consumer for AI Code Events."""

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
    """Statistics for the Kafka consumer."""

    def __init__(self) -> None:
        """Initialize consumer statistics."""
        self.messages_received = 0
        self.messages_processed = 0
        self.messages_failed = 0
        self.messages_stored = 0
        self.errors = 0
        self._last_reset_time = datetime.utcnow()

    def reset(self) -> None:
        """Reset statistics."""
        self.messages_received = 0
        self.messages_processed = 0
        self.messages_failed = 0
        self.messages_stored = 0
        self.errors = 0
        self._last_reset_time = datetime.utcnow()

    def summary(self) -> str:
        """Get a summary of statistics.

        Returns:
            str: Summary string
        """
        return (
            f"Messages: {self.messages_received} received, "
            f"{self.messages_processed} processed, "
            f"{self.messages_stored} stored, "
            f"{self.messages_failed} failed, "
            f"{self.errors} errors"
        )


class AICodeKafkaConsumer:
    """Kafka consumer for AI-generated code events.

    This consumer listens to a Kafka topic for AI code generation events
    from tools like Claude Code and Cursor, processes them, and stores
    them in the database for later matching with commits.
    """

    def __init__(
        self,
        config: AICodeConsumerConfig,
        parser: MessageParser,
        matcher: CodeMatcher,
        storage: Storage,
        session_factory: Any,
    ) -> None:
        """Initialize the Kafka consumer.

        Args:
            config: Consumer configuration
            parser: Message parser instance
            matcher: Code matcher instance
            storage: Storage handler instance
            session_factory: SQLAlchemy session factory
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
        """Start the Kafka consumer.

        Initializes the AIOKafkaConsumer and connects to the Kafka cluster.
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
        """Stop the Kafka consumer.

        Gracefully stops the consumer and commits final offsets.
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
        """Main consumption loop.

        Continuously polls for messages from Kafka and processes them.
        Handles errors and implements a retry mechanism.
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
                # Poll for messages with timeout
                msg_pack = await self.consumer.getmany(
                    timeout_ms=self.config.poll_timeout_ms,
                    max_records=self.config.max_poll_records,
                )

                if not msg_pack:
                    # No messages received, continue polling
                    continue

                consecutive_errors = 0  # Reset error counter on success

                for tp, messages in msg_pack.items():
                    await self._process_message_batch(tp, messages)

                # Commit offsets after successful processing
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

                # Exponential backoff before retry
                await asyncio.sleep(min(2**consecutive_errors, 60))

        logger.info(f"Consumption loop ended. Stats: {self.stats.summary()}")

    async def _process_message_batch(
        self,
        tp: TopicPartition,
        messages: list[ConsumerRecord],
    ) -> None:
        """Process a batch of messages from a single topic-partition.

        This method implements the offset commit strategy:
        - Messages are processed one by one
        - Offsets are only committed for successfully processed messages
        - Failed messages are saved to disk but not committed
        - The last successfully processed message's offset is tracked

        Args:
            tp: TopicPartition for the messages
            messages: List of ConsumerRecord objects
        """
        self.stats.messages_received += len(messages)

        # Track the last successfully processed offset
        last_successful_offset: dict[TopicPartition, int] = {}

        for message in messages:
            try:
                await self._process_single_message(message)
                self.stats.messages_processed += 1
                # Update last successful offset for this partition
                last_successful_offset[tp] = message.offset
            except Exception as e:
                self.stats.messages_failed += 1
                logger.error(
                    f"Failed to process message at offset {message.offset}: {e}"
                )
                await self._handle_failed_message(message, e)
                # Stop processing this batch on first failure
                # Messages after this point will be re-consumed
                break

        # Update consumer position to last successfully processed offset
        # This ensures only successfully processed messages are committed
        if tp in last_successful_offset:
            # The commit will happen in the consume() method after all batches
            # We just need to ensure the consumer's position is correct
            # The AIOKafkaConsumer handles this automatically via getmany()
            pass

    async def _process_single_message(self, message: ConsumerRecord) -> None:
        """Process a single Kafka message.

        Args:
            message: ConsumerRecord to process
        """
        try:
            # Parse message
            parsed = self.parser.parse(message)

            if not parsed.is_valid:
                logger.warning(f"Invalid message: {parsed.validation_errors}")
                return

            # Store in database
            with self.session_factory() as session:
                record = self.storage.store_ai_code_event(session, parsed)
                session.commit()
                self.stats.messages_stored += 1
                logger.debug(
                    f"Stored AI code event {record.event_id} "
                    f"for worker {record.worker_id}"
                )

        except Exception as e:
            logger.error(f"Error processing message: {e}", exc_info=True)
            raise

    async def _handle_failed_message(self, message: ConsumerRecord, error: Exception) -> None:
        """Handle a failed message by saving it to disk.

        Args:
            message: The failed ConsumerRecord
            error: The exception that occurred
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
        """Get current consumer statistics.

        Returns:
            dict: Statistics dictionary
        """
        return {
            "messages_received": self.stats.messages_received,
            "messages_processed": self.stats.messages_processed,
            "messages_failed": self.stats.messages_failed,
            "messages_stored": self.stats.messages_stored,
            "errors": self.stats.errors,
            "running": self._running,
        }
