# Scheduling Spec

## Overview

系统保留调度器基础能力，但不再通过定时任务触发 commit 采集；commit 采集改为 webhook 事件驱动。

## Requirements

### Requirement: RS-001 调度器构建
系统 MUST 支持调度器初始化，但不再注册定时 commit 采集任务。

#### Scenario: 启动时不注册 commit 扫描任务
- **WHEN** 系统启动并构建调度器
- **THEN** 系统不创建仓库级的定时 commit 扫描 job

### Requirement: RS-003 采集触发方式
系统 MUST 将 commit 采集触发源改为 webhook 事件。

#### Scenario: 收到有效 push webhook
- **WHEN** push webhook 通过鉴权与幂等校验
- **THEN** 系统触发对应仓库分支的提交采集

#### Scenario: 无 webhook 事件
- **WHEN** 没有新的 push webhook 请求
- **THEN** 系统不主动执行 commit 采集

### Requirement: RS-004 状态维护
系统 MUST 在 webhook 驱动模式下维护 `JobState` 分支状态。

#### Scenario: 采集完成后更新状态
- **WHEN** 某仓库分支采集完成
- **THEN** 系统更新 `last_commit_sha`、`last_commit_time`、`updated_at`
