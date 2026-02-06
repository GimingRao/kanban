# Metrics Calculation Spec

## Overview

系统基于提交与日聚合数据提供 add-only 指标查询接口。

## Requirements

### Requirement: RM-001 月度指标查询
系统 MUST 提供 add-only 月度指标查询，且所有与新增行相关字段 MUST 基于有效新增语义（即不包含空白等价替换造成的伪新增）。

#### Scenario: 返回 add-only 月度字段
- **WHEN** 调用 `GET /repos/{repo_id}/metrics/monthly`
- **THEN** 响应包含 `month`、`total_added`、`commits`、`active_users`、`workdays`、`avg_per_person`、`avg_per_day`

#### Scenario: 不返回删除与净增字段
- **WHEN** 返回月度指标
- **THEN** 响应不包含 `total_deleted` 与 `net_lines`

#### Scenario: 月度新增遵循有效新增语义
- **WHEN** 数据窗口内仅存在空白等价替换型提交
- **THEN** `total_added` 不因该类替换而增加

### Requirement: RM-003 排行榜查询
系统 MUST 提供 add-only 用户排行榜，且 `lines_added` 与 `added_per_workday` MUST 基于有效新增语义。

#### Scenario: 返回 add-only 排行字段
- **WHEN** 调用 `GET /repos/{repo_id}/leaderboard`
- **THEN** 响应项包含 `commits`、`lines_added`、`added_per_workday` 及用户信息

#### Scenario: 删除相关字段移除
- **WHEN** 返回排行榜
- **THEN** 响应不包含 `lines_removed`、`removed_per_workday`、`net_lines`

#### Scenario: 排行新增不受空白等价替换放大
- **WHEN** 用户提交主要由空白等价替换构成
- **THEN** 该用户的 `lines_added` 不因该类替换被抬高

### Requirement: RM-004 汇总查询
系统 MUST 提供 add-only totals 查询，且 `total_added` MUST 基于有效新增语义。

#### Scenario: 返回 add-only totals
- **WHEN** 调用 `GET /repos/{repo_id}/totals`
- **THEN** 响应包含 `total_added`、`commits`、`active_users`

#### Scenario: totals 新增语义一致
- **WHEN** 仓库提交包含空白等价替换
- **THEN** `total_added` 不将该类替换计为新增

### Requirement: RM-005 用户提交明细
系统 MUST 提供 add-only 的用户提交明细，且 `additions` 字段 MUST 表示有效新增行数。

#### Scenario: 返回 add-only 提交字段
- **WHEN** 调用 `GET /repos/{repo_id}/users/{user_id}/commits`
- **THEN** 每条提交包含 `commit_sha`、`committed_at`、`additions`、`files_changed`、`message`

#### Scenario: 删除字段移除
- **WHEN** 返回用户提交明细
- **THEN** 每条提交不包含 `deletions`

#### Scenario: 提交明细新增语义一致
- **WHEN** 单个提交仅包含空白等价替换
- **THEN** 该提交的 `additions` 为 0
