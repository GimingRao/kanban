# Users API

用户相关 API，提供用户信息更新、批量部门分配等功能。

---

## PATCH /users/{user_id}

更新用户信息。

### Path Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `user_id` | integer | Yes | 用户 ID（必须 ≥ 1） |

### Request Body

所有字段均为可选，仅更新提供的字段。

```json
{
  "name": "Alice Zhang",
  "email": "alice.zhang@example.com",
  "department_id": 2,
  "worker_id": "W001"
}
```

### Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `name` | string\|null | No | 用户姓名 |
| `email` | string\|null | No | 用户邮箱 |
| `department_id` | integer\|null | No | 部门 ID，`null` 表示移除部门分配 |
| `worker_id` | string\|null | No | 工号，空字符串 `""` 会被转换为 `null` |

### Notes

- `worker_id` 必须唯一，如果已分配给其他用户则返回错误
- `worker_id` 为空字符串时会自动转换为 `null`
- 仅更新请求中包含的字段

### Response 200

```json
{
  "id": 10,
  "gitlab_user_id": 1001,
  "username": "alice",
  "name": "Alice Zhang",
  "email": "alice.zhang@example.com",
  "department_id": 2,
  "worker_id": "W001"
}
```

### Response 404

用户不存在：

```json
{"detail": "User not found"}
```

部门不存在：

```json
{"detail": "Department not found"}
```

### Response 400

工号已存在：

```json
{"detail": "worker_id already exists"}
```

---

## PATCH /users/department

批量更新用户的部门分配。

### Request Body

```json
{
  "user_ids": [10, 11, 12],
  "department_id": 2
}
```

### Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `user_ids` | array[int] | Yes | 要更新的用户 ID 列表 |
| `department_id` | integer\|null | No | 目标部门 ID，`null` 表示移除部门分配 |

### Notes

- 使用 `department_id: null` 或不提供该字段来移除用户的部门分配
- 如果指定 `department_id`，部门必须存在
- `user_ids` 数组不能为空

### Response 200

```json
{
  "updated": 3
}
```

返回更新的用户数量。

### Response 400

`user_ids` 为空：

```json
{"detail": "user_ids is required"}
```

### Response 404

```json
{"detail": "Department not found"}
```

---

## Examples

### 更新单个用户的部门

```http
PATCH /users/10
Content-Type: application/json

{
  "department_id": 2
}
```

### 移除用户的部门分配

```http
PATCH /users/10
Content-Type: application/json

{
  "department_id": null
}
```

### 更新用户工号

```http
PATCH /users/10
Content-Type: application/json

{
  "worker_id": "W001"
}
```

### 清除用户工号

```http
PATCH /users/10
Content-Type: application/json

{
  "worker_id": ""
}
```

或

```http
PATCH /users/10
Content-Type: application/json

{
  "worker_id": null
}
```

### 批量分配部门

```http
PATCH /users/department
Content-Type: application/json

{
  "user_ids": [10, 11, 12],
  "department_id": 2
}
```

### 批量移除部门分配

```http
PATCH /users/department
Content-Type: application/json

{
  "user_ids": [10, 11, 12],
  "department_id": null
}
```

---

## Validation Rules

### worker_id

- 必须在所有用户中唯一
- 空字符串自动转换为 `null`
- 不能将已使用的 `worker_id` 分配给其他用户

### department_id

- 必须是有效的部门 ID
- `null` 表示无部门

### user_ids（批量更新）

- 不能为空数组
- 所有用户 ID 必须存在
