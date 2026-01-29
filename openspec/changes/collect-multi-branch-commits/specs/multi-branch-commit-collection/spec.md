## ADDED Requirements

### Requirement: 配置支持多个分支
系统 SHALL 允许仓库配置使用 `branches` 数组来指定多个分支。当 `branches` 被提供时，系统 MUST 忽略 `branch`。

#### Scenario: 读取包含 branches 的配置
- **WHEN** 仓库配置包含 `branches: ["main", "release"]`
- **THEN** 系统为该仓库加载两个分支

### Requirement: 按分支采集提交
系统 SHALL 为仓库配置的每个分支分别采集 commit。

#### Scenario: 多分支采集调度
- **WHEN** 仓库配置指定了多个分支
- **THEN** 调度器为每个分支创建采集任务

### Requirement: 跨分支提交去重
系统 MUST 在合并多分支采集结果时按 `commit_sha` 去重。

#### Scenario: 同一提交存在于两个分支
- **WHEN** 两个分支返回相同的 `commit_sha`
- **THEN** 系统只保存一条 commit 记录
