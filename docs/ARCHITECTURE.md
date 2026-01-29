# 系统架构文档

## 目录
- [1. 项目概述](#1-项目概述)
- [2. 整体架构](#2-整体架构)
- [3. 定时任务数据流](#3-定时任务数据流)
- [4. API接口说明](#4-api接口说明)
- [5. 数据模型设计](#5-数据模型设计)
- [6. 核心模块详解](#6-核心模块详解)

---

## 1. 项目概述

本项目是一个基于 **GitLab** 的代码贡献统计系统，通过定时任务从 GitLab 采集提交数据，经过清洗、过滤、聚合后存储到数据库，并提供 RESTful API 供前端查询展示。

### 技术栈
- **后端框架**: FastAPI
- **数据库**: PostgreSQL + SQLAlchemy ORM
- **数据迁移**: Alembic
- **任务调度**: APScheduler (BackgroundScheduler)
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
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │  Collector   │  │  Processor   │  │  Scheduler   │      │
│  │  数据收集层   │  │  数据处理层   │  │  任务调度层   │      │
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
│              GitLab API + PostgreSQL                        │
└─────────────────────────────────────────────────────────────┘
```

### 2.2 目录结构

```
kanban/
├── app/
│   ├── main.py                    # FastAPI 应用入口
│   ├── api/                       # API 层
│   │   ├── dependencies.py        # 依赖注入 (数据库会话)
│   │   └── routes.py              # API 路由定义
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
│   │   └── scheduler/             # 任务调度子域
│   │       └── service.py         # 定时任务调度服务
│   └── utils/                     # 工具模块
│       └── workdays.py            # 工作日计算工具
├── config/
│   └── settings.yaml              # 应用配置文件 (仓库列表、调度时间等)
├── alembic/                       # 数据库迁移
│   └── versions/
│       └── 0001_init.py           # 初始化迁移脚本
├── scripts/
│   └── init.py                    # 数据回填初始化脚本
├── tests/                         # 测试目录
├── alembic.ini                    # Alembic 配置
└── requirements.txt               # 项目依赖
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
    end
    Collector-->>Scheduler: stats: list[dict]
    Scheduler->>Processor: process_commit_stats(stats)
    Processor->>DB: 创建 CommitStat 记录
    Processor->>DB: 更新 DailyStat 聚合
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

---

## 4. API接口说明

### 4.1 接口列表

**路由文件**: [app/api/routes.py](app/api/routes.py)

| 方法 | 路径 | 功能 | 位置 |
|------|------|------|------|
| GET | `/repos` | 获取所有仓库列表 | [routes.py:53](app/api/routes.py#L53) |
| GET | `/repos/{repo_id}/metrics/monthly` | 月度指标统计 | [routes.py:58](app/api/routes.py#L58) |
| GET | `/repos/{repo_id}/leaderboard` | 代码贡献排行榜 | [routes.py:77](app/api/routes.py#L77) |
| GET | `/repos/{repo_id}/totals` | 总体统计 | [routes.py:107](app/api/routes.py#L107) |
| GET | `/repos/{repo_id}/users/{user_id}/commits` | 用户提交详情 | [routes.py:123](app/api/routes.py#L123) |

### 4.2 全局模式

所有接口支持 `repo_id = -1` 的**全局模式**，用于跨仓库查询：

- 统计时按 `gitlab_user_id` 去重（合并跨仓库的同用户）
- 排行榜返回跨仓库的合并排名
- 用户提交详情返回来自所有仓库的提交

### 4.3 接口详解

#### 4.3.1 获取仓库列表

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

#### 4.3.2 月度指标统计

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

#### 4.3.3 代码贡献排行榜

**请求**: `GET /repos/{repo_id}/leaderboard?period=month&months=3&limit=20&sort=net`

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
- `year`: 锚点年份 (可选)
- `month`: 锚点月份 (可选)

**响应**:
```json
{
  "repo_id": 1,
  "period": "month",
  "months": 3,
  "sort": "net",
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
      "net_lines": 6000,
      "workdays": 66,
      "added_per_workday": 121.21,
      "removed_per_workday": 30.3
    }
  ]
}
```

#### 4.3.4 总体统计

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

#### 4.3.5 用户提交详情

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
      "files_changed": 3,
      "message": "feat: add new feature"
    }
  ]
}
```

---

## 5. 数据模型设计

### 5.1 ER 图

```mermaid
erDiagram
    Repo ||--o{ User : has
    Repo ||--o{ CommitStat : has
    Repo ||--o{ DailyStat : has
    Repo ||--|| JobState : has
    User ||--o{ CommitStat : makes
    User ||--o{ DailyStat : aggregates

    Repo {
        int id PK
        string repo_key UK
        string name
        string web_url
        datetime created_at
    }

    User {
        int id PK
        int repo_id FK
        bigint gitlab_user_id
        string username
        string name
        string email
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
        int repo_id FK,UK
        string last_commit_sha
        datetime last_commit_time
        datetime updated_at
    }
```

### 5.2 表结构说明

#### 5.2.1 repos (仓库表)

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| id | Integer | PK | 主键 |
| repo_key | String(255) | UK, NOT NULL | 仓库唯一标识 |
| name | String(255) | NOT NULL | 仓库名称 |
| web_url | String(512) | | GitLab 仓库 URL |
| created_at | DateTime | NOT NULL | 创建时间 |

#### 5.2.2 users (用户表)

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| id | Integer | PK | 主键 |
| repo_id | Integer | FK, NOT NULL | 关联仓库 |
| gitlab_user_id | BigInteger | NOT NULL | GitLab 用户 ID (哈希生成) |
| username | String(255) | NOT NULL | 用户名 |
| name | String(255) | | 真实姓名 |
| email | String(255) | | 邮箱 |

**索引**:
- `ix_users_repo_gitlab`: (repo_id, gitlab_user_id)

#### 5.2.3 commit_stats (提交统计表)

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
| message | Text | | 提交消息 |

**索引**:
- `ix_commit_stats_repo_user_time`: (repo_id, user_id, committed_at)

#### 5.2.4 daily_stats (日统计聚合表)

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

#### 5.2.5 job_state (任务状态表)

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| id | Integer | PK | 主键 |
| repo_id | Integer | FK, UK, NOT NULL | 关联仓库 (唯一) |
| last_commit_sha | String(64) | | 最后处理的提交 SHA |
| last_commit_time | DateTime | | 最后处理的提交时间 |
| updated_at | DateTime | NOT NULL | 更新时间 |

---

## 6. 核心模块详解

### 6.1 Collector (数据收集层)

**文件**: [app/domain/collector/](app/domain/collector/)

#### 6.1.1 GitLabClient

**文件**: [app/domain/collector/gitlab.py](app/domain/collector/gitlab.py)

封装 GitLab API 调用：
- `get_project_id(web_url)`: 从仓库 URL 获取项目 ID
- `list_commits(project_id, since, ref_name)`: 获取提交列表
- `get_commit_diff(project_id, sha)`: 获取提交的 diff 信息

#### 6.1.2 collect_commits()

**文件**: [app/domain/collector/service.py:116](app/domain/collector/service.py#L116)

**流程**:
1. 过滤 revert 提交
2. 遍历提交，获取 diff
3. 识别文件移动场景
4. 应用文件过滤规则
5. 计算有效代码行变化
6. 识别或创建用户记录

### 6.2 Processor (数据处理层)

**文件**: [app/domain/processor/](app/domain/processor/)

#### 6.2.1 过滤器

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

#### 6.2.2 process_commit_stats()

**文件**: [app/domain/processor/service.py:17](app/domain/processor/service.py#L17)

**功能**:
1. 创建 `CommitStat` 记录
2. 更新 `DailyStat` 聚合数据
3. 使用缓存优化性能

#### 6.2.3 查询服务

**文件**: [app/domain/processor/service.py](app/domain/processor/service.py)

| 函数 | 功能 | 位置 |
|------|------|------|
| `list_repos()` | 获取仓库列表 | [service.py:133](app/domain/processor/service.py#L133) |
| `get_repo_totals()` | 获取总体统计 | [service.py:148](app/domain/processor/service.py#L148) |
| `get_repo_leaderboard()` | 获取排行榜 | [service.py:199](app/domain/processor/service.py#L199) |
| `get_repo_monthly_metrics()` | 获取月度指标 | [service.py:308](app/domain/processor/service.py#L308) |
| `get_repo_user_commits()` | 获取用户提交 | [service.py:416](app/domain/processor/service.py#L416) |

### 6.3 Scheduler (任务调度层)

**文件**: [app/domain/scheduler/service.py](app/domain/scheduler/service.py)

#### 6.3.1 核心函数

| 函数 | 功能 | 位置 |
|------|------|------|
| `build_scheduler()` | 构建并返回调度器 | [service.py:146](app/domain/scheduler/service.py#L146) |
| `_run_for_repo()` | 执行单个仓库的采集任务 | [service.py:111](app/domain/scheduler/service.py#L111) |
| `_cleanup_duplicate_commits()` | 清理重复提交 | [service.py:46](app/domain/scheduler/service.py#L46) |
| `_get_or_create_repo_and_state()` | 获取或创建仓库和状态 | [service.py:20](app/domain/scheduler/service.py#L20) |

### 6.4 Utils (工具模块)

#### 6.4.1 workdays.py

**文件**: [app/utils/workdays.py](app/utils/workdays.py)

使用 `chinese-calendar` 计算中国工作日：
- `count_workdays(year, month)`: 计算指定月份的工作日数量
- 排除周末和法定节假日

---

## 7. 配置说明

### 7.1 配置文件结构

**文件**: `config/settings.yaml`

```yaml
app:
  name: "Kanban Metrics"
  schedule_time: "01:00"      # 定时任务执行时间
  timezone: "Asia/Shanghai"   # 时区

gitlab:
  base_url: "https://gitlab.com"
  token: "${GITLAB_TOKEN}"    # 环境变量引用

repos:
  - name: "my-repo"
    web_url: "https://gitlab.com/group/my-repo"
    branch: "main"
```

### 7.2 环境变量

创建 `.env` 文件：

```bash
GITLAB_TOKEN=your_gitlab_token
DATABASE_URL=postgresql://user:password@localhost/kanban
```

---

## 8. 初始化脚本

### 8.1 scripts/init.py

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

## 9. 数据库迁移

### 9.1 初始化

```bash
# 创建迁移
alembic revision --autogenerate -m "init"

# 执行迁移
alembic upgrade head
```

### 9.2 迁移文件

**文件**: [alembic/versions/0001_init.py](alembic/versions/0001_init.py)

创建所有数据表和索引。

---

## 10. 运行指南

### 10.1 安装依赖

```bash
pip install -r requirements.txt
```

### 10.2 数据库迁移

```bash
alembic upgrade head
```

### 10.3 启动 API 服务

```bash
uvicorn app.main:app --host localhost --port 8000
```

### 10.4 数据回填 (首次使用)

```bash
python -m scripts.init
```

---

## 11. 关键设计决策

### 11.1 为什么使用 gitlab_user_id 哈希？

GitLab API 返回的用户信息在不同仓库间可能不一致。使用 `email` 或 `name` 的哈希值作为 `gitlab_user_id` 可以：
1. 确保同一用户在不同仓库中的 ID 一致
2. 支持全局模式下的用户聚合
3. 避免依赖 GitLab 内部 user_id (可能不可用)

### 11.2 为什么需要 DailyStat 表？

1. **查询性能**: 月度/年度统计直接聚合 DailyStat，避免扫描大量 CommitStat
2. **数据一致性**: 每日聚合结果预计算，确保多次查询结果一致
3. **存储优化**: CommitStat 用于明细查询，DailyStat 用于汇总统计

### 11.3 为什么要清理重复提交？

由于 GitLab API 的特性或数据采集重试，可能产生相同提交的不同 SHA 记录。清理机制确保：
1. 统计数据准确
2. 避免重复计算代码行数
3. 保持数据一致性
