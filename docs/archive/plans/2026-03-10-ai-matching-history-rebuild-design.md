# AI 匹配规则变更后的历史数据重算设计

## 背景

当前系统在 GitLab commit 入库时执行 AI 匹配：

- webhook 入口：`app/domain/webhook/service.py`
- commit 入库与统计：`app/domain/processor/service.py`
- AI 匹配逻辑：`app/domain/ai_code_matching/matcher.py`

现有流程中，`AICodeLine` 会在匹配过程中被删除，`AICodeRecord.status` 会被推进为 `partially_matched` 或 `fully_matched`。此外，`app/domain/ai_code_cleanup/cleaner.py` 会按保留期删除历史 AI 记录。

这导致当 AI 匹配规则发生变化时，系统无法直接对历史数据重新执行完整匹配：部分历史 `AICodeLine` 已被消费，部分 `AICodeRecord` 已进入终态，甚至部分历史记录已被清理。

本设计的目标是提供一个脚本能力，使系统在 AI 匹配规则调整后，可以对历史数据执行可控的重算，并让排行榜、统计指标、用户维度聚合自动反映新的结果。

## 问题定义

本次需要解决的问题包括：

1. 当 AI 匹配规则变化后，如何对历史 commit 重新执行匹配。
2. 如何恢复 matcher 所依赖的输入状态（`AICodeLine` 与 `AICodeRecord.status`）。
3. 如何避免未来再次因清理流程导致历史数据无法重算。
4. 如何让排行榜、趋势指标、用户维度聚合自动得到更新，而不额外引入新的汇总表。

## 当前架构结论

### 1. 历史 AI 事实源

当前系统中，长期保存且可用于重建 AI 输入的原始事实是：

- `AICodeRecord.diff_content`

`AICodeLine` 不是长期事实，而是从 `diff_content` 提取出的匹配索引；`status` 也不是事实，而是匹配过程状态。

### 2. 排行榜与指标的刷新方式

排行榜、趋势指标、用户维度聚合当前并没有单独的持久化汇总表，而是查询时从以下数据实时聚合：

- `commit_stats`
- `daily_stats`
- 部门/用户关系

其中 AI 相关指标主要依赖 `CommitStat.ai_generated_lines`。因此，只要重算后正确回写 `CommitStat.ai_generated_lines`，上层接口会自动反映新的结果。

### 3. 当前阻塞点

- `AICodeLine` 在匹配时会被删除。
- `AICodeRecord.status` 会进入终态，影响后续匹配查询。
- cleaner 会删除历史 `AICodeRecord`，破坏重算能力。
- `CommitStat` 当前不保存 diff，因此历史 commit 重算时需要重新获取 commit diff。

## 设计目标

实现一个离线脚本，支持在 AI 匹配规则变化后重算历史数据，并满足以下要求：

- 支持 `--all` 全量重算
- 支持 `--since/--until` 按时间范围重算
- 可选按仓库过滤，便于局部验证
- 在重算前恢复 matcher 输入状态
- 重算后自动影响排行榜、趋势、用户聚合
- 提供 dry-run 能力
- 具备批处理能力，避免长事务与大批量内存占用

## 方案选择

最终采用的方案为：

**以 `AICodeRecord.diff_content` 作为可重建事实源，重建 `AICodeLine`，重置 `AICodeRecord.status`，再对历史 `CommitStat` 重新执行 AI 匹配。**

不依赖 Kafka 历史 replay，也不依赖重新采集外部 AI 事件。

## 脚本设计

建议新增脚本：

- `scripts/rebuild_ai_matching.py`

### 参数设计

建议支持以下参数：

- `--all`：重算全部历史数据
- `--since <ISO8601>`：重算起始时间
- `--until <ISO8601>`：重算结束时间
- `--repo-id <id>`：仅处理指定仓库
- `--repo-key <key>`：仅处理指定仓库（与 `repo-id` 二选一即可）
- `--record-batch-size <N>`：AI record 重建批次大小
- `--commit-batch-size <N>`：commit 重算批次大小
- `--dry-run`：只统计影响范围，不执行落库

### 参数约束

- `--all` 与 `--since/--until` 互斥
- 未传 `--all` 时，至少要求传入 `--since` 或 `--until`
- `repo-id` / `repo-key` 为可选过滤条件

## 执行流程

脚本分为 4 个阶段。

### 阶段 1：确定重算范围

根据参数筛选出目标数据范围：

- `AICodeRecord.timestamp`
- `CommitStat.committed_at`

如果指定仓库，则同时限制对应 repo。

此阶段需要输出影响统计：

- 目标 `AICodeRecord` 数量
- 目标 `CommitStat` 数量
- 预计涉及的仓库数量

若为 `dry-run`，执行到此即可输出结果并退出。

### 阶段 2：重建 AI 匹配输入状态

对目标范围内的 `AICodeRecord` 执行：

