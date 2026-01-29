# Scheduling Spec

## Overview

提供定时任务调度能力，按配置的时间规则自动触发数据采集任务。支持为每个仓库配置独立的采集任务，维护采集状态以实现增量采集。

## Requirements

### RS-001: 调度器构建
系统必须能够构建并启动后台调度器：

**配置**:
- `app.schedule_time`: 每日执行时间（格式：`HH:MM`，如 `02:00`）
- `app.timezone`: 时区（如 `Asia/Shanghai`）

**行为**:
1. 使用 APScheduler 的 `BackgroundScheduler`
2. 使用 `CronTrigger` 配置每日执行
3. 为每个配置的仓库创建独立的 job

### RS-002: 仓库任务配置
系统必须从配置文件读取仓库列表并为每个仓库创建任务：

**配置结构** (`settings.yaml`):
```yaml
repos:
  - name: repo_key
    web_url: https://gitlab.com/group/project
    branch: main
```

**Job ID 格式**: `collect_{repo.name}`

**Job 配置**:
- 使用相同的 `CronTrigger`（所有仓库同一时间执行）
- `replace_existing=True`：配置更新时替换现有 job

### RS-003: 采集任务执行
每个采集任务必须执行以下流程：

1. **初始化**:
   - 创建 GitLab 客户端
   - 从 web_url 解析 project_id
   - 获取数据库会话

2. **获取或创建仓库和状态**:
   - 根据 `repo_key` 查找或创建 `Repo` 记录
   - 查找或创建 `JobState` 记录

3. **确定采集起点**:
   - 如果 `JobState.last_commit_time` 存在，从该时间开始
   - 否则，从默认起始时间（`2025-12-01`）开始

4. **执行采集**:
   - 调用 `collect_commits()` 获取提交统计
   - 调用 `process_commit_stats()` 存储数据
   - 调用 `_cleanup_duplicate_commits()` 清理重复数据

5. **更新任务状态**:
   - 如果有新数据，更新 `last_commit_time` 和 `last_commit_sha`
   - 更新 `updated_at` 时间戳
   - 提交事务

### RS-004: 任务状态维护
系统必须为每个仓库维护采集状态：

**JobState 字段**:
- `repo_id`: 关联的仓库 ID
- `last_commit_sha`: 最后一次采集的 commit SHA
- `last_commit_time`: 最后一次采集的提交时间
- `updated_at`: 状态更新时间

**用途**:
- 实现增量采集（避免重复处理）
- 跟踪采集进度
- 支持断点续传

### RS-005: 重复提交清理
采集任务必须包含重复提交清理步骤：

**识别重复**:
- 除 `commit_sha` 外，其他字段完全相同：
  - `repo_id`, `user_id`, `committed_at`
  - `additions`, `deletions`, `files_changed`
  - `message`

**清理流程**:
1. 查询所有重复组（having count > 1）
2. 保留每组中 `id` 最小的记录
3. 删除其他重复记录
4. 修正受影响的 `DailyStat` 聚合数据

### RS-006: 调度器生命周期
系统必须支持调度器的启动和停止：

**启动**: `scheduler.start()`
**停止**: `scheduler.shutdown()`

**优雅关闭**:
- 等待正在执行的任务完成
- 不再调度新任务

### RS-007: 错误处理
采集任务执行时必须处理以下异常情况：

| 异常类型 | 处理方式 |
|----------|----------|
| GitLab API 错误 | 记录日志，不影响其他仓库的任务 |
| 数据库错误 | 回滚事务，记录日志 |
| 网络超时 | 记录日志，下次调度重试 |
| 无效配置 | 启动时验证，失败则不创建 job |

## Constraints

### C-001: 执行时间配置
- `schedule_time` 必须是有效的 `HH:MM` 格式
- `timezone` 必须是有效的 IANA 时区标识符

### C-002: 仓库配置验证
仓库配置必须包含：
- `name`: 唯一的仓库标识
- `web_url`: 有效的 GitLab 项目 URL
- `branch`: 有效的分支名

### C-003: 并发控制
同一个仓库的采集任务不能并发执行（APScheduler 默认行为）。

### C-004: 资源限制
- 调度器运行在后台线程，不阻塞主进程
- 任务执行时间应合理，避免长时间占用资源

### C-005: 状态一致性
`JobState` 的更新必须与数据存储在同一事务中，保证一致性。

## Dependencies

- APScheduler 库
- GitLab API 可用性
- 数据库连接
- 有效的配置文件

## Data Models

参见 `app/core/models.py`:
- `Repo`: 仓库配置
- `JobState`: 采集任务状态

## Configuration

参见 `config/settings.yaml`:
```yaml
app:
  schedule_time: "02:00"
  timezone: "Asia/Shanghai"

gitlab:
  base_url: https://gitlab.com
  token: <your_token>

repos:
  - name: example-repo
    web_url: https://gitlab.com/group/project
    branch: main
```

## Usage Example

```python
from app.domain.scheduler.service import build_scheduler

# 构建并启动调度器
scheduler = build_scheduler()
scheduler.start()

# 程序退出时
scheduler.shutdown()
```

## Monitoring Considerations

1. **任务执行日志**: 记录每次任务的执行时间和结果
2. **失败重试**: APScheduler 支持 `max_instances` 和 `misfire_grace_time`
3. **健康检查**: 提供 API 查询调度器状态和最后执行时间
4. **手动触发**: 支持手动执行特定仓库的采集任务
