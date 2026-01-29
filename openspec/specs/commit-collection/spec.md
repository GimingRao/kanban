# Commit Collection Spec

## Overview

从 GitLab 仓库采集提交数据，过滤无效变更，并转换为规范化的统计记录。这是整个系统的数据源，负责从外部系统（GitLab）获取原始数据并进行初步清洗。

## Requirements

### RC-001: GitLab 仓库连接
系统必须能够通过 GitLab API 连接到配置的仓库，使用提供的 token 和 base_url 进行认证。

### RC-002: 增量采集
系统必须支持增量采集机制，基于上次采集的提交时间（`JobState.last_commit_time`）仅获取新的提交，避免重复处理。

### RC-003: 提交历史获取
系统必须能够从指定分支获取提交历史，支持按时间范围过滤。

### RC-004: 提交过滤
系统必须应用以下过滤规则排除无效提交：

| 过滤规则 | 描述 |
|----------|------|
| 空 SHA | 跳过没有 commit SHA 的提交 |
| 已存在 | 跳过已存储在数据库中的提交（基于 commit_sha 去重） |
| 合并提交 | 跳过具有多个父提交的合并提交 |
| 被回滚 | 跳过被 revert 操作回滚的原始提交 |

### RC-005: Diff 过滤
系统必须对每个提交的文件变更应用以下过滤规则：

| 过滤规则 | 描述 |
|----------|------|
| 文件移动 | 跳过文件移动操作的新路径和旧路径（避免重复计数） |
| 无 Diff 重命名 | 跳过没有 diff 内容的重命名操作 |
| 排除文件类型 | 跳过配置中指定的文件扩展名（默认：.md, .markdown, .json, .yml, .yaml） |
| 空 Diff | 跳过增删行为 0 且仅包含重命名的 diff |

### RC-006: 行变更统计
系统必须精确计算代码变更的行数：

1. **解析 diff 内容**：识别 `+` 开头的添加行和 `-` 开头的删除行
2. **过滤注释行**：根据文件扩展名识别并排除注释行
3. **归一化空白符**：将所有空白符合并为单个空格，使空白符差异不计入变更
4. **抵消相同内容**：添加和删除的相同行不计入净变更

### RC-007: 用户识别与创建
系统必须根据提交的作者信息自动创建或关联用户：

1. 使用 `author_email` 作为主要标识（小写并去空格）
2. 回退到 `author_name` 作为备用标识
3. 使用 `zlib.adler32` 生成唯一的 `gitlab_user_id`
4. 从 email 提取 `username`（@ 符号前的部分）

### RC-008: 提交统计存储
系统必须将每个有效提交存储为 `CommitStat` 记录，包含：

- `repo_id`: 仓库标识
- `user_id`: 用户标识
- `commit_sha`: 提交 SHA（唯一）
- `committed_at`: 提交时间
- `additions`: 新增行数（过滤后）
- `deletions`: 删除行数（过滤后）
- `files_changed`: 变更文件数
- `message`: 提交消息

### RC-009: 日聚合统计
系统必须在存储提交统计时同步更新 `DailyStat` 记录：

- 按 `repo_id`, `user_id`, `day` 聚合
- 累加 `added`, `deleted`, `commits_count`
- 使用缓存机制避免重复查询同一天的统计

### RC-010: 重复提交清理
系统必须定期清理除 SHA 外完全相同的重复提交记录，并相应修正 `DailyStat` 的聚合数据。

## Constraints

### C-001: 过滤器可扩展性
过滤规则必须基于责任链模式实现，支持在不修改核心逻辑的情况下添加新的过滤器。

### C-002: 文件扩展名配置
排除的文件扩展名必须可配置，不得硬编码在业务逻辑中。

### C-003: 注释语法支持
系统必须支持常见编程语言的注释语法识别，包括但不限于：Python (`#`), JavaScript/TypeScript/Go/Java (`//`), Ruby (`#`)。

### C-004: 提交去重
提交的 `commit_sha` 必须在全局范围内唯一，避免同一提交被多次统计。

## Dependencies

- GitLab API 可用性
- 仓库配置的正确性（`repo.name`, `repo.web_url`, `repo.branch`）
- 有效的 GitLab 访问 token

## Data Models

参见 `app/core/models.py`:
- `Repo`: 仓库配置
- `User`: GitLab 用户映射
- `CommitStat`: 提交统计记录
- `DailyStat`: 日聚合统计
- `JobState`: 采集任务状态

## API Endpoints

无直接对外 API，通过调度系统触发。
