# AI 代码生成追踪系统设计

**日期**: 2026-01-30
**状态**: 设计已完成，v2（添加批处理优化和标准化匹配）

## 概述

设计一套系统，用于追踪和统计 AI 工具生成的代码行数。该系统通过消费 Kafka 中的 AI 代码变更事件，与 GitLab commit 记录进行行级别匹配，最终统计出每个 commit 中有多少行代码是 AI 生成的。

## 需求背景

- **数据源**: `log_mcp` 项目生成的 Kafka 消息，记录 AI 工具（Claude Code、Cursor）的代码变更
- **目标**: 统计 commit 中 AI 生成的代码行数
- **匹配维度**: 用户（worker_id）、仓库、文件
- **匹配精度**: 行级别精确匹配（标准化后的内容相同，处理缩进、空白差异）
- **删除策略**:
  - 已匹配的行立即删除
  - record 中超过 70% 的行被匹配时，删除该 record 的所有剩余行
  - 两个月前的数据定期清理

## 架构设计

### 整体架构

```
┌─────────────┐     Kafka      ┌──────────────────┐
│   log_mcp   │ ────────────>  │ ai_code_consumer │
│  (MCP工具)   │    (推送)      │   (新增服务)      │
└─────────────┘                 └────────┬─────────┘
                                         │ 存储
                                         ▼
                                ┌──────────────────┐
                                │ ai_code_records  │
                                │   +              │
                                │ ai_code_lines    │
                                └────────┬─────────┘
                                         │ 查询匹配
                                         ▼
                                ┌──────────────────┐
                                │    processor     │
                                │   (现有服务)      │
                                └────────┬─────────┘
                                         │ 更新
                                         ▼
                                ┌──────────────────┐
                                │  commit_stats    │
                                │ (+ ai_generated_ │
                                │    lines)        │
                                └──────────────────┘
```

### 服务职责

#### ai_code_consumer (新增)

独立的 Kafka 消费者服务，负责：
- 实时消费 Kafka 消息（`code-changes` topic）
- 解析消息并提取 diff 信息
- 存储到 `ai_code_records` 和 `ai_code_lines` 表
- 异常处理：失败的消息存储到本地文件

#### processor (扩展现有)

在现有的 `process_commit_stats` 函数中添加：
- 当有新 commit 时，查询匹配的 AI 记录
- 逐行匹配，更新 CommitStat 的 `ai_generated_lines` 字段
- 删除已匹配的行
- 更新 AI 记录的状态

#### scheduler (扩展现有)

添加定期清理任务：
- 删除两个月前的 AI 记录
- （可选）清理已完全匹配的记录

## 数据模型设计

### 新增表: ai_code_records

存储 AI 生成的代码变更事件。

```python
class AICodeRecord(Base):
    __tablename__ = "ai_code_records"

    id = Column(Integer, primary_key=True)
    event_id = Column(String(64), unique=True, nullable=False)
    worker_id = Column(String(255), nullable=False)
    ai_tool = Column(String(50), nullable=False)
    timestamp = Column(DateTime, nullable=False)

    # 关联信息
    repo_id = Column(Integer, ForeignKey("repos.id"), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    file_path = Column(String(512), nullable=False)

    # Diff 信息
    diff_content = Column(Text, nullable=False)
    lines_added_total = Column(Integer, default=0)

    # 状态
    status = Column(String(20), default="pending")  # pending, partially_matched, fully_matched
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # 关系
    lines = relationship("AICodeLine", back_populates="record", cascade="all, delete-orphan")
```

### 新增表: ai_code_lines

存储 AI 生成的每一行代码，用于行级别匹配。

```python
class AICodeLine(Base):
    __tablename__ = "ai_code_lines"

    id = Column(Integer, primary_key=True)
    record_id = Column(Integer, ForeignKey("ai_code_records.id"), nullable=False)
    line_number = Column(Integer, nullable=False)
    line_content = Column(Text, nullable=False)           # 原始内容
    line_content_normalized = Column(Text, nullable=False) # 标准化后内容（用于匹配）

    # 关系
    record = relationship("AICodeRecord", back_populates="lines")

    __table_args__ = (
        Index("ix_ai_code_lines_record_line", "record_id", "line_number"),
        Index("ix_ai_code_lines_normalized", "line_content_normalized"),  # 用于匹配查询
    )
```

### 修改表: users

添加 `worker_id` 字段。

```python
worker_id = Column(String(255), unique=True, nullable=True)
```

### 修改表: commit_stats

添加 AI 生成行数字段。

```python
ai_generated_lines = Column(Integer, default=0)
```

## 核心匹配逻辑

### 设计原则

1. **批处理优化**: 批量查询、批量删除，减少数据库往返
2. **标准化匹配**: 处理缩进、空白差异，提高匹配率
3. **内存缓存**: 查询结果在内存中复用，避免重复查询

### 辅助函数: 内容标准化

```python
def _normalize_line(line: str) -> str:
    """
    标准化行内容，用于匹配。

    处理策略：
    1. 统一缩进：将 tab 转为 4 个空格
    2. 去除行尾空白
    3. 去除行首多余空格（保留缩进）
    """
    # tab 转空格
    line = line.expandtabs(4)
    # 去除行尾空白
    line = line.rstrip()
    return line
```

