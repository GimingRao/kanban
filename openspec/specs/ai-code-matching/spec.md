# AI Code Matching Spec

## Overview

AI 代码行级别匹配逻辑，将 commit diff 中的新增行与 AI 记录进行批量匹配，支持标准化内容匹配和批处理优化。

## ADDED Requirements

### Requirement: AM-001: 批量匹配触发
系统必须在处理 commit 统计时触发 AI 代码行匹配。

#### Scenario: 处理单个 commit
- **WHEN** 创建或更新 `CommitStat` 记录
- **THEN** 系统触发 AI 行匹配流程

#### Scenario: 批量处理多个 commits
- **WHEN** 批量处理多个 `CommitStat` 记录
- **THEN** 系统使用批量匹配函数

### Requirement: AM-002: 用户/仓库分组
系统必须按 `(worker_id, repo_id)` 对 commits 进行分组，每组共享查询的 AI 记录。

#### Scenario: 按用户和仓库分组
- **WHEN** 批量处理多个 commits
- **THEN** 系统按 `(worker_id, repo_id)` 分组
- **AND** 相同用户和仓库的 commits 归为一组

### Requirement: AM-003: 批量查询 AI 记录
系统必须批量查询每组对应的 AI 记录，基于以下条件：
- `worker_id` 匹配
- `repo_id` 匹配
- `file_path` 在该组 commits 涉及的文件中
- `timestamp` 在 30 天时间窗口内

#### Scenario: 查询组内的 AI 记录
- **WHEN** 查询某一组的 AI 记录
- **THEN** 系统查询该组所有 commits 涉及的文件
- **AND** 只返回 30 天内的记录
- **AND** 返回所有匹配的 `AICodeLine` 记录

#### Scenario: 处理无 worker_id 的用户
- **WHEN** 用户的 `worker_id` 为 NULL
- **THEN** 系统跳过该 commit 的匹配
- **AND** `ai_generated_lines` 设置为 0

### Requirement: AM-004: Commit Diff 解析
系统必须从 commit 的 diff 内容中提取所有新增行。

#### Scenario: 解析标准 diff
- **WHEN** commit diff 包含新增行（`+` 开头）
- **THEN** 系统提取所有以 `+` 开头的非空行
- **AND** 去除 `+` 前缀

#### Scenario: 过滤 diff 元数据
- **WHEN** diff 包含元数据行（如 `+++`, `---`, `@@`）
- **THEN** 系统忽略这些行
- **AND** 不计入匹配

### Requirement: AM-005: 行内容标准化匹配
系统必须对 commit 新增行进行标准化处理，与 AI 行的标准化内容进行精确匹配。

#### Scenario: 标准化并匹配
- **WHEN** commit 新增行与 AI 行标准化后内容相同
- **THEN** 系统判定为匹配
- **AND** 累加匹配计数

#### Scenario: 处理 tab vs 空格差异
- **WHEN** commit 新增行使用 tab 缩进，AI 行使用空格缩进
- **THEN** 系统标准化后进行匹配
- **AND** tab 转换为 4 个空格后比较

#### Scenario: 处理行尾空白差异
- **WHEN** commit 新增行与 AI 行仅行尾空白不同
- **THEN** 系统去除行尾空白后匹配
- **AND** 判定为匹配

### Requirement: AM-006: 行唯一匹配
每行 AI 代码只能被匹配一次，已被匹配的行不再参与后续匹配。

#### Scenario: 避免重复匹配
- **WHEN** 一行 AI 代码已匹配到某个 commit
- **THEN** 系统将该行 ID 加入已匹配集合
- **AND** 后续 commits 跳过该行

### Requirement: AM-007: 批量删除已匹配行
系统必须在所有 commits 匹配完成后，批量删除已匹配的 `AICodeLine` 记录。

#### Scenario: 批量删除
- **WHEN** 多个 commits 匹配完成
- **THEN** 系统收集所有匹配的行 ID
- **AND** 使用单条 SQL 语句批量删除
- **AND** 提交事务

### Requirement: AM-008: AI 记录状态更新
系统必须在删除已匹配行后，更新 `AICodeRecord` 的状态。

#### Scenario: 更新为完全匹配状态
- **WHEN** 记录的匹配率达到 70% 或以上
- **THEN** 系统删除该记录的所有剩余行
- **AND** 将状态更新为 `fully_matched`

#### Scenario: 更新为部分匹配状态
- **WHEN** 记录的匹配率大于 0 但小于 70%
- **THEN** 系统将状态更新为 `partially_matched`
- **AND** 保留未匹配的行

#### Scenario: 保持待匹配状态
- **WHEN** 记录的匹配率为 0
- **THEN** 系统保持状态为 `pending`

### Requirement: AM-009: 更新 Commit 统计
系统必须将匹配结果更新到 `CommitStat.ai_generated_lines` 字段。

#### Scenario: 更新 AI 生成行数
- **WHEN** commit 匹配完成
- **THEN** 系统将匹配行数写入 `ai_generated_lines` 字段
- **AND** 保存到数据库

## Constraints

### C-001: 时间窗口
匹配时间窗口固定为 30 天，不可配置。

### C-002: 匹配精度
使用标准化匹配可能引入误配，需监控匹配率异常。

### C-003: 批处理大小
建议每批处理不超过 100 个 commits，避免内存占用过高。

### C-004: 事务一致性
匹配、删除、状态更新必须在同一数据库事务中。

## Dependencies

- `AICodeRecord` 和 `AICodeLine` 数据已存在
- `User.worker_id` 已配置
- `CommitStat` 记录已创建

## Data Models

参见 `app/core/models.py`:
- `AICodeRecord`: AI 代码变更事件记录（包含 `status` 字段）
- `AICodeLine`: AI 生成的代码行（包含 `line_content_normalized` 字段）
- `CommitStat`: 提交统计（包含 `ai_generated_lines` 字段）
- `User`: GitLab 用户（包含 `worker_id` 字段）

## Algorithm

### 标准化函数

```python
def _normalize_line(line: str) -> str:
    """
    标准化行内容，用于匹配。

    处理策略：
    1. 统一缩进：将 tab 转为 4 个空格
    2. 去除行尾空白
    """
    line = line.expandtabs(4)
    line = line.rstrip()
    return line
```

### 批量匹配流程

1. 按 `(worker_id, repo_id)` 分组 commits
2. 批量查询每组对应的 AI 记录
3. 逐 commit 解析 diff 并匹配行
4. 收集所有匹配的行 ID
5. 批量删除已匹配的行
6. 更新 AI 记录状态

## Performance

- 批量查询：减少数据库往返次数
- 内存缓存：查询结果在内存中复用
- 批量删除：单条 SQL 删除所有匹配行
