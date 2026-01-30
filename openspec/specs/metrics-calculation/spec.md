# Metrics Calculation Spec

## Overview

基于采集的提交数据和日聚合统计，计算并查询多维度的代码指标。支持按仓库、用户、时间窗口等维度提供月度日均指标，用于看板展示和绩效分析。

## Requirements

### RM-001: 月度指标查询
系统必须提供按月聚合的指标查询能力：

**API**: `GET /repos/{repo_id}/metrics/monthly`

**参数**:
- `repo_id`: 仓库 ID（`-1` 表示所有仓库）
- `months`: 查询月数（1-36，默认 12）
- `year`, `month`: 可选的锚点月份，默认为当前月份

**返回数据**:
- 每月的时间序列数据：`month`, `total_added`, `total_deleted`, `net_lines`, `commits`, `active_users`, `workdays`, `avg_per_person`, `avg_per_day`
- 汇总统计：整体的 `avg_per_person`, `avg_per_day`

### RM-002: 工作日计算
系统必须使用工作日口径计算日均指标：

1. 计算每个月的工作日数量（排除周末和法定节假日）
2. 日均新增 = 月总新增 / 工作日数
3. 日人均新增 = 月总新增 / 活跃用户数 / 工作日数

### RM-003: 排行榜查询
系统必须提供按用户维度的贡献排行榜：

**API**: `GET /repos/{repo_id}/leaderboard`

**参数**:
- `repo_id`: 仓库 ID（`-1` 表示所有仓库）
- `months`: 时间窗口月数（1-12，默认 1）
- `limit`: 返回条数（1-100，默认 20）
- `sort`: 排序字段（`net`|`added`|`commits`|`per_workday`，默认 `net`）
- `year`, `month`: 可选的锚点月份
- `department_id`: 部门 ID（可选）
  - `null` 或不传: 返回所有用户
  - `-1`: 仅返回未分配部门的用户
  - 正整数: 仅返回指定部门的用户

**返回数据**:
- 排名列表：`rank`, `user_id`, `name`, `username`, `commits`, `lines_added`, `lines_removed`, `net_lines`
- 工作日指标：`workdays`, `added_per_workday`, `removed_per_workday`
- 部门信息：`department_id`, `department_name`

### RM-004: 汇总统计查询
系统必须提供时间窗口的汇总数据：

**API**: `GET /repos/{repo_id}/totals`

**参数**:
- `repo_id`: 仓库 ID（`-1` 表示所有仓库）
- `months`: 时间窗口月数（1-12，默认 1）
- `year`, `month`: 可选的锚点月份

**返回数据**:
- `total_added`, `total_deleted`, `net_lines`, `commits`, `active_users`

### RM-005: 用户提交明细
系统必须提供指定用户的提交历史明细：

**API**: `GET /repos/{repo_id}/users/{user_id}/commits`

**参数**:
- `repo_id`: 仓库 ID（`-1` 表示所有仓库）
- `user_id`: GitLab 用户 ID
- `year`, `month`: 必需，指定查询的月份
- `page`: 页码（>= 1，默认 1）
- `page_size`: 每页条数（1-100，默认 20）

**返回数据**:
- 分页信息：`page`, `page_size`, `total`, `total_pages`
- 提交列表：`commit_sha`, `committed_at`, `additions`, `deletions`, `files_changed`, `message`
- 关联仓库：`repo_id`, `repo_name`, `repo_web_url`

### RM-006: 仓库列表
系统必须提供所有已配置仓库的列表：

**API**: `GET /repos`

**返回数据**:
- `id`, `name`, `repo_key`, `web_url`

### RM-007: 时间窗口计算
系统必须支持灵活的时间窗口计算：

1. 默认从当前月份往前回溯 N 个月
2. 支持指定锚点月份，从锚点往前回溯
3. 时间窗口为左闭右开区间：`[start, end)`

### RM-008: 全局仓库支持
当 `repo_id=-1` 时，所有查询必须跨所有仓库聚合数据。

## Constraints

### C-001: 参数验证
- `year` 和 `month` 必须成对提供或同时为空
- `repo_id=-1` 作为特殊标记表示全局查询
- 数值参数必须有合理的上下界限制

### C-002: 分页限制
用户提交明细的 `page_size` 最大为 100，防止单次返回过多数据。

### C-003: 排序规则
排行榜排序必须：
- 主排序：按指定的 `sort` 字段降序
- 次排序：当主排序相同时，按 `lines_added` 降序

### C-004: 空值处理
当某个用户或仓库在指定时间窗口无数据时，应返回空列表而非错误。

### C-005: 工作日计算
工作日计算必须排除：
- 周六、周日
- 法定节假日（需配置）

## Dependencies

- `DailyStat` 表已包含足够的聚合数据
- `utils/workdays.py` 提供工作日计算函数
- 有效的数据库会话

## Data Models

参见 `app/core/models.py`:
- `CommitStat`: 提交统计（用于明细查询）
- `DailyStat`: 日聚合统计（用于指标计算）
- `Repo`: 仓库信息
- `User`: 用户信息

## Performance Considerations

- 月度指标查询应使用 `(repo_id, user_id, day)` 索引
- 排行榜查询应限制返回条数
- 用户提交明细必须分页

## API Endpoints

- `GET /repos` - 仓库列表
- `GET /repos/{repo_id}/metrics/monthly` - 月度指标
- `GET /repos/{repo_id}/leaderboard` - 排行榜
- `GET /repos/{repo_id}/totals` - 汇总统计
- `GET /repos/{repo_id}/users/{user_id}/commits` - 用户提交明细
