# Departments API

部门相关 API，提供部门树与部门成员管理、部门维度指标查询功能。

---

## GET /departments/tree

获取部门树（扁平列表，前端按 `parent_id` 组树）。

### Response 200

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
  }
]
```

---

## GET /departments/{department_id}/users

获取部门及其子部门下的用户。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `department_id` | integer | Yes | 部门 ID；`-1` 表示未分配部门用户 |

### Response 200

```json
[
  {
    "id": 10,
    "gitlab_user_id": 1001,
    "username": "alice",
    "name": "Alice",
    "email": "alice@example.com",
    "department_id": 2
  }
]
```

### Response 404

```json
{"detail": "Department not found"}
```

---

## POST /departments

创建部门。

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
| `parent_id` | integer\|null | No | 父部门ID |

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
| `department_id` | integer | Yes | 部门 ID（必须 ≥ 1） |

### Response 200

```json
{
  "deleted": true,
  "id": 2
}
```

### Response 400

部门有子节点：

```json
{"detail": "Department has child nodes"}
```

或部门有用户：

```json
{"detail": "Department has users"}
```

### Response 404

```json
{"detail": "Department not found"}
```

---

## GET /departments/{department_id}/metrics/monthly

获取部门月度指标（add-only）。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `department_id` | integer | Yes | 部门 ID；`-1` 表示未分配部门 |

### Query Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `start_year` | integer | Yes | 起始年份（2000-2100） |
| `start_month` | integer | Yes | 起始月份（1-12） |
| `end_year` | integer | Yes | 结束年份（2000-2100） |
| `end_month` | integer | Yes | 结束月份（1-12） |

### Notes

- 起始日期不能晚于结束日期
- 查询指定部门及其所有子部门用户的数据
- `period.end` 为结束月份的月初锚点

### Response 200

```json
{
  "department_id": 1,
  "department_name": "Engineering",
  "period": {
    "start": "2025-01-01",
    "end": "2025-03-01"
  },
  "monthly_data": [
    {
      "year": 2025,
      "month": 1,
      "total_added": 50000,
      "commits": 500,
      "active_users": 25,
      "workdays": 21,
      "avg_per_person": 2000.0
    }
  ],
  "summary": {
    "total_added": 50000,
    "avg_per_person": 2000.0
  }
}
```

### Response 400

日期范围无效：

```json
{"detail": "Start date must not be later than end date"}
```

或参数超出范围：

```json
{"detail": "start_month must be between 1 and 12"}
```

---

## GET /departments/{department_id}/metrics/workdays

获取时间窗口内每人每工作日新增指标（add-only）。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `department_id` | integer | Yes | 部门 ID；`-1` 表示未分配部门 |

### Query Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `start_year` | integer | Yes | 起始年份（2000-2100） |
| `start_month` | integer | Yes | 起始月份（1-12） |
| `end_year` | integer | Yes | 结束年份（2000-2100） |
| `end_month` | integer | Yes | 结束月份（1-12） |

### Response 200

```json
{
  "department_id": 1,
  "department_name": "Engineering",
  "period": {
    "start": "2025-01-01",
    "end": "2025-03-01"
  },
  "total_added": 550000,
  "total_users": 25,
  "total_workdays": 250,
  "added_per_user_per_workday": 88.0
}
```

---

## GET /departments/{department_id}/metrics/daily

获取指定月份日均新增指标（add-only）。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `department_id` | integer | Yes | 部门 ID；`-1` 表示未分配部门 |

### Query Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `year` | integer | No | 查询年份（2000-2100），默认当前年 |
| `month` | integer | No | 查询月份（1-12），默认当前月 |

### Notes

- 不指定 `year` 和 `month` 时使用当前年份和月份
- 两个参数必须同时提供或同时省略

### Response 200

```json
{
  "department_id": 1,
  "department_name": "Engineering",
  "year": 2026,
  "month": 1,
  "total_added": 50000,
  "workdays": 21,
  "added_per_day": 2380.95
}
```

---

## Calculation Rules（Add-only）

### 部门用户范围

- 查询指定部门及其所有子部门用户
- `department_id = -1` 查询 `department_id IS NULL` 的用户

### 工作日计算

- 使用中国工作日口径（排除周末与法定节假日）

### 计算公式

```
avg_per_person = total_added / active_users
added_per_user_per_workday = total_added / total_users / total_workdays
added_per_day = total_added / workdays
```

### 数据口径

- 仅统计新增代码行数（additions）
- 不统计删除代码行数
