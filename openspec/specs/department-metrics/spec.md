# Department Metrics Spec

## Overview

系统提供部门维度的 add-only 统计能力，支持递归子部门查询，并输出月度、人均工作日、日均三个视图。

## ADDED Requirements

### Requirement: DM-001 部门月度指标查询（Add-only）
系统 MUST 提供 `GET /departments/{department_id}/metrics/monthly`，按月份返回部门与子部门用户的新增代码指标。

#### Scenario: 返回 add-only 月度字段
- **WHEN** 调用月度接口并提供合法时间范围
- **THEN** 每月数据包含 `total_added`、`commits`、`active_users`、`workdays`、`avg_per_person`
- **AND** 汇总包含 `total_added`、`avg_per_person`
- **AND** 不包含删除或净增字段

#### Scenario: 查询未分配部门
- **WHEN** `department_id = -1`
- **THEN** 系统仅统计 `department_id IS NULL` 的用户

### Requirement: DM-002 部门时间窗口每工作日人均指标（Add-only）
系统 MUST 提供 `GET /departments/{department_id}/metrics/workdays`，返回窗口内每人每工作日新增代码指标。

#### Scenario: 返回 add-only 工作日字段
- **WHEN** 调用工作日接口并提供合法时间范围
- **THEN** 返回 `total_added`、`total_users`、`total_workdays`、`added_per_user_per_workday`
- **AND** 不包含删除相关字段

#### Scenario: 无用户或无数据返回零值
- **WHEN** 部门无用户或时间窗口内无数据
- **THEN** 返回 0 值，不返回 `null`

### Requirement: DM-003 部门月内日均指标（Add-only）
系统 MUST 提供 `GET /departments/{department_id}/metrics/daily`，返回指定月份日均新增指标。

#### Scenario: 返回 add-only 日均字段
- **WHEN** 调用日均接口
- **THEN** 返回 `total_added`、`workdays`、`added_per_day`
- **AND** 不包含删除相关字段

#### Scenario: 默认当前年月
- **WHEN** 未传 `year` 或 `month`
- **THEN** 系统使用当前年月计算

## Constraints

### Constraint: 部门范围
- 系统 MUST 统计目标部门及其所有子部门用户。
- `department_id = -1` 表示未分配部门用户。

### Constraint: 参数校验
- 系统 MUST 校验时间范围合法。
- 开始时间不得晚于结束时间。

### Constraint: 计算规则
- `avg_per_person = total_added / active_users`（active_users 为 0 时为 0）
- `added_per_user_per_workday = total_added / total_users / total_workdays`（分母为 0 时为 0）
- `added_per_day = total_added / workdays`（workdays 为 0 时为 0）

## Dependencies

- `DailyStat`：使用 `added`、`commits_count` 聚合字段
- `Department`：提供树形结构与 path 递归能力
- `User`：提供用户与部门关联
- `app.utils.workdays`：提供工作日计算

## API Endpoints

- `GET /departments/{department_id}/metrics/monthly`
- `GET /departments/{department_id}/metrics/workdays`
- `GET /departments/{department_id}/metrics/daily`
