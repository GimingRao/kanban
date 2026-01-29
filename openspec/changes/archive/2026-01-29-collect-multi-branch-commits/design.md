## Context

当前仓库配置仅支持单一 `branch`，定时采集也只按该分支拉取 commit。实际业务中同一仓库被多个部门使用、各自维护不同分支，导致现有采集无法覆盖全部提交。系统现有增量采集依赖 `JobState.last_commit_time`，且 `job_state.repo_id` 唯一，无法区分分支状态。

## Goals / Non-Goals

**Goals:**
- 支持配置同一仓库多个分支并分别采集 commit
- 按分支记录增量采集水位，避免分支间互相覆盖
- 配置语义清晰，避免单复数混淆

**Non-Goals:**
- 不调整 GitLab API 客户端能力
- 不改变现有 commit 过滤规则与统计口径

## Decisions

1) 配置字段改为 `branches`（替代 `branch`）
- 方案 A：引入新字段 `branches`（替代 `branch`）（选择）
  - 语义清晰，避免单复数混淆
- 方案 B：`branch` 支持 string | list 并在加载时归一化为 list
  - 兼容存量配置，但存在语义不一致

2) 采集状态按“仓库 + 分支”存储
- 方案 A：继续使用 repo 级 `last_commit_time`，对所有分支共享
  - 风险：某分支更新更快会导致慢分支遗漏提交
- 方案 B：`job_state` 增加 `branch` 字段，唯一约束改为 (`repo_id`, `branch`)（选择）
  - 准确记录每个分支的增量水位，避免漏采

3) 采集流程按分支遍历并合并结果
- 每个分支独立调用 GitLab commits 列表（`ref_name=branch`），使用对应 `last_commit_time` 做增量
- 合并结果时以 `commit_sha` 去重（数据库已有唯一约束）

## Risks / Trade-offs

- [API 调用次数增加] → 分支数量成倍增加请求，需关注 GitLab 速率限制与任务耗时
- [历史重复拉取] → 对于无 `JobState` 的分支首次采集量大，考虑分页与时间窗口限制
- [数据模型变更] → 新增分支维度会改变 job_state 结构

## Migration Plan

- 首版未上线，直接更新配置结构与模型定义，无需历史数据迁移
- 若需要回滚，可将采集逻辑恢复为单分支并忽略 `branch` 维度

## Open Questions

- `branches` 数组是否需要上限校验与告警？
- 当配置缺省或分支为空时，是否应回退到 GitLab 的默认分支？
