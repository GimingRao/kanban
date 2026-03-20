from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI

from app.domain.ai_code_events import (
    build_ai_code_event_consumer_runner,
    close_ai_code_event_producer,
)
from app.domain.scheduler.service import build_scheduler

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """管理应用生命周期，并统一管理调度器与 Kafka 消费线程。"""
    _ = app
    scheduler: BackgroundScheduler | None = None
    ai_code_event_consumer = None

    try:
        logger.info("正在启动调度器")
        scheduler = build_scheduler()
        scheduler.start()
        logger.info("调度器启动成功")

        ai_code_event_consumer = build_ai_code_event_consumer_runner()
        if ai_code_event_consumer is not None:
            ai_code_event_consumer.start()
            logger.info("AI 代码事件 Kafka 消费线程已启动")
        else:
            logger.info("AI 代码事件 Kafka 消费线程未启用")
    except Exception as exc:
        logger.error("服务启动失败: %s", exc, exc_info=True)
        raise

    yield

    if ai_code_event_consumer is not None:
        logger.info("正在关闭 AI 代码事件 Kafka 消费线程")
        ai_code_event_consumer.stop()
        logger.info("AI 代码事件 Kafka 消费线程已关闭")

    close_ai_code_event_producer()

    if scheduler is not None:
        logger.info("正在关闭调度器")
        try:
            scheduler.shutdown(wait=True)
            logger.info("调度器已关闭")
        except Exception as exc:
            logger.error("调度器关闭时出错: %s", exc, exc_info=True)
