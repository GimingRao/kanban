# Commit Collection Spec

## Overview

系统从 GitLab 提交中采集代码变更，并以 add-only 口径生成可持久化的提交统计数据，供后续指标计算与 AI 匹配使用。

## Requirements

### Requirement: RC-001 GitLab 仓库连接
系统 MUST 从仓库级 `repos[].web_url` 推导 GitLab 实例地址，并结合仓库级 `repos[].token` 访问 GitLab API。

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
系统 MUST 统计"有效新增代码行"，并保留新增行内容用于 AI 匹配。有效新增定义为：在单文件 diff 内，规范化后等价的 `-` 行与 `+` 行先按出现次数抵消，再统计剩余 `+` 行；且注释过滤 MUST 同时覆盖单行注释与多行注释块。

#### Scenario: 仅统计抵消后的有效新增行
- **WHEN** 解析提交 diff
- **THEN** 系统基于"单文件内 `+/-` 规范化抵消后剩余的 `+` 行"计算 `additions`

#### Scenario: 空白等价替换不计入新增
- **WHEN** 同一文件 diff 中存在 `-aaa` 与 `+   aaa`（或 tab/空格等价形式）
- **THEN** 该替换对 `additions` 的净贡献为 0

#### Scenario: 内容变化替换计入新增
- **WHEN** 同一文件 diff 中存在 `-aaa` 与 `+aab`
- **THEN** 系统将该变化按 1 行有效新增计入 `additions`

#### Scenario: 重复行按多重集抵消
- **WHEN** 同一文件 diff 中规范化后 `+` 行出现次数大于对应 `-` 行出现次数
- **THEN** 系统仅将超出次数计入 `additions`

#### Scenario: 多行注释块不计入新增
- **WHEN** diff 新增行位于同一语言的多行注释块内部
- **THEN** 系统不将该内容计入 `additions`

### Requirement: RC-007 用户识别与创建
系统 MUST 根据提交作者信息建立用户映射。

#### Scenario: 按作者信息映射用户
- **WHEN** 处理提交作者信息
- **THEN** 系统按 email/name 生成稳定用户标识并复用或创建用户

### Requirement: RC-008 提交统计存储
系统 MUST 以 add-only 口径存储提交统计，且 `additions` 字段 MUST 表示按 RC-006 规则计算后的有效新增行数。

#### Scenario: 写入提交记录
- **WHEN** 处理有效提交
- **THEN** 系统写入 `repo_id`、`user_id`、`commit_sha`、`committed_at`、`additions`、`files_changed`、`message`

#### Scenario: additions 使用有效新增语义
- **WHEN** 提交包含空白等价替换
- **THEN** 写入 `commit_stats.additions` 时不将该替换计入新增

#### Scenario: 保留新增行内容
- **WHEN** 提交存在新增代码
- **THEN** 系统保留新增行文本用于 AI 匹配

### Requirement: RC-009 日聚合统计
系统 MUST 同步更新 `DailyStat` 的 add-only 聚合，且 `DailyStat.added` MUST 聚合 RC-006 定义的有效新增行。

#### Scenario: 聚合新增与提交次数
- **WHEN** 新提交写入成功
- **THEN** 系统按 `repo_id`、`user_id`、`day` 累加 `added` 与 `commits_count`

#### Scenario: 空白等价替换不放大日新增
- **WHEN** 当日提交仅包含空白等价替换
- **THEN** 该提交不会增加 `DailyStat.added`

### Requirement: RC-010 双层防重约束
系统 MUST 在提交入库阶段同时应用 `commit_sha` 唯一约束与 `patch_fingerprint` 唯一约束。

#### Scenario: SHA 重复提交
- **WHEN** 待入库提交的 `commit_sha` 已存在
- **THEN** 系统跳过该提交且不重复写入 `commit_stats`

#### Scenario: Patch 指纹重复提交
- **WHEN** 待入库提交在同一仓库内的 `patch_fingerprint` 已存在
- **THEN** 系统跳过该提交且不重复更新 `daily_stats`

### Requirement: RC-011 Patch 指纹生成规则
系统 MUST 基于过滤后新增内容生成稳定的 `patch_fingerprint`。

#### Scenario: 指纹输入一致
- **WHEN** 两个提交在同一仓库内具有一致的标准化新增内容与文件路径集合
- **THEN** 系统生成相同的 `patch_fingerprint`

#### Scenario: 指纹输入不一致
- **WHEN** 两个提交在标准化新增内容或文件路径集合上存在差异
- **THEN** 系统生成不同的 `patch_fingerprint`

### Requirement: RC-012 Rebase 与 Cherry-pick 去重
系统 MUST 将 rebase 与 cherry-pick 产生的新 SHA 纳入双层防重逻辑处理。

#### Scenario: Rebase 产生新 SHA 但内容重复
- **WHEN** rebase 后提交 `commit_sha` 不同但 `patch_fingerprint` 已存在
- **THEN** 系统将该提交视为重复并跳过入库

#### Scenario: Cherry-pick 重复补丁
- **WHEN** cherry-pick 提交在同一仓库中命中已存在 `patch_fingerprint`
- **THEN** 系统将该提交视为重复并跳过入库
