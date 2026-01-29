# Organization Management Spec

## Overview

提供部门和用户的管理能力，支持树形部门结构、用户与部门的关联，以及按部门查询用户。用于组织架构管理和团队维度的数据查询。

## Requirements

### RO-001: 部门树查询
系统必须提供部门树的查询能力：

**API**: `GET /departments/tree`

**返回数据**:
- 部门列表：`id`, `name`, `parent_id`, `path`
- 按 `path` 升序排列，确保父节点在子节点之前

### RO-002: 部门创建
系统必须支持创建部门，可指定父部门：

**API**: `POST /departments`

**请求体**:
```json
{
  "name": "部门名称",
  "parent_id": 1  // 可选，不指定则创建根部门
}
```

**行为**:
1. 验证父部门存在（如果指定了 `parent_id`）
2. 创建部门记录
3. 自动生成 `path` 字段：
   - 根部门：`{id}/`
   - 子部门：`{parent.path}{id}/`

### RO-003: 部门删除
系统必须支持删除部门：

**API**: `DELETE /departments/{department_id}`

**前置检查**:
- 部门必须存在
- 部门不能有子部门（`department_has_children`）
- 部门不能有关联用户（`department_has_users`）

### RO-004: 部门用户查询
系统必须提供按部门查询用户的能力，支持查询子部门用户：

**API**: `GET /departments/{department_id}/users`

**参数**:
- `department_id`: 部门 ID
  - `-1`: 查询未分配部门的用户
  - 其他值: 查询该部门及所有子部门的用户

**行为**:
1. 对于指定部门，使用 `path LIKE '{dept.path}%'` 匹配所有子部门
2. 返回匹配部门的所有用户

**返回数据**:
- 用户列表：`id`, `gitlab_user_id`, `username`, `name`, `email`, `department_id`

### RO-005: 单个用户更新
系统必须支持更新单个用户的信息：

**API**: `PATCH /users/{user_id}`

**请求体**:
```json
{
  "name": "新名称",
  "email": "新邮箱",
  "department_id": 1  // 可选
}
```

**行为**:
1. 验证用户存在
2. 如果更新 `department_id`，验证目标部门存在
3. 仅更新提供的字段（部分更新）

### RO-006: 批量用户部门更新
系统必须支持批量更新用户的部门：

**API**: `PATCH /users/department`

**请求体**:
```json
{
  "user_ids": [1, 2, 3],
  "department_id": 1  // 可选，null 表示取消部门分配
}
```

**行为**:
1. 验证 `user_ids` 非空
2. 如果指定 `department_id`，验证目标部门存在
3. 批量更新所有指定用户的 `department_id`
4. 返回更新成功的用户数量

### RO-007: 路径生成规则
部门的 `path` 字段必须遵循以下规则：

1. 格式：`{ancestor_id1}/{ancestor_id2}/.../{current_id}/`
2. 根部门：`{id}/`
3. 子部门：继承父部门路径并追加自身 ID
4. 路径必须以 `/` 结尾

示例：
```
部门 1 (根): path = "1/"
  └─ 部门 2: path = "1/2/"
     └─ 部门 3: path = "1/2/3/"
```

## Constraints

### C-001: 部门层级
部门层级不受深度限制，但 `path` 字段长度受数据库约束（512 字符）。

### C-002: 删除约束
部门删除前必须检查：
- 不能有子部门
- 不能有关联用户

### C-003: 用户与部门关联
用户与部门的关联是可选的（`department_id` 可为 NULL）。

### C-004: 批量更新限制
批量更新部门时应考虑事务大小，避免一次更新过多用户。

### C-005: 部门名称
部门名称必须在同父节点下唯一（当前实现未强制，建议添加约束）。

## Dependencies

- 有效的数据库会话
- 部门和用户的预先创建（通过数据采集自动创建用户）

## Data Models

参见 `app/core/models.py`:
- `Department`: 部门实体
  - `id`: 主键
  - `name`: 部门名称
  - `parent_id`: 父部门 ID（外键自引用）
  - `path`: 层级路径，用于快速查询子树

- `User`: 用户实体
  - `id`: 主键
  - `gitlab_user_id`: GitLab 用户 ID
  - `username`: 用户名
  - `name`: 姓名
  - `email`: 邮箱
  - `department_id`: 所属部门 ID（外键，可为 NULL）

## API Endpoints

- `GET /departments/tree` - 获取部门树
- `POST /departments` - 创建部门
- `DELETE /departments/{department_id}` - 删除部门
- `GET /departments/{department_id}/users` - 获取部门用户
- `PATCH /users/{user_id}` - 更新单个用户
- `PATCH /users/department` - 批量更新用户部门

## Usage Notes

1. **查询子部门用户**: 使用 `path LIKE '{parent.path}%'` 可以高效查询所有子部门的用户
2. **未分配用户**: 使用 `department_id=-1` 查询未分配部门的用户
3. **部门树构建**: 前端可根据 `parent_id` 和 `path` 字段构建树形结构
