# Departments API

部门相关API，提供部门管理、部门用户查询、部门指标统计等功能。

---

## GET /departments/tree

获取部门树形结构列表。

### Response 200

返回扁平化的部门列表，前端根据 `parent_id` 构建树形结构。

```json
[
  {
    "id": 1,
    "name": "Engineering",
    "parent_id": null,
    "path": "1/"
  },
  {
    "id": 2,
    "name": "Platform",
    "parent_id": 1,
    "path": "1/2/"
  },
  {
    "id": 3,
    "name": "Frontend",
    "parent_id": 1,
    "path": "1/3/"
  }
]
```

### Fields

| Field | Type | Description |
|-------|------|-------------|
| `id` | integer | 部门ID |
| `name` | string | 部门名称 |
| `parent_id` | integer\|null | 父部门ID，`null`表示顶级部门 |
| `path` | string | 部门路径，用于构建树形结构 |

---

## GET /departments/{department_id}/users

获取部门及其子部门下的用户列表。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `department_id` | integer | Yes | 部门ID，`-1`表示未分配部门的用户 |

### Notes

- `department_id = -1` 返回 `department_id IS NULL` 的用户

### Response 200

```json
[
  {
    "id": 10,
    "repo_id": 1,
    "gitlab_user_id": 1001,
    "username": "alice",
    "name": "Alice",
    "email": "alice@example.com",
    "department_id": 2,
    "worker_id": "W001"
  },
  {
    "id": 11,
    "repo_id": 1,
    "gitlab_user_id": 1002,
    "username": "bob",
    "name": "Bob",
    "email": "bob@example.com",
    "department_id": 2,
    "worker_id": null
  }
]
```

### Response 404

```json
{"detail": "Department not found"}
```

---

## POST /departments

创建新部门。

### Request Body

```json
{
  "name": "Platform",
  "parent_id": 1
}
```

### Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `name` | string | Yes | 部门名称 |
| `parent_id` | integer\|null | No | 父部门ID，`null`表示顶级部门 |

### Response 200

```json
{
  "id": 2,
  "name": "Platform",
  "parent_id": 1,
  "path": "1/2/"
}
```

### Response 404

```json
{"detail": "Parent department not found"}
```

---

## DELETE /departments/{department_id}

删除部门。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `department_id` | integer | Yes | 部门ID |

### Notes

- 如果部门有子部门，删除将被阻止
- 如果部门下有用户，删除将被阻止

### Response 200

```json
{
  "deleted": true,
  "id": 2
}
```

### Response 404

```json
{"detail": "Department not found"}
```

### Response 400

部门有子部门：

```json
{"detail": "Department has child nodes"}
```

部门有用户：

```json
{"detail": "Department has users"}
```

---

## GET /departments/{department_id}/metrics/monthly

获取部门月度人均指标。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `department_id` | integer | Yes | 部门ID，`-1`表示未分配部门 |

### Query Parameters

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `start_year` | integer | Yes | - | 起始年份 (2000-2100) |
| `start_month` | integer | Yes | - | 起始月份 (1-12) |
| `end_year` | integer | Yes | - | 结束年份 (2000-2100) |
| `end_month` | integer | Yes | - | 结束月份 (1-12) |

### Response 200

```json
{
  "department_id": 1,
  "department_name": "Engineering",
  "period": {
    "start": "2025-01-01",
    "end": "2026-01-31"
  },
  "monthly_data": [
    {
      "year": 2026,
      "month": 1,
      "total_added": 50000,
      "total_deleted": 10000,
      "net_lines": 40000,
      "commits": 500,
      "active_users": 25,
      "workdays": 21,
      "avg_per_person": 2000.0,
      "avg_per_person_deleted": 400.0
    },
    {
      "year": 2025,
      "month": 12,
      "total_added": 45000,
      "total_deleted": 9000,
      "net_lines": 36000,
      "commits": 450,
      "active_users": 24,
      "workdays": 22,
      "avg_per_person": 1875.0,
      "avg_per_person_deleted": 375.0
    }
  ],
  "summary": {
    "total_added": 550000,
    "total_deleted": 110000,
    "avg_per_person": 1950.0,
    "avg_per_person_deleted": 390.0
  }
}
```

### Response 400

```json
{"detail": "Start date must not be later than end date"}
```

### Response 404

```json
{"detail": "Department not found"}
```

---

## GET /departments/{department_id}/metrics/workdays

获取部门时间窗口内每工作日人均指标。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `department_id` | integer | Yes | 部门ID，`-1`表示未分配部门 |

### Query Parameters

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `start_year` | integer | Yes | - | 起始年份 (2000-2100) |
| `start_month` | integer | Yes | - | 起始月份 (1-12) |
| `end_year` | integer | Yes | - | 结束年份 (2000-2100) |
| `end_month` | integer | Yes | - | 结束月份 (1-12) |

### Response 200

```json
{
  "department_id": 1,
  "department_name": "Engineering",
  "period": {
    "start": "2025-01-01",
    "end": "2026-01-31"
  },
  "total_added": 550000,
  "total_deleted": 110000,
  "total_users": 25,
  "total_workdays": 250,
  "added_per_user_per_workday": 88.0,
  "deleted_per_user_per_workday": 17.6
}
```

### Response 400

```json
{"detail": "Start date must not be later than end date"}
```

### Response 404

```json
{"detail": "Department not found"}
```

---

## GET /departments/{department_id}/metrics/daily

获取部门当前月份日均指标。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `department_id` | integer | Yes | 部门ID，`-1`表示未分配部门 |

### Query Parameters

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `year` | integer | No | 当前年份 | 查询年份 (2000-2100) |
| `month` | integer | No | 当前月份 | 查询月份 (1-12) |

### Notes

- 如果不指定 `year` 和 `month`，使用当前年份和月份

### Response 200

```json
{
  "department_id": 1,
  "department_name": "Engineering",
  "year": 2026,
  "month": 1,
  "total_added": 50000,
  "total_deleted": 10000,
  "workdays": 21,
  "added_per_day": 2380.95,
  "deleted_per_day": 476.19
}
```

### Response 404

```json
{"detail": "Department not found"}
```

---

## Calculation Rules

### 部门用户范围

- 查询部门及其所有子部门下的用户
- `department_id = -1` 查询未分配部门的用户（`department_id IS NULL`）

### 工作日计算

- 基于中国工作日历（周一至周五，排除法定节假日）

### 人均指标计算

```
avg_per_person = total_added / active_users
avg_per_person_deleted = total_deleted / active_users
```

### 每工作日人均指标计算

```
added_per_user_per_workday = total_added / (total_users * total_workdays)
deleted_per_user_per_workday = total_deleted / (total_users * total_workdays)
```

---

## Notes

1. **部门层级**: 部门指标自动包含所有子部门的数据
2. **未分配部门**: 使用 `department_id = -1` 查询未分配部门的用户和指标
3. **日期范围**: 所有日期范围为左闭右开（包含开始日期，不包含结束日期）
