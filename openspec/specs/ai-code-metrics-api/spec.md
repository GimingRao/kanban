# AI Code Metrics API Spec

## Overview

系统在 add-only 统计口径上扩展 AI 维度，支持在排行榜、日/月聚合、用户提交明细中返回 AI 生成代码指标。

## ADDED Requirements

### Requirement: AM-001 排行榜返回 AI 统计字段
系统 MUST 在 `GET /repos/{repo_id}/leaderboard` 返回每个用户的 AI 指标字段。

#### Scenario: 返回 AI 字段
- **WHEN** 调用排行榜接口
- **THEN** 每个用户项包含 `ai_generated_lines`、`ai_generated_ratio`、`human_generated_lines`
- **AND** 保留 add-only 字段 `lines_added`、`commits`、`added_per_workday`

#### Scenario: 无 AI 命中
- **WHEN** 用户没有 AI 匹配行
- **THEN** `ai_generated_lines = 0`
- **AND** `ai_generated_ratio = 0.0`
- **AND** `human_generated_lines = lines_added`

### Requirement: AM-002 排行榜排序支持 AI 维度
系统 MUST 支持使用 `sort` 参数按 AI 维度排序。

#### Scenario: 按 AI 行数排序
- **WHEN** `sort=ai_generated_lines`
- **THEN** 按 `ai_generated_lines` 降序返回

#### Scenario: 按 AI 占比排序
- **WHEN** `sort=ai_generated_ratio`
- **THEN** 按 `ai_generated_ratio` 降序返回

### Requirement: AM-003 用户提交明细返回 AI 统计
系统 MUST 在 `GET /repos/{repo_id}/users/{user_id}/commits` 返回每条 commit 的 AI 指标字段。

#### Scenario: 返回 AI 字段
- **WHEN** 调用用户提交明细接口
- **THEN** 每条提交包含 `ai_generated_lines`、`human_generated_lines`、`ai_ratio`
- **AND** 提交数据采用 add-only 口径，不包含 `deletions`

### Requirement: AM-004 日聚合返回 AI 统计
系统 MUST 在 `GET /repos/{repo_id}/metrics/daily` 返回每日 AI 指标字段。

#### Scenario: 返回日聚合 AI 字段
- **WHEN** 调用日聚合接口
- **THEN** 每日项包含 `ai_generated_lines`、`ai_generated_ratio`、`human_generated_lines`
- **AND** 仍使用 add-only 字段 `added`、`commits_count`

### Requirement: AM-005 月聚合返回 AI 统计
系统 MUST 在 `GET /repos/{repo_id}/metrics/monthly` 返回每月 AI 指标字段。

#### Scenario: 返回月聚合 AI 字段
- **WHEN** 调用月聚合接口
- **THEN** 每月项包含 `ai_generated_lines`、`ai_generated_ratio`、`human_generated_lines`
- **AND** 仍使用 add-only 字段 `total_added`、`commits`、`avg_per_person`、`avg_per_day`

## MODIFIED Requirements

### Requirement: AM-006 CommitStat 包含 AI 行数
系统 MUST 在 `CommitStat` 中维护 `ai_generated_lines`。

#### Scenario: 新 commit 入库默认值
- **WHEN** 新建 `CommitStat`
- **THEN** `ai_generated_lines` 默认值为 0

#### Scenario: 匹配后更新
- **WHEN** AI 匹配完成
- **THEN** 将匹配结果回写到对应 `CommitStat.ai_generated_lines`

## Constraints

### Constraint: 比例精度
- `ai_generated_ratio` 与 `ai_ratio` MUST 保留 2 位小数，范围 [0.0, 1.0]。

### Constraint: 计算规则
- `human_generated_lines = additions_or_lines_added - ai_generated_lines`
- 分母为 0 时比例必须返回 0.0。

### Constraint: 兼容 add-only
- AI 指标扩展 MUST 不引入删除行或净增字段。

## Dependencies

- `CommitStat.ai_generated_lines`
- `batch_match_and_mark_ai_lines` 匹配流程
- 现有 repo 统计查询接口

## API Endpoints

- `GET /repos/{repo_id}/leaderboard`
- `GET /repos/{repo_id}/metrics/daily`
- `GET /repos/{repo_id}/metrics/monthly`
- `GET /repos/{repo_id}/users/{user_id}/commits`
