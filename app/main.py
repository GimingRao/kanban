from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.ai_code_events import router as ai_code_events_router
from app.api.commit_ingest import router as commit_ingest_router
from app.api.commits import router as commits_router
from app.api.department_metrics import router as department_metrics_router
from app.api.leaderboards import router as leaderboards_router
from app.api.mcp import router as mcp_router
from app.api.mcpcatalog import router as mcpcatalog_router
from app.api.metrics import router as metrics_router
from app.api.routes import router as routes_router
from app.api.skills import router as skills_router
from app.lifecycle import lifespan

app = FastAPI(
    title="Kanban Metrics API",
    description="""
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
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(routes_router)
app.include_router(ai_code_events_router)
app.include_router(commit_ingest_router)
app.include_router(metrics_router)
app.include_router(department_metrics_router)
app.include_router(leaderboards_router)
app.include_router(commits_router)
app.include_router(skills_router, prefix="/api/v1")
app.include_router(mcpcatalog_router, prefix="/api/v1")
app.include_router(mcp_router, prefix="/api/v1", tags=["mcp"])
