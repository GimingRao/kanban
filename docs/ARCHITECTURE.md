# 系统架构（当前版本）

本文档描述当前代码实现与接口契约，口径为 **add-only**（仅统计新增代码行与提交次数）。

## 1. 目标与边界

- 数据采集入口：GitLab Push Webhook
- 统计口径：只统计新增代码，不统计删除代码与净增
- 主要聚合：
  - 提交明细：`commit_stats`
  - 日聚合：`daily_stats`
- AI 扩展：
  - 通过 Kafka 消费 AI 代码事件
  - 在提交入库后进行 AI 行匹配并回写

---

## 2. 分层结构

```text
app/
├─ api/          # FastAPI 路由层
├─ domain/       # 业务域服务（collector/processor/webhook/scheduler/ai）
├─ core/         # 配置、数据库、ORM 模型
└─ utils/        # 工具函数（如工作日）
```

依赖方向：`api -> domain -> core`，`utils` 可被多层复用。

---

## 3. 运行时入口

主入口：`app/main.py`

- 挂载路由：
  - `app/api/routes.py`
  - `app/api/department_metrics.py`
  - `app/api/webhooks.py`
- `lifespan` 中启动：
  - `build_scheduler()`（当前仅 AI cleanup job）
  - Kafka AI consumer

---

## 4. 核心数据流

### 4.1 Webhook 提交流程（主路径）

```text
GitLab Push Hook
  -> POST /webhooks/gitlab/push
  -> 鉴权(X-Gitlab-Token) + 幂等去重
  -> repo/branch 匹配
  -> 按 payload commits + compare 补齐 SHA
  -> collect_commits_by_shas
  -> process_commit_stats
  -> 更新 JobState
```

处理结果：
- `200`：已处理或重复事件短路
- `202`：合法但忽略（非目标仓库/分支/无可处理提交）
- `400/401/403`：请求或鉴权失败

### 4.2 采集与过滤

`app/domain/collector/service.py`

- 提交级过滤：
  - 空 SHA
  - 已存在 commit_sha
  - merge commit（多 parent）
  - 被 revert 的目标提交（同批识别）
- diff 级过滤：
  - 文件移动噪声
  - 重命名无实际 diff
  - 排除扩展名（如 `.md/.json/.yml/.yaml`）
  - 注释/空行过滤

### 4.3 统计入库

`app/domain/processor/service.py`

- 写入 `CommitStat`（add-only 字段）
- 累加 `DailyStat.added` 与 `DailyStat.commits_count`
- 对新提交触发 AI 匹配并回写 `ai_generated_lines`

---

## 5. 统计接口

### 5.1 Repo 维度

- `GET /repos`
- `GET /repos/{repo_id}/metrics/monthly`
- `GET /repos/{repo_id}/metrics/daily`
- `GET /repos/{repo_id}/leaderboard`
- `GET /repos/{repo_id}/totals`
- `GET /repos/{repo_id}/users/{user_id}/commits`

### 5.2 Department 维度

- `GET /departments/tree`
- `GET /departments/{department_id}/users`
- `GET /departments/{department_id}/metrics/monthly`
- `GET /departments/{department_id}/metrics/workdays`
- `GET /departments/{department_id}/metrics/daily`

说明：
- 部门指标同样为 add-only。
- `department_id = -1` 表示未分配部门用户。

---

## 6. 数据模型（关键表）

### 6.1 `commit_stats`

- `repo_id`
- `user_id`
- `commit_sha`（唯一）
- `committed_at`
- `additions`
- `files_changed`
- `message`
- `ai_generated_lines`

### 6.2 `daily_stats`

- `repo_id`
- `user_id`
- `day`
- `added`
- `commits_count`

唯一约束：`(repo_id, user_id, day)`

### 6.3 其他

- `repos`：仓库元数据
- `users`：用户与部门关系
- `departments`：部门树
- `job_state`：分支游标状态
- `ai_code_records` / `ai_code_lines`：AI 代码事件与行级数据

---

## 7. 调度与回补

### 7.1 Scheduler

`build_scheduler()` 当前仅注册 AI cleanup 任务，不再注册定时 commit 扫描任务。

### 7.2 回补脚本

`scripts/init.py` 支持 `--since/--days` 时间窗口回补，默认“一年前至今”，且默认不更新 `JobState`。

---

## 8. 口径声明（重要）

当前版本所有统计口径均为 **add-only**：

- 不返回：
  - `deletions`
  - `total_deleted`
  - `net_lines`
  - `lines_removed`
  - `removed_per_workday`
- 核心指标：
  - `additions` / `total_added`
  - `commits_count` / `commits`
  - AI 相关比率与行数
