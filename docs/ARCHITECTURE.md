# 系统架构文档

## 目录
- [1. 项目概述](#1-项目概述)
- [2. 整体架构](#2-整体架构)
- [3. 定时任务数据流](#3-定时任务数据流)
- [4. AI代码追踪系统](#4-ai代码追踪系统)
- [5. API接口说明](#5-api接口说明)
- [6. 数据模型设计](#6-数据模型设计)
- [7. 核心模块详解](#7-核心模块详解)
- [8. 配置说明](#8-配置说明)
- [9. 初始化脚本](#9-初始化脚本)
- [10. 数据库迁移](#10-数据库迁移)
- [11. 运行指南](#11-运行指南)
- [12. 关键设计决策](#12-关键设计决策)

---

## 1. 项目概述

本项目是一个基于 **GitLab** 的代码贡献统计系统，通过定时任务从 GitLab 采集提交数据，经过清洗、过滤、聚合后存储到数据库，并提供 RESTful API 供前端查询展示。

系统新增 **AI 代码追踪** 功能，通过 Kafka 消费 AI 工具（Claude Code、Cursor）生成的代码事件，与实际提交进行行级别匹配，统计 AI 生成代码量。

### 核心功能
- **代码贡献统计**: 支持按仓库、用户、部门维度的代码统计
- **多分支支持**: 支持同一仓库多个分支的数据采集
- **AI 代码追踪**: 追踪和统计 AI 工具生成的代码量
- **部门管理**: 支持部门级联查询和部门指标统计
- **排行榜**: 支持多种排序方式和 AI 相关排序

### 技术栈
- **后端框架**: FastAPI
- **数据库**: PostgreSQL + SQLAlchemy ORM
- **数据迁移**: Alembic
- **任务调度**: APScheduler (BackgroundScheduler)
- **消息队列**: Kafka (AI 代码事件消费)
- **外部服务**: GitLab API
- **工作日计算**: chinese-calendar

---

## 2. 整体架构

### 2.1 分层架构 (DDD)

项目采用**领域驱动设计(DDD)分层架构**：

```
┌─────────────────────────────────────────────────────────────┐
│                        API Layer                            │
│                   (app/api/routes.py)                       │
│                      FastAPI 路由                            │
└────────────────────────────┬────────────────────────────────┘
                             │
┌────────────────────────────┴────────────────────────────────┐
│                      Domain Layer                           │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐  │
│  │Collector │ │Processor │ │Scheduler │ │ AICodeConsumer│  │
│  │数据收集层 │ │数据处理层 │ │任务调度层 │ │ AI代码消费层 │  │
│  └──────────┘ └──────────┘ └──────────┘ └──────────────┘  │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │AICodeMatching│  │AICodeCleanup │  │ Departments  │      │
│  │  AI代码匹配   │  │  AI代码清理   │  │  部门指标     │      │
│  └──────────────┘  └──────────────┘  └──────────────┘      │
└────────────────────────────┬────────────────────────────────┘
                             │
┌────────────────────────────┴────────────────────────────────┐
│                      Core Layer                             │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │   Models     │  │   Config     │  │  Database    │      │
│  │  数据模型     │  │  配置管理     │  │  数据库连接   │      │
│  └──────────────┘  └──────────────┘  └──────────────┘      │
└─────────────────────────────────────────────────────────────┘
                             │
┌────────────────────────────┴────────────────────────────────┐
│                   External Services                         │
│       GitLab API + Kafka + PostgreSQL                       │
└─────────────────────────────────────────────────────────────┘
```

### 2.2 目录结构

```
kanban/
├── app/
│   ├── main.py                    # FastAPI 应用入口
│   ├── api/                       # API 层
│   │   ├── dependencies.py        # 依赖注入 (数据库会话)
│   │   ├── routes.py              # API 路由定义
│   │   └── department_metrics.py  # 部门指标 API
│   ├── core/                      # 核心层
│   │   ├── config.py              # 配置管理 (YAML 配置解析)
│   │   ├── db.py                  # 数据库连接和会话工厂
│   │   └── models.py              # SQLAlchemy 数据模型
│   ├── domain/                    # 领域层
│   │   ├── collector/             # 数据收集子域
│   │   │   ├── gitlab.py          # GitLab API 客户端
│   │   │   └── service.py         # 提交数据收集服务
│   │   ├── processor/             # 数据处理子域
│   │   │   ├── filters.py         # 文件过滤规则 (注释/特定文件)
│   │   │   └── service.py         # 数据处理和聚合服务
│   │   ├── scheduler/             # 任务调度子域
│   │   │   └── service.py         # 定时任务调度服务
│   │   ├── ai_code_consumer/      # AI代码消费子域
│   │   │   ├── config.py          # Kafka消费者配置
│   │   │   ├── consumer.py        # Kafka消费者主逻辑
│   │   │   ├── parser.py          # 消息解析器
│   │   │   ├── matcher.py         # repo和worker关联匹配
│   │   │   └── storage.py         # AI记录存储
│   │   ├── ai_code_matching/      # AI代码匹配子域
│   │   │   └── matcher.py         # AI代码行级别匹配
│   │   ├── ai_code_cleanup/       # AI代码清理子域
│   │   │   ├── config.py          # 清理配置
│   │   │   ├── cleaner.py         # 过期记录清理
│   │   │   └── monitor.py         # 清理监控
│   │   └── departments/           # 部门指标子域
│   │       └── metrics_service.py # 部门指标查询服务
│   └── utils/                     # 工具模块
│       └── workdays.py            # 工作日计算工具
├── config/
│   ├── settings.yaml              # 应用配置文件 (仓库列表、调度时间等)
│   ├── repos.yaml                 # 仓库配置文件 (支持多分支)
│   └── ai_code_consumer.example.yaml  # AI消费者配置示例
├── alembic/                       # 数据库迁移
│   └── versions/
│       ├── 0001_init.py           # 初始 schema (合并迁移)
│       ├── 0002_add_ai_code_tracking.py    # AI代码追踪表
│       ├── 0003_add_ai_code_lines.py       # AI代码行表
│       └── 0004_add_job_state_branch.py    # JobState分支支持
├── scripts/
│   ├── init.py                    # 数据回填初始化脚本
│   └── run_consumer.py            # AI代码Kafka消费者启动脚本
├── tests/                         # 测试目录
├── docs/                          # 文档目录
│   └── apis/                      # API 文档
├── openspec/                      # OpenSpec 规格目录
├── alembic.ini                    # Alembic 配置
└── pyproject.toml                 # 项目依赖
```

---

## 3. 定时任务数据流

### 3.1 调度器构建流程

**入口**: [app/domain/scheduler/service.py:146](app/domain/scheduler/service.py#L146) `build_scheduler()`

```mermaid
graph TD
    A[启动应用] --> B[加载配置 settings.yaml]
    B --> C[创建 BackgroundScheduler]
    C --> D[解析调度时间 schedule_time]
    D --> E[遍历配置的仓库列表]
    E --> F[为每个仓库创建 CronJob]
    F --> G[启动调度器]
```

**关键配置**:
- 调度时间: 默认 `01:00` (凌晨1点)
- 时区: `Asia/Shanghai`
- 每个仓库独立的 Job ID: `collect_{repo_name}`

### 3.2 单次任务执行流程

**入口**: [app/domain/scheduler/service.py:111](app/domain/scheduler/service.py#L111) `_run_for_repo()`

```mermaid
sequenceDiagram
    participant Scheduler as Scheduler
    participant GitLab as GitLab API
    participant Collector as Collector
    participant Processor as Processor
    participant AIMatcher as AICodeMatcher
    participant DB as Database

    Scheduler->>GitLab: 获取 project_id
    Scheduler->>DB: 获取/创建 Repo 和 JobState
    Scheduler->>Collector: collect_commits(since, branch)
    Collector->>GitLab: list_commits()
    GitLab-->>Collector: 提交列表
    loop 遍历每个提交
        Collector->>GitLab: get_commit_diff(sha)
        GitLab-->>Collector: diff 数据
        Collector->>Collector: 过滤、计数、用户识别
        Collector->>Collector: 收集 diff 内容用于 AI 匹配
    end
    Collector-->>Scheduler: stats: list[dict]
    Scheduler->>Processor: process_commit_stats(stats)
    loop 遍历每个提交统计
        Processor->>DB: 创建 CommitStat 记录
        Processor->>AIMatcher: match_ai_code_lines(commit, user)
        AIMatcher->>DB: 查询待匹配 AI 记录
        AIMatcher->>AIMatcher: 解析 diff、标准化行内容
        AIMatcher->>AIMatcher: 行级别精确匹配
        AIMatcher->>DB: 删除已匹配行
        AIMatcher->>DB: 更新 AI 记录状态
        AIMatcher-->>Processor: ai_generated_lines
        Processor->>DB: 更新 CommitStat.ai_generated_lines
        Processor->>DB: 更新 DailyStat 聚合
    end
    Scheduler->>Scheduler: _cleanup_duplicate_commits()
    Scheduler->>DB: 更新 JobState
    Scheduler->>DB: commit
```

### 3.3 数据采集详解

**文件**: [app/domain/collector/service.py](app/domain/collector/service.py)

#### 3.3.1 数据清洗规则

| 规则 | 说明 |
|------|------|
| 跳过已存在提交 | 检查 `commit_sha` 是否已存在于数据库 |
| 跳过合并提交 | 过滤 `parent_ids.length > 1` 的提交 |
| 跳过 revert 提交 | 识别并跳过 revert 提交及其被撤销的提交 |
| 文件移动处理 | 识别同名文件的新增+删除，不计入代码变化 |
| 文件过滤 | 排除特定扩展名 (如 `.md`, `.yml`, `.json` 等) |
| 注释过滤 | 过滤 C/C++/Java/Python 等语言的注释行 |
| 空白归一化 | 空白字符变化不计入代码变化 |

#### 3.3.2 用户识别

使用 `zlib.adler32` 基于 `email` 或 `name` 生成 `gitlab_user_id`:
```python
user_key_source = email or name
gitlab_user_id = zlib.adler32(user_key_source.encode("utf-8"))
```

### 3.4 数据聚合详解

**文件**: [app/domain/processor/service.py:17](app/domain/processor/service.py#L17) `process_commit_stats()`

```mermaid
graph TD
    A[接收 stats 列表] --> B[遍历每个提交]
    B --> C[创建 CommitStat 记录]
    B --> D[计算日期 key]
    D --> E{DailyStat 是否存在?}
    E -->|是| F[从缓存获取]
    E -->|否| G[查询数据库]
    G --> H{记录存在?}
    H -->|是| I[使用现有记录]
    H -->|否| J[创建新记录]
    F --> K[累加 added/deleted/commits_count]
    I --> K
    J --> K
```

**聚合缓存**: 使用 `daily_cache: dict[tuple[int, int, date], DailyStat]` 避免重复查询

### 3.5 重复清理机制

**文件**: [app/domain/scheduler/service.py:46](app/domain/scheduler/service.py#L46) `_cleanup_duplicate_commits()`

清理仅 SHA 不同的重复提交：
- 分组条件: `repo_id`, `user_id`, `committed_at`, `additions`, `deletions`, `files_changed`, `message`
- 保留策略: 保留最小的 `id`
- 聚合修正: 同步更新 `DailyStat` 表

### 3.6 多分支支持

从配置文件 `config/repos.yaml` 支持多分支数据收集：

```yaml
repos:
  - name: "my-repo"
    web_url: "https://gitlab.com/group/my-repo"
    branches:
      - name: "main"
        enabled: true
      - name: "develop"
        enabled: true
```

每个分支独立的 JobState 记录，支持并行收集。

---

## 4. AI代码追踪系统

### 4.1 系统概述

AI代码追踪系统用于追踪和统计 AI 工具（如 Claude Code、Cursor）生成的代码量，通过 Kafka 消费 AI 代码生成事件，并与实际提交进行匹配。

### 4.2 系统架构

```mermaid
graph TB
    subgraph "AI Tools"
        A[Claude Code]
        B[Cursor]
    end

    subgraph "Kafka"
        K[AI Code Events Topic]
    end

    subgraph "AICodeConsumer"
        C1[Consumer]
        C2[MessageParser]
        C3[CodeMatcher]
        C4[Storage]
    end

    subgraph "Database"
        D1[(AICodeRecord)]
        D2[(AICodeLine)]
    end

    subgraph "AICodeMatching"
        M1[Matcher]
    end

    subgraph "CommitProcessor"
        P1[Processor]
    end

    A --> K
    B --> K
    K --> C1
    C1 --> C2
    C2 --> C3
    C3 --> C4
    C4 --> D1
    C4 --> D2

    D1 --> M1
    D2 --> M1
    M1 --> P1
    P1 --> D1

    subgraph "AICodeCleanup"
        CL1[Cleaner]
        CL2[Monitor]
    end

    D1 --> CL1
    D1 --> CL2
    CL1 --> D1
```

### 4.3 Kafka消费者数据流

**入口**: [app/domain/ai_code_consumer/consumer.py](app/domain/ai_code_consumer/consumer.py)

```mermaid
sequenceDiagram
    participant Kafka as Kafka
    participant Consumer as AICodeKafkaConsumer
    participant Parser as MessageParser
    participant Matcher as CodeMatcher
    participant Storage as Storage
    participant DB as Database

    Kafka->>Consumer: AI代码事件
    Consumer->>Parser: 解析消息
    Parser->>Parser: 验证格式、提取数据
    Parser->>Matcher: 匹配repo和worker
    Matcher->>DB: 查询repo_id和user_id
    Matcher-->>Parser: 返回关联ID
    Parser->>Storage: 存储AI记录
    Storage->>DB: 检查事件去重
    Storage->>DB: 创建AICodeRecord
    Storage->>DB: 创建AICodeLine记录
    Storage-->>Consumer: 存储成功
    Consumer->>Kafka: 提交offset
```

### 4.4 AI代码匹配流程

**文件**: [app/domain/ai_code_matching/matcher.py](app/domain/ai_code_matching/matcher.py)

```mermaid
graph TD
    A[新提交到达] --> B[获取提交diff]
    B --> C[解析新增代码行]
    C --> D[标准化行内容]
    D --> E[查询待匹配AI记录]
    E --> F[按worker_id和repo_id分组]
    F --> G[批量查询AI代码行]
    G --> H[行级别精确匹配]
    H --> I{匹配率 >= 70%?}
    I -->|是| J[标记fully_matched]
    I -->|否| K[标记partially_matched]
    J --> L[删除已匹配行]
    K --> L
    L --> M[更新CommitStat.ai_generated_lines]
    M --> N[更新DailyStat聚合]
```

### 4.5 AI代码清理机制

**文件**: [app/domain/ai_code_cleanup/cleaner.py](app/domain/ai_code_cleanup/cleaner.py)

清理过期的 AI 代码记录：

| 清理策略 | 说明 | 配置项 |
|---------|------|--------|
| 时间窗口清理 | 清理N天前的pending/partially_matched记录 | `cleanup.pending.max_age_days` |
| 完全匹配清理 | 清理N天前的fully_matched记录 | `cleanup.fully_matched.max_age_days` |
| 批量删除 | 每次清理最多删除N条记录 | `cleanup.batch_size` |

**监控指标**:
- 清理记录数
- 清理耗时
- 当前待清理记录数

---

## 5. API接口说明

### 12.1 接口列表

**路由文件**: [app/api/routes.py](app/api/routes.py), [app/api/department_metrics.py](app/api/department_metrics.py)

| 方法 | 路径 | 功能 | 位置 |
|------|------|------|------|
| GET | `/repos` | 获取所有仓库列表 | [routes.py:53](app/api/routes.py#L53) |
| GET | `/repos/{repo_id}/metrics/monthly` | 月度指标统计 | [routes.py:58](app/api/routes.py#L58) |
| GET | `/repos/{repo_id}/metrics/daily` | 日度指标统计 | [routes.py:95](app/api/routes.py#L95) |
| GET | `/repos/{repo_id}/leaderboard` | 代码贡献排行榜 | [routes.py:141](app/api/routes.py#L141) |
| GET | `/repos/{repo_id}/totals` | 总体统计 | [routes.py:234](app/api/routes.py#L234) |
| GET | `/repos/{repo_id}/users/{user_id}/commits` | 用户提交详情 | [routes.py:273](app/api/routes.py#L273) |
| PATCH | `/users/{user_id}` | 更新用户信息 | [routes.py:327](app/api/routes.py#L327) |
| GET | `/departments/{department_id}/metrics/monthly` | 部门月度指标 | [department_metrics.py:128](app/api/department_metrics.py#L128) |
| GET | `/departments/{department_id}/metrics/workdays` | 部门工作日指标 | [department_metrics.py:162](app/api/department_metrics.py#L162) |
| GET | `/departments/{department_id}/metrics/daily` | 部门日度指标 | [department_metrics.py:192](app/api/department_metrics.py#L192) |

### 12.2 全局模式

所有接口支持 `repo_id = -1` 的**全局模式**，用于跨仓库查询：

- 统计时按 `gitlab_user_id` 去重（合并跨仓库的同用户）
- 排行榜返回跨仓库的合并排名
- 用户提交详情返回来自所有仓库的提交

### 12.3 接口详解

#### 12.3.1 获取仓库列表

**请求**: `GET /repos`

**响应**:
```json
[
  {
    "id": 1,
    "name": "my-repo",
    "repo_key": "my-repo",
    "web_url": "https://gitlab.com/group/my-repo"
  }
]
```

#### 12.3.2 月度指标统计

**请求**: `GET /repos/{repo_id}/metrics/monthly?months=12&year=2025&month=1`

**参数**:
- `repo_id`: 仓库ID (-1 表示全局)
- `months`: 月份数量 (1-36，默认12)
- `year`: 锚点年份 (可选，需与 month 同时提供)
- `month`: 锚点月份 (可选，需与 year 同时提供)

**响应**:
```json
{
  "repo_id": 1,
  "months": 12,
  "series": [
    {
      "month": "2025-01",
      "total_added": 15000,
      "total_deleted": 5000,
      "net_lines": 10000,
      "commits": 120,
      "active_users": 8,
      "workdays": 22,
      "avg_per_person": 1875.0,
      "avg_per_day": 681.82
    }
  ],
  "summary": {
    "avg_per_person": 1800.0,
    "avg_per_day": 650.0
  }
}
```

#### 12.3.3 代码贡献排行榜

**请求**: `GET /repos/{repo_id}/leaderboard?period=month&months=3&limit=20&sort=net&department_id=1&ai_sort=ai_ratio`

**参数**:
- `repo_id`: 仓库ID (-1 表示全局)
- `period`: 统计周期 (仅支持 "month")
- `months`: 月份数量 (1-12，默认1)
- `limit`: 返回条数 (1-100，默认20)
- `sort`: 排序方式
  - `net`: 净增代码量 (默认)
  - `added`: 新增代码量
  - `commits`: 提交次数
  - `per_workday`: 每工作日新增代码量
  - `ai_ratio`: AI生成代码比例
  - `ai_generated`: AI生成代码量
- `department_id`: 部门ID过滤 (可选，支持级联子部门)
- `year`: 锚点年份 (可选)
- `month`: 锚点月份 (可选)

**响应**:
```json
{
  "repo_id": 1,
  "period": "month",
  "months": 3,
  "sort": "net",
  "department_id": 1,
  "workdays": 66,
  "items": [
    {
      "rank": 1,
      "user_id": 123,
      "name": "张三",
      "username": "zhangsan",
      "commits": 45,
      "lines_added": 8000,
      "lines_removed": 2000,
      "ai_generated_lines": 4000,
      "net_lines": 6000,
      "workdays": 66,
      "added_per_workday": 121.21,
      "removed_per_workday": 30.3,
      "ai_ratio": 50.0
    }
  ]
}
```

#### 12.3.4 总体统计

**请求**: `GET /repos/{repo_id}/totals?period=month&months=6`

**响应**:
```json
{
  "repo_id": 1,
  "period": "month",
  "months": 6,
  "total_added": 50000,
  "total_deleted": 15000,
  "net_lines": 35000,
  "commits": 500,
  "active_users": 15
}
```

#### 12.3.5 用户提交详情

**请求**: `GET /repos/{repo_id}/users/{user_id}/commits?year=2025&month=1&page=1&page_size=20`

**参数**:
- `repo_id`: 仓库ID (-1 表示全局，此时 user_id 为 gitlab_user_id)
- `user_id`: 用户ID
- `year`: 年份 (必需)
- `month`: 月份 (必需)
- `page`: 页码 (默认1)
- `page_size`: 每页条数 (1-100，默认20)

**响应**:
```json
{
  "repo_id": 1,
  "user_id": 123,
  "year": 2025,
  "month": 1,
  "page": 1,
  "page_size": 20,
  "total": 45,
  "total_pages": 3,
  "items": [
    {
      "id": 1001,
      "commit_sha": "abc123...",
      "committed_at": "2025-01-15T10:30:00Z",
      "additions": 150,
      "deletions": 50,
      "ai_generated_lines": 75,
      "files_changed": 3,
      "message": "feat: add new feature"
    }
  ]
}
```

#### 12.3.6 日度指标统计

**请求**: `GET /repos/{repo_id}/metrics/daily?year=2025&month=1`

**参数**:
- `repo_id`: 仓库ID (-1 表示全局)
- `year`: 年份 (必需)
- `month`: 月份 (必需)

**响应**:
```json
{
  "repo_id": 1,
  "year": 2025,
  "month": 1,
  "metrics": [
    {
      "day": "2025-01-15",
      "total_added": 5000,
      "total_deleted": 2000,
      "net_lines": 3000,
      "commits": 15,
      "active_users": 5,
      "ai_generated_lines": 1500
    }
  ],
  "summary": {
    "total_added": 100000,
    "total_deleted": 40000,
    "net_lines": 60000,
    "commits": 300,
    "workdays": 22,
    "added_per_day": 4545.45,
    "ai_generated_lines": 30000,
    "ai_ratio": 30.0
  }
}
```

#### 12.3.7 用户信息更新

**请求**: `PATCH /users/{user_id}`

**参数**:
- `user_id`: 用户ID (必需)
- `department_id`: 部门ID (可选)
- `worker_id`: AI工具用户ID (可选)

**请求体**:
```json
{
  "department_id": 5,
  "worker_id": "user@example.com"
}
```

**响应**:
```json
{
  "id": 123,
  "gitlab_user_id": 1234567890,
  "username": "zhangsan",
  "name": "张三",
  "email": "zhangsan@example.com",
  "department_id": 5,
  "worker_id": "user@example.com"
}
```

#### 12.3.8 部门月度指标

**请求**: `GET /departments/{department_id}/metrics/monthly?start_year=2025&start_month=1&end_year=2025&end_month=3`

**参数**:
- `department_id`: 部门ID (-1 表示未分配部门)
- `start_year`: 起始年份 (必需)
- `start_month`: 起始月份 (1-12，必需)
- `end_year`: 结束年份 (必需)
- `end_month`: 结束月份 (1-12，必需)

**响应**:
```json
{
  "department_id": 1,
  "department_name": "研发部",
  "period": {
    "start": "2025-01",
    "end": "2025-03"
  },
  "monthly_data": [
    {
      "year": 2025,
      "month": 1,
      "total_added": 15000,
      "total_deleted": 5000,
      "net_lines": 10000,
      "commits": 120,
      "active_users": 8,
      "workdays": 22,
      "avg_per_person": 1875.0,
      "avg_per_person_deleted": 625.0
    }
  ],
  "summary": {
    "total_added": 45000,
    "total_deleted": 15000,
    "avg_per_person": 1800.0,
    "avg_per_person_deleted": 600.0
  }
}
```

#### 12.3.9 部门工作日指标

**请求**: `GET /departments/{department_id}/metrics/workdays?start_year=2025&start_month=1&end_year=2025&end_month=3`

**参数**: 同部门月度指标

**响应**:
```json
{
  "department_id": 1,
  "department_name": "研发部",
  "period": {
    "start": "2025-01",
    "end": "2025-03"
  },
  "total_added": 45000,
  "total_deleted": 15000,
  "total_users": 10,
  "total_workdays": 66,
  "added_per_user_per_workday": 68.18,
  "deleted_per_user_per_workday": 22.73
}
```

#### 12.3.10 部门日度指标

**请求**: `GET /departments/{department_id}/metrics/daily?year=2025&month=1`

**参数**:
- `department_id`: 部门ID (-1 表示未分配部门)
- `year`: 年份 (默认当前年份)
- `month`: 月份 (默认当前月份)

**响应**:
```json
{
  "department_id": 1,
  "department_name": "研发部",
  "year": 2025,
  "month": 1,
  "total_added": 15000,
  "total_deleted": 5000,
  "workdays": 22,
  "added_per_day": 681.82,
  "deleted_per_day": 227.27
}
```

---

## 6. 数据模型设计

### 12.1 ER 图

```mermaid
erDiagram
    Department ||--o{ Department : "parent (self)"
    Department ||--o{ User : has
    Repo ||--o{ CommitStat : has
    Repo ||--o{ DailyStat : has
    Repo ||--o{ JobState : has
    Repo ||--o{ AICodeRecord : receives
    User ||--o{ CommitStat : makes
    User ||--o{ DailyStat : aggregates
    User ||--o{ AICodeRecord : creates
    AICodeRecord ||--o{ AICodeLine : contains

    Department {
        int id PK
        string name
        int parent_id FK
        string path
    }

    Repo {
        int id PK
        string repo_key UK
        string name
        string web_url
        datetime created_at
    }

    User {
        int id PK
        bigint gitlab_user_id UK
        string username
        string name
        string email
        int department_id FK
        string worker_id UK
    }

    CommitStat {
        int id PK
        int repo_id FK
        int user_id FK
        string commit_sha UK
        datetime committed_at
        int additions
        int deletions
        int files_changed
        int ai_generated_lines
        text message
    }

    DailyStat {
        int id PK
        int repo_id FK
        int user_id FK
        date day
        int added
        int deleted
        int commits_count
    }

    JobState {
        int id PK
        int repo_id FK
        string branch
        string last_commit_sha
        datetime last_commit_time
        datetime updated_at
    }

    AICodeRecord {
        int id PK
        string event_id UK
        string worker_id
        string ai_tool
        datetime timestamp
        int repo_id FK
        int user_id FK
        string file_path
        text diff_content
        int lines_added_total
        string status
        datetime created_at
        datetime updated_at
    }

    AICodeLine {
        int id PK
        int record_id FK
        int line_number
        text line_content
        text line_content_normalized
    }
```

### 12.2 表结构说明

#### 12.2.1 departments (部门表)

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| id | Integer | PK | 主键 |
| name | String(255) | NOT NULL | 部门名称 |
| parent_id | Integer | FK | 父部门ID (自关联) |
| path | String(512) | NOT NULL | 部门路径 (用于级联查询) |

**索引**:
- `ix_departments_path`: (path)
- `ix_departments_parent_id`: (parent_id)

#### 12.2.2 repos (仓库表)

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| id | Integer | PK | 主键 |
| repo_key | String(255) | UK, NOT NULL | 仓库唯一标识 |
| name | String(255) | NOT NULL | 仓库名称 |
| web_url | String(512) | | GitLab 仓库 URL |
| created_at | DateTime | NOT NULL | 创建时间 |

#### 12.2.3 users (用户表)

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| id | Integer | PK | 主键 |
| gitlab_user_id | BigInteger | UK, NOT NULL | GitLab 用户 ID (哈希生成) |
| username | String(255) | NOT NULL | 用户名 |
| name | String(255) | | 真实姓名 |
| email | String(255) | | 邮箱 |
| department_id | Integer | FK | 关联部门 |
| worker_id | String(255) | UK | AI工具用户ID |

**索引**:
- `ix_users_gitlab_id`: (gitlab_user_id)
- `ix_users_department_id`: (department_id)

#### 12.2.4 commit_stats (提交统计表)

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| id | Integer | PK | 主键 |
| repo_id | Integer | FK, NOT NULL | 关联仓库 |
| user_id | Integer | FK, NOT NULL | 关联用户 |
| commit_sha | String(64) | UK, NOT NULL | 提交 SHA |
| committed_at | DateTime | NOT NULL | 提交时间 |
| additions | Integer | NOT NULL, DEFAULT 0 | 新增行数 |
| deletions | Integer | NOT NULL, DEFAULT 0 | 删除行数 |
| files_changed | Integer | NOT NULL, DEFAULT 0 | 变更文件数 |
| ai_generated_lines | Integer | NOT NULL, DEFAULT 0 | AI生成行数 |
| message | Text | | 提交消息 |

**索引**:
- `ix_commit_stats_repo_user_time`: (repo_id, user_id, committed_at)

#### 12.2.5 daily_stats (日统计聚合表)

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| id | Integer | PK | 主键 |
| repo_id | Integer | FK, NOT NULL | 关联仓库 |
| user_id | Integer | FK, NOT NULL | 关联用户 |
| day | Date | NOT NULL | 统计日期 |
| added | Integer | NOT NULL, DEFAULT 0 | 当日新增行数 |
| deleted | Integer | NOT NULL, DEFAULT 0 | 当日删除行数 |
| commits_count | Integer | NOT NULL, DEFAULT 0 | 当日提交次数 |

**唯一约束**:
- `uq_daily_repo_user_day`: (repo_id, user_id, day)

**索引**:
- `ix_daily_stats_repo_user_day`: (repo_id, user_id, day)

#### 12.2.6 job_state (任务状态表)

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| id | Integer | PK | 主键 |
| repo_id | Integer | FK, NOT NULL | 关联仓库 |
| branch | String(255) | NOT NULL | 分支名称 |
| last_commit_sha | String(64) | | 最后处理的提交 SHA |
| last_commit_time | DateTime | | 最后处理的提交时间 |
| updated_at | DateTime | NOT NULL | 更新时间 |

**唯一约束**:
- `uq_job_state_repo_branch`: (repo_id, branch)

**索引**:
- `ix_job_state_repo_branch`: (repo_id, branch)

#### 12.2.7 ai_code_records (AI代码记录表)

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| id | Integer | PK | 主键 |
| event_id | String(64) | UK, NOT NULL | 事件唯一ID |
| worker_id | String(255) | NOT NULL | AI工具用户ID |
| ai_tool | String(50) | NOT NULL | AI工具类型 (claude-code, cursor) |
| timestamp | DateTime | NOT NULL | 事件时间戳 |
| repo_id | Integer | FK | 关联仓库 |
| user_id | Integer | FK | 关联用户 |
| file_path | String(512) | NOT NULL | 文件路径 |
| diff_content | Text | NOT NULL | Diff内容 |
| lines_added_total | Integer | DEFAULT 0 | 新增行数 |
| status | String(20) | DEFAULT 'pending' | 匹配状态 |
| created_at | DateTime | NOT NULL | 创建时间 |
| updated_at | DateTime | NOT NULL | 更新时间 |

**索引**:
- `ix_ai_code_records_event_id`: (event_id)
- `ix_ai_code_records_worker_id`: (worker_id)
- `ix_ai_code_records_timestamp`: (timestamp)
- `ix_ai_code_records_repo_id`: (repo_id)
- `ix_ai_code_records_user_id`: (user_id)

#### 12.2.8 ai_code_lines (AI代码行表)

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| id | Integer | PK | 主键 |
| record_id | Integer | FK, NOT NULL | 关联AI代码记录 |
| line_number | Integer | NOT NULL | 行号 |
| line_content | Text | NOT NULL | 原始行内容 |
| line_content_normalized | Text | NOT NULL | 标准化行内容 |

**索引**:
- `ix_ai_code_lines_record_line`: (record_id, line_number)
- `ix_ai_code_lines_normalized`: (line_content_normalized)

---

## 7. 核心模块详解

### 12.1 Collector (数据收集层)

**文件**: [app/domain/collector/](app/domain/collector/)

#### 12.1.1 GitLabClient

**文件**: [app/domain/collector/gitlab.py](app/domain/collector/gitlab.py)

封装 GitLab API 调用：
- `get_project_id(web_url)`: 从仓库 URL 获取项目 ID
- `list_commits(project_id, since, ref_name)`: 获取提交列表
- `get_commit_diff(project_id, sha)`: 获取提交的 diff 信息

#### 12.1.2 collect_commits()

**文件**: [app/domain/collector/service.py:116](app/domain/collector/service.py#L116)

**流程**:
1. 过滤 revert 提交
2. 遍历提交，获取 diff
3. 识别文件移动场景
4. 应用文件过滤规则
5. 计算有效代码行变化
6. 识别或创建用户记录

### 12.2 Processor (数据处理层)

**文件**: [app/domain/processor/](app/domain/processor/)

#### 12.2.1 过滤器

**文件**: [app/domain/processor/filters.py](app/domain/processor/filters.py)

**功能**:
- `is_file_excluded(ext)`: 判断文件扩展名是否应被排除
- `filter_lines(ext, lines)`: 过滤注释行

**排除的文件类型**:
- 配置文件: `.yml`, `.yaml`, `.json`, `.toml`, `.ini`, `.xml`
- 文档文件: `.md`, `.txt`, `.rst`, `.adoc`
- 资源文件: `.csv`, `.xlsx`, `.png`, `.jpg`, `.svg`, `.ico`

**注释过滤语言**:
- C/C++: `//`, `/* */`
- Java: `//`, `/* */`
- Python: `#`
- Shell/Bash: `#`
- SQL: `--`, `/* */`
- HTML: `<!-- -->`

#### 12.2.2 process_commit_stats()

**文件**: [app/domain/processor/service.py:17](app/domain/processor/service.py#L17)

**功能**:
1. 创建 `CommitStat` 记录
2. 更新 `DailyStat` 聚合数据
3. 使用缓存优化性能

#### 12.2.3 查询服务

**文件**: [app/domain/processor/service.py](app/domain/processor/service.py)

| 函数 | 功能 | 位置 |
|------|------|------|
| `list_repos()` | 获取仓库列表 | [service.py:133](app/domain/processor/service.py#L133) |
| `get_repo_totals()` | 获取总体统计 | [service.py:148](app/domain/processor/service.py#L148) |
| `get_repo_leaderboard()` | 获取排行榜 | [service.py:199](app/domain/processor/service.py#L199) |
| `get_repo_monthly_metrics()` | 获取月度指标 | [service.py:308](app/domain/processor/service.py#L308) |
| `get_repo_user_commits()` | 获取用户提交 | [service.py:416](app/domain/processor/service.py#L416) |

### 12.3 Scheduler (任务调度层)

**文件**: [app/domain/scheduler/service.py](app/domain/scheduler/service.py)

#### 12.3.1 核心函数

| 函数 | 功能 | 位置 |
|------|------|------|
| `build_scheduler()` | 构建并返回调度器 | [service.py:146](app/domain/scheduler/service.py#L146) |
| `_run_for_repo()` | 执行单个仓库的采集任务 | [service.py:111](app/domain/scheduler/service.py#L111) |
| `_cleanup_duplicate_commits()` | 清理重复提交 | [service.py:46](app/domain/scheduler/service.py#L46) |
| `_get_or_create_repo_and_state()` | 获取或创建仓库和状态 | [service.py:20](app/domain/scheduler/service.py#L20) |

### 12.4 AICodeConsumer (AI代码消费层)

**文件**: [app/domain/ai_code_consumer/](app/domain/ai_code_consumer/)

#### 12.4.1 AICodeKafkaConsumer

**文件**: [app/domain/ai_code_consumer/consumer.py](app/domain/ai_code_consumer/consumer.py)

Kafka 消费者主循环：
- 消费 AI 代码生成事件
- 调用解析器处理消息
- 提交 offset 确保数据一致性

#### 12.4.2 MessageParser

**文件**: [app/domain/ai_code_consumer/parser.py](app/domain/ai_code_consumer/parser.py)

消息解析器：
- 验证消息格式
- 提取 AI 工具类型、worker_id、文件路径等信息
- 解析 diff 内容

#### 12.4.3 CodeMatcher

**文件**: [app/domain/ai_code_consumer/matcher.py](app/domain/ai_code_consumer/matcher.py)

代码匹配器：
- 匹配 repo_name 和 worker_id
- 查询对应的 repo_id 和 user_id

#### 12.4.4 Storage

**文件**: [app/domain/ai_code_consumer/storage.py](app/domain/ai_code_consumer/storage.py)

AI 记录存储：
- 事件去重检查
- 创建 AICodeRecord 和 AICodeLine 记录
- 持久化失败消息用于故障恢复

### 12.5 AICodeMatching (AI代码匹配层)

**文件**: [app/domain/ai_code_matching/](app/domain/ai_code_matching/)

#### 12.5.1 Matcher

**文件**: [app/domain/ai_code_matching/matcher.py](app/domain/ai_code_matching/matcher.py)

AI 代码行级别匹配：
- 批量匹配按 (worker_id, repo_id) 分组
- 解析 commit diff 提取新增代码行
- 行内容标准化（tab 转空格、去行尾空白）
- 行级别精确匹配逻辑
- 批量删除已匹配行
- 更新 AI 记录状态（70% 阈值判定）

### 12.6 AICodeCleanup (AI代码清理层)

**文件**: [app/domain/ai_code_cleanup/](app/domain/ai_code_cleanup/)

#### 12.6.1 Cleaner

**文件**: [app/domain/ai_code_cleanup/cleaner.py](app/domain/ai_code_cleanup/cleaner.py)

过期记录清理：
- 按时间窗口清理 pending/partially_matched 记录
- 清理 fully_matched 记录
- 批量删除优化性能

#### 12.6.2 Monitor

**文件**: [app/domain/ai_code_cleanup/monitor.py](app/domain/ai_code_cleanup/monitor.py)

清理监控：
- 监控清理记录数
- 监控清理耗时
- 统计待清理记录数

### 12.7 Departments (部门指标层)

**文件**: [app/domain/departments/](app/domain/departments/)

#### 12.7.1 MetricsService

**文件**: [app/domain/departments/metrics_service.py](app/domain/departments/metrics_service.py)

部门指标查询服务：
- `get_department_monthly_metrics()`: 获取部门月度指标
- `get_department_workday_metrics()`: 获取部门工作日指标
- `get_department_daily_metrics()`: 获取部门日度指标
- 支持级联子部门查询

### 12.8 Utils (工具模块)

#### 12.8.1 workdays.py

**文件**: [app/utils/workdays.py](app/utils/workdays.py)

使用 `chinese-calendar` 计算中国工作日：
- `count_workdays(year, month)`: 计算指定月份的工作日数量
- 排除周末和法定节假日

---

## 8. 配置说明

### 12.1 配置文件结构

**文件**: `config/settings.yaml`

```yaml
app:
  name: "Kanban Metrics"
  schedule_time: "01:00"      # 定时任务执行时间
  timezone: "Asia/Shanghai"   # 时区

gitlab:
  base_url: "https://gitlab.com"
  token: "${GITLAB_TOKEN}"    # 环境变量引用

# 多分支仓库配置
repos:
  - name: "my-repo"
    web_url: "https://gitlab.com/group/my-repo"
    branches:
      - name: "main"
        enabled: true
      - name: "develop"
        enabled: true

# AI代码清理配置
cleanup:
  pending:
    max_age_days: 30          # pending记录保留天数
  partially_matched:
    max_age_days: 90          # partially_matched记录保留天数
  fully_matched:
    max_age_days: 180         # fully_matched记录保留天数
  batch_size: 1000            # 批量删除大小
```

**AI消费者配置**: `config/ai_code_consumer.yaml`

```yaml
kafka:
  bootstrap_servers: "localhost:9092"
  group_id: "ai-code-consumer"
  topic: "ai-code-events"
  auto_offset_reset: "earliest"

matching:
  repo_name_mappings:         # 仓库名称映射
    "my-repo": "my-group/my-repo"
  worker_id_mappings:         # worker_id映射
    "user@example.com": "zhangsan"

storage:
  failed_message_path: "data/failed_messages.jsonl"
  max_failed_messages: 10000
```

### 12.2 环境变量

创建 `.env` 文件：

```bash
GITLAB_TOKEN=your_gitlab_token
DATABASE_URL=postgresql://user:password@localhost/kanban
```

---

## 9. 初始化脚本

### 12.1 scripts/init.py

**用途**: 数据回填，用于首次启动或历史数据补充

**执行**:
```bash
python -m scripts.init
```

**流程**:
1. 加载配置
2. 遍历所有仓库
3. 调用 `_run_for_repo()` 执行完整数据采集
4. 使用 `DEFAULT_SINCE = 2025-01-01` 作为起始时间

---

## 10. 数据库迁移

### 12.1 初始化

```bash
# 创建迁移
alembic revision --autogenerate -m "init"

# 执行迁移
alembic upgrade head
```

### 12.2 迁移文件

**文件**: [alembic/versions/0001_init.py](alembic/versions/0001_init.py)

创建所有数据表和索引。

---

## 11. 运行指南

### 12.1 安装依赖

```bash
pip install -r requirements.txt
```

### 12.2 数据库迁移

```bash
alembic upgrade head
```

### 12.3 启动 API 服务

```bash
uvicorn app.main:app --host localhost --port 8000
```

### 12.4 数据回填 (首次使用)

```bash
python -m scripts.init
```

### 12.5 启动 AI 代码 Kafka 消费者

```bash
# 配置 AI 消费者
cp config/ai_code_consumer.example.yaml config/ai_code_consumer.yaml
# 编辑配置文件

# 启动消费者
python scripts/run_consumer.py
```

---

## 12. 关键设计决策

### 12.1 为什么使用 gitlab_user_id 哈希？

GitLab API 返回的用户信息在不同仓库间可能不一致。使用 `email` 或 `name` 的哈希值作为 `gitlab_user_id` 可以：
1. 确保同一用户在不同仓库中的 ID 一致
2. 支持全局模式下的用户聚合
3. 避免依赖 GitLab 内部 user_id (可能不可用)

### 12.2 为什么需要 DailyStat 表？

1. **查询性能**: 月度/年度统计直接聚合 DailyStat，避免扫描大量 CommitStat
2. **数据一致性**: 每日聚合结果预计算，确保多次查询结果一致
3. **存储优化**: CommitStat 用于明细查询，DailyStat 用于汇总统计

### 12.3 为什么要清理重复提交？

由于 GitLab API 的特性或数据采集重试，可能产生相同提交的不同 SHA 记录。清理机制确保：
1. 统计数据准确
2. 避免重复计算代码行数
3. 保持数据一致性

### 12.4 为什么需要 AI 代码追踪系统？

AI 工具（如 Claude Code、Cursor）生成的代码需要单独追踪和统计，原因包括：
1. **区分 AI 和人工代码**: 了解团队中 AI 辅助编程的使用情况
2. **代码质量分析**: AI 生成代码的质量和维护性评估
3. **成本效益分析**: 评估 AI 工具的投资回报率
4. **合规性要求**: 某些项目需要明确标注 AI 生成内容

### 12.5 AI 代码匹配为什么使用行级别匹配？

行级别精确匹配可以：
1. **准确性高**: 精确匹配每行代码，避免误匹配
2. **支持部分匹配**: 即使只有部分代码来自 AI，也能准确统计
3. **标准化处理**: 通过空白归一化处理格式差异
4. **唯一匹配**: 删除已匹配行，确保每行只匹配一次

### 12.6 为什么用户不再关联特定仓库？

将用户与仓库解耦（移除 `repo_id` 外键）可以：
1. **支持跨仓库统计**: 同一用户可在多个仓库贡献代码
2. **简化用户管理**: 用户信息统一管理，不需要为每个仓库创建用户
3. **部门管理**: 用户可以归属于部门，支持部门级统计
4. **AI 工具关联**: 通过 `worker_id` 关联 AI 工具用户
