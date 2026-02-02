# AI Code Metrics API Spec

## Overview

排行榜和 commit 详情 API 增强，返回 AI 生成代码的统计数据，包括 AI 生成行数、占比和人工生成行数。

## ADDED Requirements

### Requirement: AA-001: 排行榜 AI 统计
排行榜 API 必须返回每个用户的 AI 生成代码统计。

#### Scenario: 返回完整的 AI 统计
- **WHEN** 调用排行榜 API
- **THEN** 系统为每个用户返回以下字段：
  - `ai_generated_lines`: AI 生成的代码行数
  - `ai_generated_ratio`: AI 生成行数占总新增行数的比例
  - `human_generated_lines`: 人工生成的代码行数（additions - ai_generated_lines）

#### Scenario: 处理无 AI 数据的用户
- **WHEN** 用户的 commits 没有 AI 生成行
- **THEN** 系统 `ai_generated_lines` 返回 0
- **AND** `ai_generated_ratio` 返回 0.0
- **AND** `human_generated_lines` 等于 `additions`

#### Scenario: 计算 AI 占比
- **WHEN** 用户的 `additions` 为 100，`ai_generated_lines` 为 35
- **THEN** 系统 `ai_generated_ratio` 返回 0.35
- **AND** `human_generated_lines` 返回 65

### Requirement: AA-002: 排行榜排序支持 AI 维度
排行榜 API 必须支持按 AI 生成行数排序。

#### Scenario: 按 AI 生成行数排序
- **WHEN** 请求参数 `sort_by=ai_generated_lines`
- **THEN** 系统按 AI 生成行数降序排列
- **AND** AI 生成行数最多的用户排在前面

#### Scenario: 按 AI 占比排序
- **WHEN** 请求参数 `sort_by=ai_generated_ratio`
- **THEN** 系统按 AI 占比降序排列
- **AND** AI 占比最高的用户排在前面

### Requirement: AA-003: Commit 详情 AI 统计
Commit 详情 API 必须返回该 commit 的 AI 生成代码统计。

#### Scenario: 返回 commit AI 统计
- **WHEN** 调用 commit 详情 API
- **THEN** 系统返回以下字段：
  - `ai_generated_lines`: AI 生成的代码行数
  - `human_generated_lines`: 人工生成的代码行数
  - `ai_ratio`: AI 生成行数占比

#### Scenario: 处理无 AI 数据的 commit
- **WHEN** commit 没有匹配到 AI 生成行
- **THEN** 系统 `ai_generated_lines` 返回 0
- **AND** `ai_ratio` 返回 0.0
- **AND** `human_generated_lines` 等于 `additions`

### Requirement: AA-004: 日聚合 AI 统计
日聚合 API 必须返回每日的 AI 生成代码统计。

#### Scenario: 返回日聚合 AI 统计
- **WHEN** 调用日聚合 API
- **THEN** 系统返回以下字段：
  - `ai_generated_lines`: 当日 AI 生成的代码行数
  - `ai_generated_ratio`: 当日 AI 生成行数占比
  - `human_generated_lines`: 当日人工生成的代码行数

### Requirement: AA-005: 月聚合 AI 统计
月聚合 API 必须返回每月的 AI 生成代码统计。

#### Scenario: 返回月聚合 AI 统计
- **WHEN** 调用月聚合 API
- **THEN** 系统返回以下字段：
  - `ai_generated_lines`: 当月 AI 生成的代码行数
  - `ai_generated_ratio`: 当月 AI 生成行数占比
  - `human_generated_lines`: 当月人工生成的代码行数

## MODIFIED Requirements

### Requirement: RC-011: CommitStat 扩展字段
`CommitStat` 模型必须包含 `ai_generated_lines` 字段，记录该 commit 中 AI 生成的代码行数。

#### Scenario: 创建包含 AI 统计的 CommitStat
- **WHEN** 创建新的 `CommitStat` 记录
- **THEN** 系统 `ai_generated_lines` 字段初始化为 0
- **AND** 在匹配逻辑执行后更新为实际值

#### Scenario: 查询包含 AI 统计的 CommitStat
- **WHEN** 查询 `CommitStat` 记录
- **THEN** 系统 `ai_generated_lines` 字段反映匹配结果

## Constraints

### C-001: 数值精度
`ai_generated_ratio` 必须保留 2 位小数，范围 [0.0, 1.0]。

### C-002: 默认值
`ai_generated_lines` 默认值为 0，表示未进行匹配或无 AI 生成行。

### C-003: 计算顺序
`human_generated_lines` 必须基于 `additions - ai_generated_lines` 计算，确保数值一致性。

### C-004: 兼容性
API 扩展必须向后兼容，旧客户端忽略新增字段不应报错。

## Dependencies

- `CommitStat.ai_generated_lines` 字段已创建
- AI 匹配逻辑已执行
- 现有排行榜和 commit 详情 API

## Data Models

参见 `app/core/models.py`:
- `CommitStat`: 提交统计（包含 `ai_generated_lines` 字段）
- `DailyStat`: 日聚合统计

## API Endpoints

### 排行榜 API

**现有扩展**: `GET /repos/{repo_id}/leaderboard`

**新增字段**:
```json
{
  "rank": 1,
  "name": "张三",
  "username": "zhangsan",
  "additions": 1000,
  "ai_generated_lines": 350,
  "ai_generated_ratio": 0.35,
  "human_generated_lines": 650,
  "commits_count": 50,
  ...
}
```

**新增查询参数**:
- `sort_by`: 排序字段，可选值：`additions`, `commits_count`, `ai_generated_lines`, `ai_generated_ratio`

### Commit 详情 API

