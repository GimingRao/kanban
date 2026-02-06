# Repos API（Add-only）

本文档描述仓库相关指标接口的当前契约。当前版本已切换为 add-only 口径。

## 破坏性变更

- 已移除：`total_deleted`、`deleted`、`deletions`
- 已移除：`net_lines`、`lines_removed`、`removed_per_workday`
- `leaderboard` 默认排序改为 `additions`

## 1. 获取仓库列表

`GET /repos`

响应示例：

```json
[
  {
    "id": 1,
    "name": "ronds.taurus",
    "repo_key": "ronds.taurus",
    "web_url": "http://172.16.0.9:30000/taurus/ronds.taurus"
  }
]
```

## 2. 月度指标

`GET /repos/{repo_id}/metrics/monthly?months=12`

响应示例：

```json
{
  "repo_id": 1,
  "months": 12,
  "series": [
    {
      "month": "2026-02",
      "total_added": 1200,
      "commits": 26,
      "active_users": 5,
      "workdays": 20,
      "avg_per_person": 240.0,
      "avg_per_day": 60.0,
      "ai_generated_lines": 300,
      "ai_generated_ratio": 0.25,
      "human_generated_lines": 900
    }
  ],
  "summary": {
    "avg_per_person": 240.0,
    "avg_per_day": 60.0
  }
}
```

## 3. 日度指标

`GET /repos/{repo_id}/metrics/daily?months=1`

响应示例：

```json
{
  "repo_id": 1,
  "period": "daily",
  "months": 1,
  "series": [
    {
      "day": "2026-02-06",
      "added": 80,
      "commits_count": 3,
      "ai_generated_lines": 20,
      "ai_generated_ratio": 0.25,
      "human_generated_lines": 60
    }
  ]
}
```

## 4. 排行榜

`GET /repos/{repo_id}/leaderboard?period=month&months=1&sort=additions`

`sort` 可选值：

- `additions`
- `commits_count`
- `per_workday`
- `ai_generated_lines`
- `ai_generated_ratio`

响应示例：

```json
{
  "repo_id": 1,
  "period": "month",
  "months": 1,
  "sort": "additions",
  "workdays": 20,
  "items": [
    {
      "rank": 1,
      "user_id": 1001,
      "name": "Alice",
      "username": "alice",
      "commits": 12,
      "lines_added": 900,
      "workdays": 20,
      "added_per_workday": 45.0,
      "department_id": 2,
      "department_name": "Platform",
      "ai_generated_lines": 210,
      "ai_generated_ratio": 0.23,
      "human_generated_lines": 690
    }
  ]
}
```

## 5. 总览 totals

`GET /repos/{repo_id}/totals?period=month&months=1`

响应示例：

```json
{
  "repo_id": 1,
  "period": "month",
  "months": 1,
  "total_added": 3200,
  "commits": 85,
  "active_users": 9
}
```

## 6. 用户提交明细

`GET /repos/{repo_id}/users/{user_id}/commits?year=2026&month=2&page=1&page_size=20`

响应示例：

```json
{
  "repo_id": 1,
  "user_id": 1001,
  "year": 2026,
  "month": 2,
  "page": 1,
  "page_size": 20,
  "total": 2,
  "total_pages": 1,
  "items": [
    {
      "id": 10,
      "commit_sha": "8f2bd42ac3f2",
      "committed_at": "2026-02-06T10:20:30+00:00",
      "additions": 120,
      "files_changed": 3,
      "message": "feat: webhook pipeline",
      "repo_id": 1,
      "repo_name": "ronds.taurus",
      "repo_web_url": "http://172.16.0.9:30000/taurus/ronds.taurus",
      "ai_generated_lines": 20,
      "human_generated_lines": 100,
      "ai_ratio": 0.17
    }
  ]
}
```
