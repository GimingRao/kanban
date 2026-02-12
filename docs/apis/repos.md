# Repos API

仓库相关 API，提供仓库列表查询、日度指标和汇总统计功能。

---

## GET /repos

获取仓库列表。

### Response 200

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

---

## GET /repos/{repo_id}/metrics/daily

获取仓库日度指标（add-only 口径）。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `repo_id` | integer | Yes | 仓库ID，`-1` 表示所有仓库 |

### Query Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `months` | integer | No | 查询月数，默认 1，最大 12 |
| `year` | integer | No | 指定年份（需与 month 配合使用） |
| `month` | integer | No | 指定月份 1-12（需与 year 配合使用） |

### Notes

- `year` 和 `month` 必须同时提供或同时省略
- 省略时查询最近的 N 个月数据
- 指定时查询指定年月的日度数据

### Response 200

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

---

## GET /repos/{repo_id}/totals

获取仓库汇总指标（add-only 口径）。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `repo_id` | integer | Yes | 仓库ID，`-1` 表示所有仓库 |

### Query Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `period` | string | No | 统计周期，仅支持 `month`，默认 `month` |
| `months` | integer | No | 查询月数，默认 1，最大 12 |
| `year` | integer | No | 指定年份（需与 month 配合使用） |
| `month` | integer | No | 指定月份 1-12（需与 year 配合使用） |

### Notes

- `year` 和 `month` 必须同时提供或同时省略
- `period` 当前仅支持 `month`

### Response 200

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

### Response 400

```json
{"detail": "Only period=month is supported"}
```

或

```json
{"detail": "year and month must be provided together"}
```

---

## Calculation Rules（Add-only）

### 数据口径

- 仅统计新增代码行数（additions）
- 不统计删除代码行数

### AI 代码追踪

- `ai_generated_lines`: AI 生成的代码行数
- `ai_generated_ratio`: AI 生成行数占比
- `human_generated_lines`: 人工生成的代码行数（added - ai_generated_lines）
