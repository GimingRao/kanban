from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.department_metrics import router as department_metrics_router
from app.api.routes import router as metrics_router
from app.api.webhooks import router as webhook_router
from app.lifecycle import lifespan

app = FastAPI(
    title="Kanban Metrics API",
    description="""
    ## Overview

    用于采集 GitLab 提交数据、过滤无效变更，并按工作日口径提供月度日均指标的 FastAPI 服务。

    ## Features

    - **Code Metrics**: Track additions, commits, and files changed
    - **AI Code Tracking**: Automatically detect and track AI-generated code
    - **Leaderboard**: User rankings with AI code statistics
    - **Department Management**: Organize users by departments
    - **Daily/Monthly Aggregation**: Time-based metrics aggregation

    ## AI Metrics Fields

    All metrics endpoints include AI code tracking:

    - `ai_generated_lines`: Number of AI-generated code lines
    - `ai_generated_ratio`: Ratio of AI-generated lines (0.0-1.0)
    - `human_generated_lines`: Number of human-written code lines
    - `ai_ratio`: Alias for ai_generated_ratio (in commit details)

    ## Documentation

    See [docs/apis/metrics.md](../../docs/apis/metrics.md) for detailed API documentation.
    """,
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 开发环境允许所有来源
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(metrics_router)
app.include_router(department_metrics_router)
app.include_router(webhook_router)
