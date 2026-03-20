from __future__ import annotations

from fastapi.middleware.cors import CORSMiddleware

from app.api import create_app
from app.lifecycle import lifespan

app = create_app(
    require_auth=True,
    app_kwargs={
        "title": "Kanban Metrics API",
        "description": """
        ## Overview

        用于接收标准化 Commit 事件、AI 代码事件，并提供统计查询能力的 FastAPI 服务。
        ## API Modules

        ### Leaderboards
        部门和个人 AI 代码占比排行榜
        ### Metrics
        部门和仓库代码占比趋势
        ### Commits
        提交明细查询与批量导入
        ### AI Code Events
        AI 代码事件 HTTP 入库接口
        """,
        "version": "1.0.0",
        "docs_url": "/docs",
        "redoc_url": "/redoc",
        "lifespan": lifespan,
    },
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