### 批量匹配函数: batch_match_and_mark_ai_lines

```python
def batch_match_and_mark_ai_lines(
    session: Session,
    commits: list[CommitStat]
) -> dict[int, int]:
    """
    批量匹配多个 commit 的 AI 行，返回每个 commit 的匹配行数。

    优化点：
    1. 按用户/仓库分组，每组查询一次 AI 记录
    2. 查询结果在内存中缓存，多个 commit 复用
    3. 批量删除已匹配的行，减少数据库操作
    """
    results = {}

    # 1. 按用户/仓库分组
    grouped_commits = _group_commits_by_user_repo(commits)

    # 2. 每组批量查询 AI 记录（一次查询）
    ai_lines_cache = _batch_query_ai_lines(session, grouped_commits)

    # 3. 逐 commit 匹配（使用内存中的数据）
    matched_line_ids = set()

    for commit in commits:
        user = session.execute(
            select(User).where(User.id == commit.user_id)
        ).scalar_one_or_none()

        if not user or not user.worker_id:
            results[commit.id] = 0
            continue

        # 从缓存获取 AI 行
        cache_key = (user.worker_id, commit.repo_id)
        ai_lines = ai_lines_cache.get(cache_key, [])

        # 解析 commit diff，提取新增行
        commit_added_lines = _extract_added_lines_from_diff(commit.diff)

        # 标准化并匹配
        matched_count = 0
        for line_content in commit_added_lines:
            normalized = _normalize_line(line_content)

            for ai_line in ai_lines:
                if ai_line.id in matched_line_ids:
                    continue
                if ai_line.line_content_normalized == normalized:
                    matched_line_ids.add(ai_line.id)
                    matched_count += 1
                    break

        results[commit.id] = matched_count
        commit.ai_generated_lines = matched_count

    # 4. 批量删除已匹配的行（一次操作）
    if matched_line_ids:
        session.execute(
            delete(AICodeLine).where(AICodeLine.id.in_(matched_line_ids))
        )

    # 5. 更新 AI 记录状态
    _batch_update_record_status(session, grouped_commits.keys())

    return results


def _group_commits_by_user_repo(commits: list[CommitStat]) -> dict[tuple, list]:
    """按 (worker_id, repo_id) 分组"""
    groups = {}
    for commit in commits:
        key = (commit.user.worker_id, commit.repo_id)
        groups.setdefault(key, []).append(commit)
    return groups


def _batch_query_ai_lines(
    session: Session,
    grouped_commits: dict[tuple, list]
) -> dict[tuple, list]:
    """批量查询每组对应的 AI 行"""
    cache = {}
    time_window = datetime.utcnow() - timedelta(days=30)

    for (worker_id, repo_id), commits in grouped_commits.items():
        # 收集所有涉及的文件
        file_paths = set()
        for commit in commits:
            file_paths.update(_extract_files_from_diff(commit.diff))

        ai_lines = session.execute(
            select(AICodeLine)
            .join(AICodeRecord, AICodeLine.record_id == AICodeRecord.id)
            .where(
                AICodeRecord.worker_id == worker_id,
                AICodeRecord.repo_id == repo_id,
                AICodeRecord.file_path.in_(file_paths),
                AICodeRecord.timestamp >= time_window
            )
        ).scalars().all()

        cache[(worker_id, repo_id)] = ai_lines

    return cache


def _batch_update_record_status(
    session: Session,
    keys: set[tuple]
) -> None:
    """批量更新 AI 记录状态"""
    for worker_id, repo_id in keys:
        _update_record_status(session, repo_id, worker_id)
```

### _update_record_status 函数

```python
def _update_record_status(session: Session, repo_id: int, worker_id: str) -> None:
    """更新 record 状态，如果匹配率超过 70%，删除所有剩余行"""

    records = session.execute(
        select(AICodeRecord).where(
            AICodeRecord.repo_id == repo_id,
            AICodeRecord.worker_id == worker_id,
            AICodeRecord.status == "pending"
        )
    ).scalars().all()

    for record in records:
        # 计算匹配率
        total_lines = record.lines_added_total
        remaining_lines = session.execute(
            select(func.count(AICodeLine.id))
            .where(AICodeLine.record_id == record.id)
        ).scalar()

        matched_lines = total_lines - remaining_lines
        match_ratio = matched_lines / total_lines if total_lines > 0 else 0

        if match_ratio >= 0.7:
            # 删除该 record 的所有剩余行
            session.execute(
                delete(AICodeLine).where(AICodeLine.record_id == record.id)
            )
            record.status = "fully_matched"
        elif match_ratio > 0:
            record.status = "partially_matched"
```

## 删除策略

### 1. 立即删除已匹配的行

在 `match_and_mark_ai_lines` 中，匹配成功后立即删除 `ai_code_lines` 记录。

### 2. Record 达到 70% 匹配率时删除所有行

在 `_update_record_status` 中，当匹配率达到 70% 时，删除该 record 的所有剩余行。

