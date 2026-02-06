# Departments API（Add-only）

部门相关 API，提供：
- 部门树与部门成员管理
- 部门维度的 add-only 指标查询（不包含删除行与净增字段）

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

### Response 200

```json
{
  "id": 2,
  "name": "Platform",
  "parent_id": 1,
  "path": "1/2/"
}
```

---

## DELETE /departments/{department_id}

删除部门。

### Response 200

```json
{
  "deleted": true,
  "id": 2
}
```

### Response 400

```json
{"detail": "Department has child nodes"}
```

或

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

### Query Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `start_year` | integer | Yes | 起始年份 |
| `start_month` | integer | Yes | 起始月份（1-12） |
| `end_year` | integer | Yes | 结束年份 |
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

说明：
- 当前实现的 `period.end` 为结束月份的月初锚点（不是月末日期）。

---

## GET /departments/{department_id}/metrics/workdays

获取时间窗口内“每人每工作日新增”指标（add-only）。

### Query Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `start_year` | integer | Yes | 起始年份 |
| `start_month` | integer | Yes | 起始月份（1-12） |
| `end_year` | integer | Yes | 结束年份 |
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

### Query Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `year` | integer | No | 查询年份，默认当前年 |
| `month` | integer | No | 查询月份（1-12），默认当前月 |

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

- 查询指定部门及其所有子部门用户。
- `department_id = -1` 查询 `department_id IS NULL` 的用户。

### 工作日计算

- 使用中国工作日口径（排除周末与法定节假日）。

### 计算公式

```text
avg_per_person = total_added / active_users
added_per_user_per_workday = total_added / total_users / total_workdays
added_per_day = total_added / workdays
```

---

## Breaking Change（相对旧文档）

- 已移除所有删除相关字段：
  - `total_deleted`
  - `deleted_per_user_per_workday`
  - `deleted_per_day`
  - `net_lines`
  - `avg_per_person_deleted`
