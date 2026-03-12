from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.ai_code_events import router as ai_code_events_router
from app.api.commits import router as commits_router
from app.api.department_metrics import router as department_metrics_router
from app.api.leaderboards import router as leaderboards_router
from app.api.mcp import router as mcp_router
from app.api.mcpcatalog import router as mcpcatalog_router
from app.api.metrics import router as metrics_router
from app.api.routes import router as routes_router
from app.api.skills import router as skills_router
from app.api.webhooks import router as webhook_router
from app.lifecycle import lifespan

app = FastAPI(
    title="Kanban Metrics API",
    description="""
    ## Overview

    用于采集 GitLab 提交数据、过滤无效变更，并按工作日口径提供月度日均指标的 FastAPI 服务。

    ## API Modules

    ### Leaderboards (排行榜)
    部门和个人 AI 代码占比排行榜
    - 部门排行榜：按部门聚合的 AI 代码占比排名
    - 个人排行榜：按个人统计的 AI 代码占比排名

    ### Metrics (指标)
    部门和仓库代码占比趋势
    - 部门指标：部门级别的代码统计和趋势分析
    - 仓库指标：仓库级别的代码统计和趋势分析

    ### Commits (提交)
    提交明细查询
    - 提交列表：支持多维度过滤的提交记录查询
    - 提交详情：单个提交的完整信息和 AI 代码分析

    ### MCP (Model Context Protocol)
    MCP 服务管理
    - 服务列表：获取和筛选 MCP 服务
    - 服务管理：创建、更新、删除 MCP 服务
    - 配置管理：管理 MCP 服务的配置项

    ### Skills (技能管理)
    技能和用户技能管理
    - 技能列表：获取和管理技能目录
    - 用户技能：管理用户的技能熟练度和工作年限
    - 技能统计：查看技能使用统计

    ### MCP Catalog (MCP目录)
    MCP工具/服务器目录管理
    - MCP目录：浏览和发现可用的MCP工具
    - MCP管理：创建、更新、删除MCP目录条目
    - 关联技能：为MCP关联相关技能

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

    详细的 API 文档请参考 [docs/apis/](../../docs/apis/) 目录：
    - [repos.md](../../docs/apis/repos.md) - 仓库相关 API
    - [departments.md](../../docs/apis/departments.md) - 部门相关 API
    - [users.md](../../docs/apis/users.md) - 用户相关 API
    - [commits.md](../../docs/apis/commits.md) - 提交明细 API
    - [leaderboards.md](../../docs/apis/leaderboards.md) - 排行榜 API
    - [webhooks.md](../../docs/apis/webhooks.md) - Webhook API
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
app.include_router(routes_router)
app.include_router(ai_code_events_router)
app.include_router(metrics_router)
app.include_router(department_metrics_router)
app.include_router(webhook_router)
app.include_router(leaderboards_router)
app.include_router(commits_router)
app.include_router(skills_router, prefix="/api/v1")
app.include_router(mcpcatalog_router, prefix="/api/v1")
app.include_router(mcp_router, prefix="/api/v1", tags=["mcp"])
