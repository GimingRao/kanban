# Commits API

提交明细 API，提供按部门和按仓库查询提交记录的功能。

---

## GET /commits/by-department

按部门获取提交记录。

### Query Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `repo_id` | integer | No | 仓库ID，`-1` 表示所有仓库，默认 `-1` |
| `department_id` | integer | Yes | 部门ID，`-1` 表示未分配部门 |
| `year` | integer | Yes | 查询年份 |
| `month` | integer | Yes | 查询月份（1-12） |
| `page` | integer | No | 页码，默认 1 |
| `page_size` | integer | No | 每页数量，默认 20，最大 100 |

### Response 200

```json
{
  "view": "department",
  "period": "2026-02",
  "pagination": {
    "total": 50,
    "page": 1,
    "page_size": 20,
    "total_pages": 3
  },
  "items": [
    {
      "commit": {
        "id": 10,
        "sha": "8f2bd42ac3f2",
        "message": "feat: webhook pipeline",
        "committed_at": "2026-02-06T10:20:30+00:00"
      },
      "user": {
        "id": 1001,
        "name": "Alice",
        "username": "alice",
        "department": {
          "id": 2,
          "name": "Platform"
        }
      },
      "repo": {
        "id": 1,
        "name": "ronds.taurus",
        "web_url": "http://172.16.0.9:30000/taurus/ronds.taurus"
      },
      "stats": {
        "additions": 120,
        "files_changed": 3,
        "ai_lines": 20,
        "human_lines": 100,
        "ai_ratio": 0.17
      }
    }
  ]
}
```

### Response 404

```json
{"detail": "Department not found"}
```

---

## GET /commits/by-repo

按仓库获取提交记录。

### Query Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `repo_id` | integer | Yes | 仓库ID |
| `department_id` | integer\|null | No | 部门ID（可选），`-1` 表示未分配部门 |
| `year` | integer | Yes | 查询年份 |
| `month` | integer | Yes | 查询月份（1-12） |
| `page` | integer | No | 页码，默认 1 |
| `page_size` | integer | No | 每页数量，默认 20，最大 100 |

### Response 200

```json
{
  "view": "repo",
  "period": "2026-02",
  "pagination": {
    "total": 35,
    "page": 1,
    "page_size": 20,
    "total_pages": 2
  },
  "items": [
    {
      "commit": {
        "id": 10,
        "sha": "8f2bd42ac3f2",
        "message": "feat: webhook pipeline",
        "committed_at": "2026-02-06T10:20:30+00:00"
      },
      "user": {
        "id": 1001,
        "name": "Alice",
        "username": "alice",
        "department": {
          "id": 2,
          "name": "Platform"
        }
      },
      "repo": {
        "id": 1,
        "name": "ronds.taurus",
        "web_url": "http://172.16.0.9:30000/taurus/ronds.taurus"
      },
      "stats": {
        "additions": 120,
        "files_changed": 3,
        "ai_lines": 20,
        "human_lines": 100,
        "ai_ratio": 0.17
      }
    }
  ]
}
```

### Response 404

```json
{"detail": "Repo not found"}
```

---

## Data Fields

### 提交信息 (commit)

| Field | Type | Description |
|-------|------|-------------|
| `id` | integer | 提交记录 ID |
| `sha` | string | Git commit SHA |
| `message` | string | 提交消息 |
| `committed_at` | string | 提交时间（ISO 8601） |

### 用户信息 (user)

| Field | Type | Description |
|-------|------|-------------|
| `id` | integer | 内部用户 ID |
| `name` | string | 用户姓名 |
| `username` | string | 用户名 |
| `department` | object | 所属部门信息 |

### 仓库信息 (repo)

| Field | Type | Description |
|-------|------|-------------|
| `id` | integer | 仓库 ID |
| `name` | string | 仓库名称 |
| `web_url` | string | 仓库 Web URL |

### 统计信息 (stats)

| Field | Type | Description |
|-------|------|-------------|
| `additions` | integer | 新增代码行数 |
| `files_changed` | integer | 修改文件数 |
| `ai_lines` | integer | AI 生成代码行数 |
| `human_lines` | integer | 人工生成代码行数 |
| `ai_ratio` | float | AI 生成代码占比（0.0-1.0） |

### 分页信息 (pagination)

| Field | Type | Description |
|-------|------|-------------|
| `total` | integer | 总记录数 |
| `page` | integer | 当前页码 |
| `page_size` | integer | 每页数量 |
| `total_pages` | integer | 总页数 |
