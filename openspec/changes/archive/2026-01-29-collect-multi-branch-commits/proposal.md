## Why

当前定时采集仅支持单分支，无法覆盖同一仓库由多个部门分别维护不同分支的实际场景。

## What Changes

- 配置字段改为 `branches` 数组，允许为同一仓库配置多个分支
- 采集任务按配置的多个分支分别拉取并汇总 commit

## Capabilities

### New Capabilities
- `multi-branch-commit-collection`: 支持按配置的多个分支采集并合并 commit 数据

### Modified Capabilities

## Impact

- `config/` 结构与校验逻辑
- commit 采集器与调度器分支遍历逻辑
- 相关测试用例与文档说明

## Non-goals

- 不调整 GitLab API 客户端能力
- 不改变现有 commit 过滤规则与统计口径
