from __future__ import annotations

from fastapi.middleware.cors import CORSMiddleware

from app.api import create_app
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.lifecycle import lifespan

setting = get_settings()
setup_logging(setting.logging)

app = create_app(
    require_auth=True,
    app_kwargs={
        "title": "Kanban Metrics API",
        "description": """
        ## Overview

        用于接收 AI 代码事件、消费共享代码事件 Topic，并提供统计查询能力的 FastAPI 服务。

        ## API Modules

        ### Leaderboards
        部门和个人 AI 代码占比排行榜

        ### Metrics
        部门和仓库代码占比趋势

        ### Commits
        提交明细查询与 exists 去重查询

        ### AI Code Events
        AI 代码事件 HTTP 入队接口
        """,
        "version": "1.0.0",
        "root_path": setting.app.root_path,
        "docs_url": "/docs",
        "redoc_url": "/redoc",
        "lifespan": lifespan,
    },
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://192.168.2.121:3000",
        "http://192.168.2.121:13136",
        "https://aihub.ronds.com",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
