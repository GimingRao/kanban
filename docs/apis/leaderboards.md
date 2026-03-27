# Leaderboards API

排行榜 API，提供部门和个人排行榜查询功能，支持按 AI 代码相关指标排序。

---

## GET /leaderboards/departments

获取部门排行榜。

### Query Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `repo_id` | integer | No | 仓库 ID，`-1` 表示所有仓库，默认 `-1` |
| `parent_id` | integer | No | 父部门 ID，用于筛选子部门 |
| `level` | integer | No | 部门层级深度 |
| `sort` | string | No | 排序字段，默认 `ai_ratio` |
| `start_date` | date | Yes | 开始日期，格式 `YYYY-MM-DD` |
| `end_date` | date | Yes | 结束日期，格式 `YYYY-MM-DD` |
| `page` | integer | No | 页码，默认 `1` |
| `page_size` | integer | No | 每页数量，默认 `20`，最大 `100` |

### sort 可选值

| 值 | 说明 |
|---|---|
| `ai_ratio` | 按 AI 生成代码占比排序 |
| `ai_lines` | 按 AI 生成代码行数排序 |
| `total_lines` | 按总代码行数排序 |

### Response 200

```json
{
  "view": "department",
  "period": {
    "start_date": "2026-02-01",
    "end_date": "2026-02-28"
  },
  "sort": "ai_ratio",
  "items": [
    {
      "rank": 1,
      "department": {
        "id": 2,
        "name": "Platform",
        "path": "1/2/",
        "level": 1
      },
      "metrics": {
        "total_lines": 5000,
        "ai_lines": 1200,
        "human_lines": 3800,
        "ai_ratio": 0.24
      }
    }
  ],
  "pagination": {
    "total": 1,
    "page": 1,
    "page_size": 20,
    "total_pages": 1
  }
}
```

### Response 404

```json
{"detail": "Department not found"}
```

---

## GET /leaderboards/users

获取个人排行榜。

### Query Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `repo_id` | integer | No | 仓库 ID，`-1` 表示所有仓库，默认 `-1` |
| `department_id` | integer | No | 部门 ID，筛选该部门及其所有子部门 |
| `sort` | string | No | 排序字段，默认 `ai_ratio` |
| `start_date` | date | Yes | 开始日期，格式 `YYYY-MM-DD` |
| `end_date` | date | Yes | 结束日期，格式 `YYYY-MM-DD` |
| `search` | string | No | 兼容旧版的姓名/用户名搜索关键词 |
| `page` | integer | No | 页码，默认 `1` |
| `page_size` | integer | No | 每页数量，默认 `20`，最大 `100` |

### sort 可选值

| 值 | 说明 |
|---|---|
| `ai_ratio` | 按 AI 生成代码占比排序 |
| `ai_lines` | 按 AI 生成代码行数排序 |
| `total_lines` | 按总代码行数排序 |

### Response 200

```json
{
  "view": "user",
  "period": {
    "start_date": "2026-02-01",
    "end_date": "2026-02-28"
  },
  "sort": "ai_ratio",
  "items": [
    {
      "rank": 1,
      "user": {
        "id": 1001,
        "name": "Alice Chen",
        "git_name": "alice",
        "department": {
          "id": 2,
          "name": "Platform"
        }
      },
      "metrics": {
        "total_lines": 900,
        "ai_lines": 210,
        "human_lines": 690,
        "ai_ratio": 0.23
      }
    }
  ],
  "pagination": {
    "total": 1,
    "page": 1,
    "page_size": 20,
    "total_pages": 1
  }
}
```

### Response 404

```json
{"detail": "Department not found"}
```

---

## Data Fields

### 部门信息 (department)

| Field | Type | Description |
|-------|------|-------------|
| `id` | integer | 部门 ID |
| `name` | string | 部门名称 |
| `path` | string | 部门路径（如 `1/2/`） |
| `level` | integer | 部门层级（路径深度） |

### 用户信息 (user)

| Field | Type | Description |
|-------|------|-------------|
| `id` | integer | 内部用户 ID |
| `name` | string | 用户姓名 |
| `git_name` | string | Git 用户名 |
| `department` | object | 所属部门信息 |

### 指标信息 (metrics)

| Field | Type | Description |
|-------|------|-------------|
| `total_lines` | integer | 总代码行数 |
| `ai_lines` | integer | AI 生成代码行数 |
| `human_lines` | integer | 人工生成代码行数 |
| `ai_ratio` | float | AI 生成代码占比（0.0-1.0） |

---

## Calculation Rules（Add-only）

### 数据口径

- 仅统计新增代码行数（additions）
- `total_lines` = 统计区间内新增代码总行数
- `ai_lines` = AI 生成的代码行数
- `ai_ratio` = `ai_lines / total_lines`
- `human_lines` = `total_lines - ai_lines`

### 排名规则

- 按 `sort` 指定字段降序排列
- `ai_ratio` 排序时，占比越高排名越靠前