1. 删除这些 record 当前关联的 `AICodeLine`
2. 使用 `diff_content` 重新提取 added lines
3. 重新写入新的 `AICodeLine`
4. 将 `AICodeRecord.status` 重置为 `pending`

该阶段的目标是恢复 matcher 初始输入。

#### 实现建议

优先复用 `app/domain/ai_code_consumer/storage.py` 中已有的 added lines 提取与 line normalization 规则，避免脚本与正式链路行为不一致。

如有必要，可抽出共享函数供脚本与 consumer 共用，而不是在脚本中复制规则。

### 阶段 3：清零旧结果并重新匹配历史 commit

对目标范围内的 `CommitStat` 执行：

1. 先将 `ai_generated_lines` 置为 `0`
2. 分批加载 commit
3. 为每个 commit 准备 diff
4. 调用现有 matcher 执行匹配
5. 回写新的 `ai_generated_lines`

#### commit diff 获取策略

由于 `CommitStat` 表不保存 diff 内容，脚本需要基于：

- `CommitStat.commit_sha`
- `CommitStat.repo_id -> Repo.web_url`
- 配置中的 GitLab token

重新向 GitLab 拉取对应 commit diff。

如遇以下情况，应记录并跳过：

- 仓库配置缺失
- 仓库 token 不可用
- commit diff 已无法从 GitLab 获取

### 阶段 4：输出结果摘要

脚本结束时输出：

- 重建的 `AICodeRecord` 数量
- 重建的 `AICodeLine` 数量
- 重置状态的记录数量
- 重算的 commit 数量
- 成功拉取 diff 的 commit 数量
- 被跳过的 commit 数量及原因分类
- 最终匹配出的 AI line 总数

## cleaner 的处理策略

### 短期策略

不建议第一步直接删除 `app/domain/ai_code_cleanup/cleaner.py` 文件。

建议先：

- 停用 cleaner 的调度入口或调用入口
- 停止继续删除历史 `AICodeRecord`

这样可以在不扩大改动面的情况下，先确保历史重算能力不再继续被破坏。

### 中期策略

待重算脚本与新流程稳定后，再评估：

- 是否彻底移除 cleaner 模块
- 是否保留但仅用于特殊人工维护场景

## 数据一致性要求

脚本执行后，应满足：

1. 目标范围内 `AICodeRecord.status` 已按照新匹配结果重新推进
2. 目标范围内 `AICodeLine` 已从 `diff_content` 重新生成
3. 目标范围内 `CommitStat.ai_generated_lines` 已由新规则重算
4. 排行榜、趋势、用户维度聚合查询自动反映新结果

## 事务与批处理建议

为避免长事务与锁范围过大，建议：

- `AICodeRecord/AICodeLine` 重建按 batch 提交
- `CommitStat` 重算按 batch 提交
- 每个 batch 独立提交并输出进度日志

这样即使中途失败，也只需从失败位置继续，不必全量回滚。

## 验证方案

### 1. 小范围验证

先使用单仓库、小时间范围验证，例如最近 3 天或最近 7 天：

- 执行脚本前记录 leaderboard / metrics 返回值
- 执行脚本后再次查询并比对差异

### 2. 数据层验证

重点检查：

- `AICodeRecord.status` 是否已按预期重置并重新推进
- `AICodeLine` 是否与 `diff_content` 一致
- `CommitStat.ai_generated_lines` 是否被刷新

### 3. 接口回归

重点回归：

- leaderboard 接口
- metrics trend 接口
- 用户维度相关接口

## 非目标

本设计暂不包含：

- 新增永久汇总表
- 通过 Kafka replay 恢复历史 AI 事件
- 改造为在线 API 触发重算任务
- 重新设计 AI 匹配算法本身

## 决策日志

| 决策 | 结论 | 原因 |
|------|------|------|
| 历史重算入口 | 使用离线脚本 | 符合当前需求，风险低于在线任务 |
| 历史 AI 事实源 | `AICodeRecord.diff_content` | 当前系统中最稳定可重建的原始数据 |
| AICodeLine 处理方式 | 删除后重建 | 其本质是可派生索引，不应视为长期事实 |
| AICodeRecord.status 处理方式 | 重置为 `pending` 后重新推进 | 当前 matcher 仅处理 `pending/partially_matched` |
| cleaner 处理方式 | 先停用入口，后续再决定是否删除代码 | 先控制行为，再控制代码，降低改动风险 |
| 排行榜/指标刷新 | 依赖查询时聚合自动反映 | 当前无独立持久化汇总表 |

## 后续建议

完成脚本后，可以继续评估两项后续优化：

1. 将 AI line 重建逻辑抽成共享 service，避免 consumer 与脚本各自维护一套规则。
2. 长期将 `AICodeRecord` 明确定位为不可变事实表，避免再引入会破坏历史重算能力的自动清理机制。
