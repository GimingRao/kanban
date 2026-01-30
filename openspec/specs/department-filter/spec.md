# Department Filter Spec

## Overview

为排行榜和指标查询接口提供按部门过滤用户数据的能力，支持部门维度的代码贡献分析。

## ADDED Requirements

### Requirement: 按部门过滤排行榜
系统必须支持按部门过滤用户贡献排行榜：

**API**: `GET /repos/{repo_id}/leaderboard`

**新增参数**:
- `department_id`: 部门 ID（可选）
  - `null` 或不传: 返回所有用户（包含未分配部门的用户）
  - `-1`: 仅返回未分配部门的用户
  - 正整数: 返回指定部门**及其所有子部门**的用户

**返回数据新增字段**:
- `department_id`: 用户所属部门 ID（未分配时为 `null`）
- `department_name`: 部门名称（未分配时为 `null`）

#### Scenario: 查询所有部门用户的排行榜
- **WHEN** 调用 `/repos/{repo_id}/leaderboard` 不传 `department_id` 参数
- **THEN** 返回所有用户的排行榜数据（包含已分配和未分配部门的用户）

#### Scenario: 查询指定部门及其子部门的排行榜
- **WHEN** 调用 `/repos/{repo_id}/leaderboard` 传递 `department_id=2`
- **THEN** 返回属于部门 ID 为 2 **及其所有子部门**的用户排行榜数据
- **AND** 返回的用户的 `department_id` 为部门 2 或其任何子部门的 ID
- **AND** 每个用户的 `department_name` 为其所属部门的名称

#### Scenario: 查询未分配部门用户的排行榜
- **WHEN** 调用 `/repos/{repo_id}/leaderboard` 传递 `department_id=-1`
- **THEN** 仅返回未分配部门的用户排行榜数据
- **AND** 每个用户的 `department_id` 为 `null`，`department_name` 为 `null`

#### Scenario: 部门不存在时返回空结果
- **WHEN** 调用 `/repos/{repo_id}/leaderboard` 传递一个不存在的 `department_id`
- **THEN** 返回空的排行榜列表
- **AND** 不抛出错误

### Requirement: 排行榜返回用户部门信息
排行榜返回的每条记录必须包含用户所属部门信息：

**返回数据**:
- `department_id`: 部门 ID（`null` 表示未分配）
- `department_name`: 部门名称（`null` 表示未分配）

#### Scenario: 已分配部门的用户返回部门信息
- **WHEN** 用户属于某个部门
- **THEN** 返回的记录中 `department_id` 为部门 ID
- **AND** `department_name` 为部门名称

#### Scenario: 未分配部门的用户返回 null
- **WHEN** 用户未分配任何部门
- **THEN** 返回的记录中 `department_id` 为 `null`
- **AND** `department_name` 为 `null`

## Constraints

### C-001: 部门 ID 特殊值
- `department_id = -1`: 表示未分配部门的用户
- `department_id = null` 或不传: 表示不过滤，返回所有用户

### C-002: 级联部门
- `department_id` 过滤匹配指定部门及其所有子部门的用户
- 子部门通过 `Department.path` 字段的前缀匹配确定（如 "1/2/%" 匹配部门 1/2/ 的所有子部门）

## Dependencies

- `User.department_id` 字段已存在
- `Department` 表包含部门信息
- `get_repo_leaderboard` 函数需要支持部门过滤逻辑

## Non-goals

- 不影响其他 metrics 接口（如 `/repos/{repoId}/totals`、`/repos/{repoId}/metrics/monthly`）