**现有扩展**: `GET /repos/{repo_id}/commits/{commit_sha}`

**新增字段**:
```json
{
  "commit_sha": "abc123",
  "message": "Fix bug",
  "additions": 100,
  "deletions": 20,
  "ai_generated_lines": 40,
  "human_generated_lines": 60,
  "ai_ratio": 0.4,
  ...
}
```

### 日聚合 API

**现有扩展**: `GET /repos/{repo_id}/metrics/daily`

**新增字段**:
```json
{
  "day": "2026-01-30",
  "added": 500,
  "deleted": 100,
  "commits_count": 10,
  "active_users": 5,
  "ai_generated_lines": 150,
  "ai_generated_ratio": 0.3,
  "human_generated_lines": 350
}
```

### 月聚合 API

**现有扩展**: `GET /repos/{repo_id}/metrics/monthly`

**新增字段**:
```json
{
  "month": "2026-01",
  "total_added": 15000,
  "total_deleted": 3000,
  "net_lines": 12000,
  "commits": 300,
  "active_users": 25,
  "workdays": 21,
  "avg_per_person": 600.0,
  "avg_per_day": 714.29,
  "ai_generated_lines": 5250,
  "ai_generated_ratio": 0.35,
  "human_generated_lines": 9750
}
```

## Calculation Rules

```python
# AI 占比计算
ai_generated_ratio = ai_generated_lines / additions if additions > 0 else 0.0

# 人工生成行数计算
human_generated_lines = additions - ai_generated_lines
```

## Response Examples

### 排行榜响应

```json
{
  "repo_id": 1,
  "period": "month",
  "months": 1,
  "year": 2026,
  "month": 1,
  "start": "2026-01-01",
  "end": "2026-01-31",
  "leaderboard": [
    {
      "rank": 1,
      "user_id": 1,
      "username": "zhangsan",
      "name": "张三",
      "additions": 1000,
      "deletions": 200,
      "net": 800,
      "commits_count": 50,
      "files_changed": 150,
      "per_workday": 47.62,
      "ai_generated_lines": 350,
      "ai_generated_ratio": 0.35,
      "human_generated_lines": 650
    },
    {
      "rank": 2,
      "user_id": 2,
      "username": "lisi",
      "name": "李四",
      "additions": 800,
      "deletions": 100,
      "net": 700,
      "commits_count": 40,
      "files_changed": 120,
      "per_workday": 38.1,
      "ai_generated_lines": 400,
      "ai_generated_ratio": 0.5,
      "human_generated_lines": 400
    }
  ]
}
```

### Commit 详情响应

```json
{
  "repo_id": 1,
  "user_id": 1001,
  "year": 2026,
  "month": 1,
  "page": 1,
  "page_size": 20,
  "total": 45,
  "total_pages": 3,
  "items": [
    {
      "id": 12345,
      "commit_sha": "abc123def456789",
      "committed_at": "2026-01-30T10:30:00Z",
      "additions": 100,
      "deletions": 20,
      "files_changed": 5,
      "message": "Add new feature",
      "repo_id": 1,
      "repo_name": "example/project",
      "repo_web_url": "https://gitlab.com/example/project",
      "ai_generated_lines": 40,
      "human_generated_lines": 60,
      "ai_ratio": 0.4
    },
    {
      "id": 12346,
      "commit_sha": "def456ghi789012",
      "committed_at": "2026-01-29T15:45:00Z",
      "additions": 50,
      "deletions": 10,
      "files_changed": 3,
      "message": "Fix bug",
      "repo_id": 1,
      "repo_name": "example/project",
      "repo_web_url": "https://gitlab.com/example/project",
      "ai_generated_lines": 0,
      "human_generated_lines": 50,
      "ai_ratio": 0.0
    }
  ]
}
```

### 日聚合响应

```json
{
  "repo_id": 1,
  "start": "2026-01-01",
  "end": "2026-01-31",
  "series": [
    {
      "day": "2026-01-30",
      "added": 500,
      "deleted": 100,
      "commits_count": 10,
      "active_users": 5,
      "ai_generated_lines": 150,
      "ai_generated_ratio": 0.3,
      "human_generated_lines": 350
    },
    {
      "day": "2026-01-29",
      "added": 400,
      "deleted": 80,
      "commits_count": 8,
      "active_users": 4,
      "ai_generated_lines": 200,
      "ai_generated_ratio": 0.5,
      "human_generated_lines": 200
    }
  ],
  "summary": {
    "total_added": 15000,
    "total_deleted": 3000,
    "total_commits": 300,
    "active_users": 25
  }
}
```

### 月聚合响应

```json
{
  "repo_id": 1,
  "start": "2025-02-01",
  "end": "2026-01-31",
  "series": [
    {
      "month": "2026-01",
      "total_added": 15000,
      "total_deleted": 3000,
      "net_lines": 12000,
      "commits": 300,
      "active_users": 25,
      "workdays": 21,
      "avg_per_person": 600.0,
      "avg_per_day": 714.29,
      "ai_generated_lines": 5250,
      "ai_generated_ratio": 0.35,
      "human_generated_lines": 9750
    },
    {
      "month": "2025-12",
      "total_added": 14000,
      "total_deleted": 2500,
      "net_lines": 11500,
      "commits": 280,
      "active_users": 24,
      "workdays": 22,
      "avg_per_person": 583.33,
      "avg_per_day": 636.36,
      "ai_generated_lines": 4200,
      "ai_generated_ratio": 0.3,
      "human_generated_lines": 9800
    }
  ],
  "summary": {
    "avg_per_person": 590.0,
    "avg_per_day": 675.0
  }
}
```

