# Commit Collection Spec

## Overview

系统从 GitLab 提交中采集代码变更，并以 add-only 口径生成可持久化的提交统计数据，供后续指标计算与 AI 匹配使用。

## Requirements

### Requirement: RC-001 GitLab 仓库连接
系统 MUST 使用配置中的 `gitlab.base_url` 与 `gitlab.token` 访问 GitLab API。

#### Scenario: 成功连接目标仓库
- **WHEN** 传入有效的仓库 URL
- **THEN** 系统可解析并获取对应 `project_id`

### Requirement: RC-002 增量采集
系统 MUST 支持按提交集合进行增量处理，并跳过已入库的提交。

#### Scenario: 已存在提交跳过
- **WHEN** `commit_sha` 已在 `commit_stats` 中存在
- **THEN** 系统跳过该提交并不重复入库

### Requirement: RC-003 提交过滤
系统 MUST 过滤无效提交。

#### Scenario: 过滤条件生效
- **WHEN** 提交为空 SHA、合并提交或被回滚提交
- **THEN** 系统跳过该提交

### Requirement: RC-004 Diff 过滤
系统 MUST 对文件变更应用过滤规则。

#### Scenario: 过滤无效 diff
- **WHEN** diff 属于重命名空变更、文件移动噪音或被排除扩展名
- **THEN** 系统不计入该 diff 统计

### Requirement: RC-006 行变更统计
系统 MUST 仅统计新增代码行，并保留新增行内容用于 AI 匹配。

#### Scenario: 仅统计新增行
- **WHEN** 解析提交 diff
- **THEN** 系统仅基于 `+` 行计算 `additions`

#### Scenario: 删除行不参与统计
- **WHEN** diff 包含 `-` 行
- **THEN** 系统不累计删除行

### Requirement: RC-007 用户识别与创建
系统 MUST 根据提交作者信息建立用户映射。

#### Scenario: 按作者信息映射用户
- **WHEN** 处理提交作者信息
- **THEN** 系统按 email/name 生成稳定用户标识并复用或创建用户

### Requirement: RC-008 提交统计存储
系统 MUST 以 add-only 口径存储提交统计。

#### Scenario: 写入提交记录
- **WHEN** 处理有效提交
- **THEN** 系统写入 `repo_id`、`user_id`、`commit_sha`、`committed_at`、`additions`、`files_changed`、`message`

#### Scenario: 保留新增行内容
- **WHEN** 提交存在新增代码
- **THEN** 系统保留新增行文本用于 AI 匹配

### Requirement: RC-009 日聚合统计
系统 MUST 同步更新 `DailyStat` 的 add-only 聚合。

#### Scenario: 聚合新增与提交次数
- **WHEN** 新提交写入成功
- **THEN** 系统按 `repo_id`、`user_id`、`day` 累加 `added` 与 `commits_count`
