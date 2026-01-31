#!/usr/bin/env python3
"""CLI script to run the AI Code Kafka Consumer."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

# Add project root to path for imports
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.domain.ai_code_consumer.config import AICodeConsumerConfig
from app.domain.ai_code_consumer.consumer import AICodeKafkaConsumer
from app.domain.ai_code_consumer.matcher import CodeMatcher
from app.domain.ai_code_consumer.parser import MessageParser
from app.domain.ai_code_consumer.storage import Storage


def setup_logging(level: str = "INFO") -> None:
    """Setup logging configuration.

    Args:
        level: Logging level (DEBUG, INFO, WARNING, ERROR)
    """
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments.

    Returns:
        argparse.Namespace: Parsed arguments
    """
    parser = argparse.ArgumentParser(
        description="AI Code Kafka Consumer - Track AI-generated code events",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        "-c", "--config",
        type=str,
        default="config/settings.yaml",
        help="Path to configuration file (default: config/settings.yaml)",
    )

    parser.add_argument(
        "-b", "--brokers",
        type=str,
        help="Kafka broker addresses (overrides config file)",
    )

    parser.add_argument(
        "-t", "--topic",
        type=str,
        help="Kafka topic to consume from (overrides config file)",
    )

    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose output (DEBUG level)",
    )

    return parser.parse_args()


async def main() -> int:
    """Main entry point for the consumer.

    Returns:
        int: Exit code (0 for success, non-zero for error)
    """
    args = parse_args()
    setup_logging("DEBUG" if args.verbose else "INFO")
    logger = logging.getLogger(__name__)

    try:
        # Load settings
        logger.info(f"Loading configuration from {args.config}")
        settings = get_settings(args.config)

        if not settings.ai_code_consumer:
            logger.error(
                "AI code consumer configuration not found in settings file. "
                "Please add 'ai_code_consumer' section to your config."
            )
            return 1

        # Create consumer config (allow CLI overrides)
        if args.brokers:
            settings.ai_code_consumer.kafka_brokers = args.brokers
        if args.topic:
            settings.ai_code_consumer.kafka_topic = args.topic

        consumer_config = AICodeConsumerConfig.from_pydantic_settings(
            settings.ai_code_consumer
        )

        logger.info(f"Kafka brokers: {consumer_config.kafka_brokers}")
        logger.info(f"Kafka topic: {consumer_config.kafka_topic}")
        logger.info(f"Consumer group: {consumer_config.consumer_group}")

        # Ensure failed messages directory exists
        consumer_config.ensure_failed_messages_dir()
        logger.info(f"Failed messages directory: {consumer_config.failed_messages_path}")

        # Create session factory
        session_factory = get_session_factory(settings.database.dsn)

        # Initialize components
        parser = MessageParser()
        matcher = CodeMatcher()
        storage = Storage()

        # Create and start consumer
        consumer = AICodeKafkaConsumer(
            config=consumer_config,
            parser=parser,
            matcher=matcher,
            storage=storage,
            session_factory=session_factory,
        )

        # Start consumer
        await consumer.start()

        # Run consumption loop
        try:
            await consumer.consume()
        except KeyboardInterrupt:
            logger.info("Received interrupt signal, shutting down...")
        finally:
            await consumer.stop()

        # Print final statistics
        stats = consumer.get_stats()
        parser_stats = parser.get_stats()
        storage_stats = storage.get_stats()

        logger.info("=== Final Statistics ===")
        logger.info(f"Consumer: {stats}")
        logger.info(f"Parser: {parser_stats}")
        logger.info(f"Storage: {storage_stats}")

        return 0

    except ValueError as e:
        logger.error(f"Configuration error: {e}")
        return 1
    except Exception as e:
        logger.error(f"Unexpected error: {e}", exc_info=True)
        return 1


if __name__ == "__main__":
    try:
        exit_code = asyncio.run(main())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\nShutdown complete")
        sys.exit(0)
