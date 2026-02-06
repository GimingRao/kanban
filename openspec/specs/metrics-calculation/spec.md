# Metrics Calculation Spec

## Overview

系统基于提交与日聚合数据提供 add-only 指标查询接口。

## Requirements

### Requirement: RM-001 月度指标查询
系统 MUST 提供 add-only 月度指标查询。

#### Scenario: 返回 add-only 月度字段
- **WHEN** 调用 `GET /repos/{repo_id}/metrics/monthly`
- **THEN** 响应包含 `month`、`total_added`、`commits`、`active_users`、`workdays`、`avg_per_person`、`avg_per_day`

#### Scenario: 不返回删除与净增字段
- **WHEN** 返回月度指标
- **THEN** 响应不包含 `total_deleted` 与 `net_lines`

### Requirement: RM-003 排行榜查询
系统 MUST 提供 add-only 用户排行榜。

#### Scenario: 返回 add-only 排行字段
- **WHEN** 调用 `GET /repos/{repo_id}/leaderboard`
- **THEN** 响应项包含 `commits`、`lines_added`、`added_per_workday` 及用户信息

#### Scenario: 删除相关字段移除
- **WHEN** 返回排行榜
- **THEN** 响应不包含 `lines_removed`、`removed_per_workday`、`net_lines`

### Requirement: RM-004 汇总查询
系统 MUST 提供 add-only totals 查询。

#### Scenario: 返回 add-only totals
- **WHEN** 调用 `GET /repos/{repo_id}/totals`
- **THEN** 响应包含 `total_added`、`commits`、`active_users`

### Requirement: RM-005 用户提交明细
系统 MUST 提供 add-only 的用户提交明细。

#### Scenario: 返回 add-only 提交字段
- **WHEN** 调用 `GET /repos/{repo_id}/users/{user_id}/commits`
- **THEN** 每条提交包含 `commit_sha`、`committed_at`、`additions`、`files_changed`、`message`

#### Scenario: 删除字段移除
- **WHEN** 返回用户提交明细
- **THEN** 每条提交不包含 `deletions`
