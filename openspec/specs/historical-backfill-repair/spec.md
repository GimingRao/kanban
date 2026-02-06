# Historical Backfill Repair Spec

## Overview

系统提供人工触发的历史回补能力，用于在不影响实时 webhook 游标的前提下，按时间窗口补充历史提交数据。

## Requirements

### Requirement: HB-001 历史回补入口与时间窗口
系统 MUST 提供可显式触发的历史回补入口，并支持按时间窗口回补提交数据。

#### Scenario: 默认回补一年前至今
- **WHEN** 运维人员执行回补脚本且未指定 `since`
- **THEN** 系统按“当前时间往前 365 天”作为回补起点执行

#### Scenario: 指定回补起点
- **WHEN** 运维人员通过参数指定 `since`
- **THEN** 系统以该时间作为回补起点执行并覆盖默认值

### Requirement: HB-002 回补流程与实时游标隔离
系统 MUST 保证历史回补不推进实时采集游标状态。

#### Scenario: 回补完成后不更新 JobState
- **WHEN** 回补任务处理完成
- **THEN** 系统不修改 `job_state.last_commit_sha` 与 `job_state.last_commit_time`

### Requirement: HB-003 回补可幂等重跑
系统 MUST 支持同一时间窗口重复执行而不重复入库。

#### Scenario: 相同窗口重复回补
- **WHEN** 对同一仓库和同一时间窗口重复执行回补
- **THEN** 系统不会新增重复的 `commit_stats` 记录

### Requirement: HB-004 回补与 webhook 口径一致
系统 MUST 复用与 webhook 采集一致的过滤与统计口径（add-only）。

#### Scenario: 回补触发的提交统计
- **WHEN** 回补任务处理提交 diff
- **THEN** 系统仅统计新增行并按相同过滤链路写入 `commit_stats` 与 `daily_stats`