### 3. 定期清理两个月前的数据

```python
def cleanup_old_ai_records(session: Session) -> dict:
    """清理两个月前的 AI 记录和行"""

    cutoff_date = datetime.utcnow() - timedelta(days=60)

    # 删除两个月前的 record（级联删除 lines）
    deleted_count = session.execute(
        delete(AICodeRecord).where(AICodeRecord.timestamp < cutoff_date)
    ).rowcount

    session.commit()

    return {
        "deleted_records": deleted_count,
        "cutoff_date": cutoff_date.isoformat()
    }
```

## API 扩展

### 排行榜 API 增强

在返回结果中添加 AI 统计：

```python
{
    "rank": 1,
    "name": "...",
    "lines_added": 1000,
    "ai_generated_lines": 350,      # 新增
    "ai_generated_ratio": 0.35,     # 新增
    "human_generated_lines": 650,   # 新增
    ...
}
```

### Commit 详情 API 增强

```python
{
    "commit_sha": "...",
    "additions": 100,
    "ai_generated_lines": 40,       # 新增
    "human_generated_lines": 60,    # 新增
    "ai_ratio": 0.4,                # 新增
    ...
}
```

## 配置管理

### 新增配置项

```python
class AICodeConsumerConfig:
    # Kafka 配置
    kafka_brokers: str
    kafka_topic: str
    consumer_group: str

    # 匹配配置
    match_time_window_days: int = 30
    match_threshold_ratio: float = 0.7  # 70% 匹配率阈值

    # 清理配置
    cleanup_retention_days: int = 60    # 两个月
    cleanup_interval_hours: int = 24    # 每天执行一次
```

## 监控和日志

### 关键指标

1. **Kafka 消费延迟**: 消息积压情况
2. **AI 记录存储成功率**: 存储失败率
3. **匹配成功率**: 匹配行数 / 总新增行数
4. **清理任务执行情况**: 删除的记录数

### 日志记录

- 每条 AI 记录的存储和匹配状态
- 匹配失败的异常情况
- 清理任务的执行统计
- `ai_code_lines` 表的数据量监控

## 边界情况处理

| 情况 | 处理方式 |
|------|---------|
| worker_id 未配置 | 该 commit 的 ai_generated_lines = 0 |
| repo_name 无法解析 | 存储时 repo_id 为 NULL，匹配时跳过 |
| 时间窗口内无匹配 | AI 记录保留，定期清理任务处理 |
| diff 格式不一致 | 标准化 diff 解析逻辑，只处理 unified diff 格式 |
| 同一行被多个 commit 包含 | 每行只删除一次，不会重复计算 |
| **缩进格式差异**（tab vs 空格） | 统一转换为 4 个空格后匹配 |
| **行尾空白差异** | 去除行尾空白后匹配 |
| **格式化工具差异**（如 Black、prettier） | 若仅格式化差异，标准化后可匹配；若有内容修改，则按实际内容匹配 |

## 数据量估算

假设删除策略生效后：

**活跃数据（保留在表中）：**
- 未匹配的行：假设 20% 未匹配成功
- 两个月内的行：60 天 × 5 万行/天 = 300 万行

**相比原来的 1500 万行（不删除），减少了 80%**

## 实施步骤

1. **数据库迁移**: 创建新表，添加字段
2. **实现 ai_code_consumer 服务**: Kafka 消费逻辑
3. **扩展 processor 服务**: 添加匹配逻辑
4. **扩展 scheduler 服务**: 添加清理任务
5. **API 增强**: 添加 AI 统计字段
6. **测试和验证**: 端到端测试

## 风险和注意事项

1. **数据一致性**: 确保 Kafka 消息不丢失，消费失败时有重试机制
2. **性能影响**: processor 处理时间可能增加，需要监控
3. **存储增长**: 虽然有删除策略，但仍需监控 `ai_code_lines` 表的增长
4. **匹配精度**: 标准化匹配可能引入误配（不同代码标准化后相同），需要监控匹配准确率
5. **批处理内存占用**: 批量查询可能占用较多内存，需要控制批次大小

## 设计变更日志

### v2 (2026-01-30)

**变更原因**: 用户 review 后提出批处理性能和格式化匹配问题

**变更内容**:

1. **批处理优化**
   - 原设计：逐 commit 查询 AI 记录，逐行删除
   - 新设计：按用户/仓库分组，批量查询；收集所有匹配后批量删除
   - 优势：减少数据库往返次数，提高性能

2. **标准化匹配**
   - 原设计：内容完全相同才匹配
   - 新设计：标准化后内容相同即可匹配（tab 转空格、去除行尾空白）
   - 优势：提高匹配率，处理格式化差异
   - 风险：可能引入误配，需监控

3. **数据模型调整**
   - `ai_code_lines` 表新增 `line_content_normalized` 字段
   - 索引从 `line_content` 改为 `line_content_normalized`

### v1 (2026-01-30)

初始设计，包含：
- 基本架构和数据模型
- 逐 commit 匹配逻辑
- 三级删除策略
- API 扩展方案
