# 系统架构（当前版本）

本文档描述当前代码实现与接口职责，统计口径为 **add-only**，即只统计新增代码行与提交次数。

## 1. 目标与边界

- 数据采集入口：GitLab Push Webhook、HTTP AI 代码事件入库接口
- 统计口径：只统计新增代码，不统计删除代码与净增
- 主要聚合：
  - 提交明细：`commit_stats`
  - 日聚合：`daily_stats`
- AI 扩展：
  - 通过 HTTP 接口接收 AI 代码事件
  - 在提交入库后进行 AI 行匹配并回写

## 2. 分层结构

```text
app/
├── api/          # FastAPI 路由层
├── domain/       # 业务域服务（collector / processor / ai_code_events / scheduler 等）
├── core/         # 配置、数据库、ORM 模型
└── utils/        # 工具函数
```

依赖方向：`api -> domain -> core`，`utils` 可被多层复用。

## 3. 运行时入口

主入口：`app/main.py`

- 挂载路由：
  - `app/api/routes.py`
  - `app/api/department_metrics.py`
  - `app/api/commit_ingest.py`
  - `app/api/ai_code_events.py`
- `lifespan` 中仅启动：
  - `build_scheduler()`，当前只注册 AI cleanup job

## 4. 核心数据流

### 4.1 Webhook 提交流程

```text
GitLab Push Hook
  -> Git Webhook Gateway
  -> 标准化 commit 事件
  -> 主系统 commit ingest API
  -> collect_commits_by_shas
  -> process_commit_stats
  -> 更新 JobState
```

### 4.2 AI 代码事件入库流程

```text
AI Event Producer
  -> POST /api/v1/ai-code-events
  -> AICodeEventParser
  -> AICodeEventStorage
  -> ai_code_records / ai_code_lines
```

### 4.3 统计入库

`app/domain/processor/service.py`

- 写入 `CommitStat`
- 累加 `DailyStat.added` 与 `DailyStat.commits_count`
- 对新提交触发 AI 匹配并回写 `ai_generated_lines`

## 5. 关键表

- `repos`：仓库元数据
- `users`：用户与部门关系
- `departments`：部门树
- `job_state`：分支游标状态
- `ai_code_records` / `ai_code_lines`：AI 代码事件与行级数据
- `commit_stats`：提交统计
- `daily_stats`：日聚合统计

## 6. 调度与回补

- `build_scheduler()` 当前只注册 AI cleanup 任务
- `scripts/init.py` 支持基于时间窗口做提交回补

## 7. 统计口径说明

当前版本所有统计均为 **add-only**：

- 不返回 `deletions`、`net_lines`、`lines_removed` 等删除类指标
- 核心指标包括 `additions`、`commits_count`、AI 相关比例与行数
