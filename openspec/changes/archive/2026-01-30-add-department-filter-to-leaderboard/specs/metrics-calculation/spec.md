# Metrics Calculation Spec - Delta

## MODIFIED Requirements

### RM-003: 排行榜查询
系统必须提供按用户维度的贡献排行榜：

**API**: `GET /repos/{repo_id}/leaderboard`

**参数**:
- `repo_id`: 仓库 ID（`-1` 表示所有仓库）
- `months`: 时间窗口月数（1-12，默认 1）
- `limit`: 返回条数（1-100，默认 20）
- `sort`: 排序字段（`net`|`added`|`commits`|`per_workday`，默认 `net`）
- `year`, `month`: 可选的锚点月份
- `department_id`: 部门 ID（可选，**新增**）
  - `null` 或不传: 返回所有用户
  - `-1`: 仅返回未分配部门的用户
  - 正整数: 仅返回指定部门的用户

**返回数据**:
- 排名列表：`rank`, `user_id`, `name`, `username`, `commits`, `lines_added`, `lines_removed`, `net_lines`
- 工作日指标：`workdays`, `added_per_workday`, `removed_per_workday`
- **新增部门信息**: `department_id`, `department_name`

#### Scenario: 按部门过滤排行榜
- **WHEN** 调用 `/repos/1/leaderboard?department_id=2`
- **THEN** 仅返回属于部门 ID 为 2 的用户排行榜数据
- **AND** 每个用户记录包含 `department_id` 和 `department_name` 字段

#### Scenario: 查询未分配部门用户
- **WHEN** 调用 `/repos/1/leaderboard?department_id=-1`
- **THEN** 仅返回未分配部门的用户
- **AND** 每个用户记录的 `department_id` 为 `null`，`department_name` 为 `null`

#### Scenario: 不传 department_id 返回所有用户
- **WHEN** 调用 `/repos/1/leaderboard` 不传 `department_id`
- **THEN** 返回所有用户的排行榜数据
- **AND** 已分配部门用户的记录包含正确的部门信息
- **AND** 未分配部门用户的记录中 `department_id` 和 `department_name` 为 `null`
