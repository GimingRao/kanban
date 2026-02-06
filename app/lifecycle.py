# app/lifecycle.py
"""应用生命周期管理模块。

此模块提供了 FastAPI 应用的生命周期管理功能，
负责在应用启动和关闭时执行必要的初始化和清理操作。
"""

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI
import logging

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.domain.ai_code_consumer.config import AICodeConsumerConfig
from app.domain.ai_code_consumer.consumer import AICodeKafkaConsumer
from app.domain.ai_code_consumer.matcher import CodeMatcher
from app.domain.ai_code_consumer.parser import MessageParser
from app.domain.ai_code_consumer.storage import Storage
from app.domain.scheduler.service import build_scheduler

# 配置模块级别的 logger
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """管理应用的生命周期，负责启动和停止后台服务。

    这是一个异步上下文管理器，在 FastAPI 应用启动和关闭时
    执行相应的初始化和清理操作。

    Args:
        app: FastAPI 应用实例

    Yields:
        None: 应用运行期间的控制权

    启动阶段:
        - 初始化并启动调度器
        - 初始化并启动 Kafka 消费者

    关闭阶段:
        - 优雅关闭 Kafka 消费者
        - 优雅关闭调度器
    """
    scheduler: BackgroundScheduler | None = None
    consumer: AICodeKafkaConsumer | None = None
    consumer_task: asyncio.Task[None] | None = None

    # 启动阶段
    try:
        # 启动调度器
        logger.info("正在启动调度器...")
        scheduler = build_scheduler()
        scheduler.start()
        logger.info("调度器启动成功")

        # 启动 Kafka 消费者
        logger.info("正在启动 Kafka 消费者...")
        settings = get_settings()

        if not settings.ai_code_consumer:
            raise ValueError("ai_code_consumer 配置缺失，请检查配置文件")

        consumer_config = AICodeConsumerConfig.from_pydantic_settings(
            settings.ai_code_consumer
        )
        parser = MessageParser()
        matcher = CodeMatcher()
        storage = Storage()
        session_factory = get_session_factory()

        consumer = AICodeKafkaConsumer(
            config=consumer_config,
            parser=parser,
            matcher=matcher,
            storage=storage,
            session_factory=session_factory,
        )
        await consumer.start()
        consumer_task = asyncio.create_task(consumer.consume())
        logger.info("Kafka 消费者启动成功")

    except OSError as e:
        logger.error(f"服务启动失败 (系统错误): {e}")
        raise
    except ValueError as e:
        logger.error(f"服务启动失败 (配置错误): {e}")
        raise
    except Exception as e:
        logger.error(f"服务启动失败 (未知错误): {e}")
        raise

    yield

    # 关闭阶段
    # 关闭 Kafka 消费者
    if consumer:
        logger.info("正在停止 Kafka 消费者...")
        try:
            await consumer.stop()
            logger.info("Kafka 消费者已停止")
        except Exception as e:
            logger.error(f"Kafka 消费者停止时出错: {e}")

    # 等待消费任务完成
    if consumer_task:
        try:
            await asyncio.wait_for(consumer_task, timeout=5.0)
            logger.info("Kafka 消费者后台任务已完成")
        except asyncio.TimeoutError:
            logger.warning("Kafka 消费者后台任务等待超时")
        except Exception as e:
            logger.error(f"等待 Kafka 消费者后台任务时出错: {e}")

    # 关闭调度器
    if scheduler:
        logger.info("正在关闭调度器...")
        try:
            scheduler.shutdown(wait=True)
            logger.info("调度器已关闭")
        except Exception as e:
            logger.error(f"调度器关闭时出错: {e}")
