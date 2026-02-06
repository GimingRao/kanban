# GitLab Push Webhook Ingestion Spec

## Overview

系统提供 GitLab Push Webhook 接口作为 commit 采集入口。

## Requirements

### Requirement: Push Webhook 接收入口
系统 MUST 提供 `POST /webhooks/gitlab/push` 作为唯一 commit 采集触发入口。

#### Scenario: 接收 Push 事件
- **WHEN** GitLab 发送 `object_kind=push` 的 webhook 请求
- **THEN** 系统进入 push 采集流程

#### Scenario: 忽略非 Push 事件
- **WHEN** payload 的 `object_kind` 不是 `push`
- **THEN** 系统不触发 commit 采集

### Requirement: Webhook 请求体字段契约
系统 MUST 按固定字段契约解析 push webhook payload。

#### Scenario: 必需字段齐全
- **WHEN** payload 包含 `object_kind`、`project.web_url`、`ref`、`before`、`after`、`commits`、`total_commits_count`
- **THEN** 系统执行仓库映射、分支识别与采集流程

#### Scenario: 缺失关键字段
- **WHEN** payload 缺失关键字段
- **THEN** 系统返回 HTTP `400` 且不执行采集

### Requirement: 仓库与分支识别
系统 MUST 根据 `project.web_url` 与 `ref` 识别目标仓库与分支，并仅处理已配置分支。

#### Scenario: 分支命中配置
- **WHEN** payload 映射到已配置仓库，且 `ref` 对应配置分支
- **THEN** 系统处理该仓库分支的 commit 采集

#### Scenario: 分支未配置
- **WHEN** `ref` 不在配置分支列表中
- **THEN** 系统忽略该事件并返回 `202`

### Requirement: Push payload 限制下的完整采集
系统 MUST 在 `commits` 被截断或为空时保证采集完整性。

#### Scenario: 提交列表被截断
- **WHEN** `total_commits_count` 大于 `len(commits)`
- **THEN** 系统回源 GitLab API 补齐缺失提交后处理

#### Scenario: commits 为空
- **WHEN** 合法 push 事件中的 `commits` 为空
- **THEN** 系统回源 GitLab API 查询并采集范围内提交

### Requirement: Webhook 内容存储策略
系统 MUST 不持久化完整原始 webhook 请求体，仅记录结构化审计信息。

#### Scenario: 处理后记录审计信息
- **WHEN** webhook 事件处理完成
- **THEN** 系统记录事件标识、仓库、分支、处理结果与处理时间

### Requirement: RGW-001 Push 提交类型兼容处理
系统 MUST 在 push webhook 处理链路中兼容 merge、rebase、cherry-pick 三类提交形态，并按统一规则转交采集层。

#### Scenario: Merge commit 进入采集后被跳过
- **WHEN** push 事件包含 merge commit
- **THEN** 系统允许该提交进入采集流程并由采集过滤器判定为跳过

#### Scenario: Rebase commit 进入双层防重
- **WHEN** push 事件包含 rebase 产生的新 SHA 提交
- **THEN** 系统将其交由采集层执行 `commit_sha` 与 `patch_fingerprint` 双层防重

#### Scenario: Cherry-pick commit 进入双层防重
- **WHEN** push 事件包含 cherry-pick 提交
- **THEN** 系统将其交由采集层执行 `commit_sha` 与 `patch_fingerprint` 双层防重

### Requirement: RGW-002 Webhook 回放与回补一致性
系统 MUST 保证 webhook 实时采集与历史回补在重复判定口径上的一致性。

#### Scenario: webhook 重放与回补重跑
- **WHEN** 同一批变更先由 webhook 采集后又被历史回补覆盖
- **THEN** 系统通过双层防重保证最终仅保留一份有效提交记录
