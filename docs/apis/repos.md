# Repos API

仓库相关API，提供代码统计、AI生成代码追踪、排行榜等功能。

---

## GET /repos

获取仓库列表。

### Response 200

```json
[
  {
    "id": 1,
    "name": "example/project",
    "web_url": "https://gitlab.com/example/project"
  }
]
```

---

## GET /repos/{repo_id}/metrics/monthly

获取仓库月度指标，包含AI生成代码统计。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `repo_id` | integer | Yes | 仓库ID，`-1`表示所有仓库 |

### Query Parameters

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `months` | integer | No | `12` | 返回的月数 (1-36) |
| `year` | integer | No | 当前年份 | 过滤年份 (2000-2100)，需与`month`同时提供 |
| `month` | integer | No | 当前月份 | 过滤月份 (1-12)，需与`year`同时提供 |

### AI Metrics Fields

| Field | Type | Description |
|-------|------|-------------|
| `ai_generated_lines` | integer | 当月AI生成的代码行数 |
| `ai_generated_ratio` | number | 当月AI生成行数占比 (0.0-1.0) |
| `human_generated_lines` | integer | 当月人工生成的代码行数 |

### Response 200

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
    }
  ],
  "summary": {
    "avg_per_person": 590.0,
    "avg_per_day": 675.0
  }
}
```

### Response 400

```json
{"detail": "year and month must be provided together"}
```

### Response 404

```json
{"detail": "Repo not found"}
```

---

## GET /repos/{repo_id}/metrics/daily

获取仓库日度指标，包含AI生成代码统计。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `repo_id` | integer | Yes | 仓库ID，`-1`表示所有仓库 |

### Query Parameters

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `months` | integer | No | `1` | 返回的月数 (1-12) |
| `year` | integer | No | 当前年份 | 过滤年份 (2000-2100)，需与`month`同时提供 |
| `month` | integer | No | 当前月份 | 过滤月份 (1-12)，需与`year`同时提供 |

### AI Metrics Fields

| Field | Type | Description |
|-------|------|-------------|
| `ai_generated_lines` | integer | 当日AI生成的代码行数 |
| `ai_generated_ratio` | number | 当日AI生成行数占比 (0.0-1.0) |
| `human_generated_lines` | integer | 当日人工生成的代码行数 |

### Response 200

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

### Response 400

```json
{"detail": "year and month must be provided together"}
```

### Response 404

```json
{"detail": "Repo not found"}
```

---

## GET /repos/{repo_id}/leaderboard

获取仓库排行榜，支持AI代码统计排序。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `repo_id` | integer | Yes | 仓库ID，`-1`表示所有仓库 |

### Query Parameters

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `period` | string | No | `"month"` | 时间周期（仅支持`"month"`） |
| `months` | integer | No | `1` | 月数 (1-12) |
| `limit` | integer | No | `20` | 返回用户数量 (1-100) |
| `sort` | string | No | `"net"` | 排序字段（见下方选项） |
| `year` | integer | No | 当前年份 | 过滤年份 (2000-2100)，需与`month`同时提供 |
| `month` | integer | No | 当前月份 | 过滤月份 (1-12)，需与`year`同时提供 |
| `department_id` | integer | No | `null` | 按部门ID过滤 |

### Sort Options

| Value | Description |
|-------|-------------|
| `net` | 按净增行数排序（默认） |
| `additions` | 按新增代码行数排序 |
| `commits_count` | 按提交次数排序 |
| `per_workday` | 按工作日日均新增排序 |
| `ai_generated_lines` | 按AI生成代码行数排序 |
| `ai_generated_ratio` | 按AI生成代码占比排序 |

### AI Metrics Fields

| Field | Type | Description |
|-------|------|-------------|
| `ai_generated_lines` | integer | 用户AI生成的代码行数 |
| `ai_generated_ratio` | number | 用户AI生成行数占比 (0.0-1.0) |
| `human_generated_lines` | integer | 用户人工生成的代码行数 |

### Response 200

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
    }
  ]
}
```

### Response 400

```json
{"detail": "Only period=month is supported"}
```

或

```json
{"detail": "sort must be one of: additions, ai_generated_lines, ai_generated_ratio, commits_count, net, per_workday"}
```

### Response 404

```json
{"detail": "Repo not found"}
```

---

## GET /repos/{repo_id}/totals

获取仓库总计数据。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `repo_id` | integer | Yes | 仓库ID，`-1`表示所有仓库 |

### Query Parameters

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `period` | string | No | `"month"` | 时间周期（仅支持`"month"`） |
| `months` | integer | No | `1` | 月数 (1-12) |
| `year` | integer | No | 当前年份 | 过滤年份 (2000-2100)，需与`month`同时提供 |
| `month` | integer | No | 当前月份 | 过滤月份 (1-12)，需与`year`同时提供 |

### Response 200

```json
{
  "repo_id": 1,
  "period": "month",
  "months": 1,
  "year": 2026,
  "month": 1,
  "start": "2026-01-01",
  "end": "2026-01-31",
  "totals": {
    "total_added": 50000,
    "total_deleted": 10000,
    "net_lines": 40000,
    "total_commits": 1000,
    "total_files_changed": 3000
  }
}
```

### Response 400

```json
{"detail": "Only period=month is supported"}
```

### Response 404

```json
{"detail": "Repo not found"}
```

---

## GET /repos/{repo_id}/users/{user_id}/commits

获取指定用户的提交记录，包含AI代码统计。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `repo_id` | integer | Yes | 仓库ID，`-1`表示所有仓库 |
| `user_id` | integer | Yes | GitLab用户ID |

### Query Parameters

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `year` | integer | Yes | - | 过滤年份 |
| `month` | integer | Yes | - | 过滤月份 |
| `page` | integer | No | `1` | 页码 (>= 1) |
| `page_size` | integer | No | `20` | 每页数量 (1-100) |

### AI Metrics Fields

| Field | Type | Description |
|-------|------|-------------|
| `ai_generated_lines` | integer | 该提交AI生成的代码行数 |
| `ai_ratio` | number | 该提交AI生成行数占比 (0.0-1.0) |
| `human_generated_lines` | integer | 该提交人工生成的代码行数 |

### Response 200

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
    }
  ]
}
```

### Response 400

```json
{"detail": "year and month are required"}
```

### Response 404

```json
{"detail": "User not found"}
```

或

```json
{"detail": "Repo not found"}
```

---

## Calculation Rules

### AI Ratio Calculation

```python
ai_ratio = ai_generated_lines / additions if additions > 0 else 0.0
```

### Human Generated Lines Calculation

```python
human_generated_lines = additions - ai_generated_lines
```

### Rounding Rules

- `ai_generated_ratio` 和 `ai_ratio`: 保留2位小数
- `avg_per_person` 和 `avg_per_day`: 保留2位小数

---

## Notes

1. **日期范围**: 所有日期范围为左闭右开（包含开始日期，不包含结束日期）
2. **分页**: 仅用户提交记录接口支持分页
3. **时区**: 所有时间戳为UTC
4. **工作日**: 基于中国工作日历计算（周一至周五，排除节假日）
5. **AI检测**: AI生成代码通过提交diff的模式匹配进行检测
