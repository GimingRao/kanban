from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI

from app.domain.scheduler.service import build_scheduler

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """管理应用生命周期，仅负责调度器的启动与关闭。"""
    _ = app
    scheduler: BackgroundScheduler | None = None

    try:
        logger.info("正在启动调度器")
        scheduler = build_scheduler()
        scheduler.start()
        logger.info("调度器启动成功")
    except Exception as exc:
        logger.error("服务启动失败: %s", exc, exc_info=True)
        raise

    yield

    if scheduler is not None:
        logger.info("正在关闭调度器")
        try:
            scheduler.shutdown(wait=True)
            logger.info("调度器已关闭")
        except Exception as exc:
            logger.error("调度器关闭时出错: %s", exc, exc_info=True)
