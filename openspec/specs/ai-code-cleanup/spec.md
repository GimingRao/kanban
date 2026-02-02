# AI Code Cleanup Spec

## Overview

AI 记录定期清理任务，删除过期数据和已完全匹配的记录，控制 `ai_code_lines` 表的数据增长。

## ADDED Requirements

### Requirement: AC-001: 定期清理过期记录
系统必须定期删除两个月前的 `AICodeRecord` 记录（级联删除关联的 `AICodeLine`）。

#### Scenario: 清理过期记录
- **WHEN** 定时任务触发
- **THEN** 系统删除 `timestamp` 早于 60 天前的所有 `AICodeRecord`
- **AND** 级联删除关联的 `AICodeLine`
- **AND** 记录删除数量

### Requirement: AC-002: 清理任务调度
系统必须每天执行一次清理任务。

#### Scenario: 按计划执行清理
- **WHEN** 系统启动且调度器配置正确
- **THEN** 系统每天在指定时间执行清理任务
- **AND** 使用 cron 表达式配置执行时间

### Requirement: AC-003: 清理结果记录
系统必须记录每次清理任务的执行结果。

#### Scenario: 记录清理统计
- **WHEN** 清理任务执行完成
- **THEN** 系统记录以下信息：
  - 删除的 `AICodeRecord` 数量
  - 删除的 `AICodeLine` 数量
  - 截止日期（cutoff_date）
  - 执行时间戳

#### Scenario: 记录空清理结果
- **WHEN** 没有过期记录需要删除
- **THEN** 系统记录删除数量为 0
- **AND** 记录信息日志

### Requirement: AC-004: 清理任务可配置
清理任务的保留天数和执行频率必须可配置。

#### Scenario: 配置保留天数
- **WHEN** 管理员修改保留天数配置
- **THEN** 系统使用新的保留天数执行清理

#### Scenario: 配置执行频率
- **WHEN** 管理员修改执行频率配置
- **THEN** 系统按新的频率调度清理任务

### Requirement: AC-005: 清理任务监控
系统必须监控清理任务的执行状态和异常。

#### Scenario: 清理任务成功
- **WHEN** 清理任务成功执行
- **THEN** 系统记录 INFO 级别日志
- **AND** 输出清理统计信息

#### Scenario: 清理任务失败
- **WHEN** 清理任务执行失败
- **THEN** 系统记录 ERROR 级别日志
- **AND** 包含异常堆栈信息
- **AND** 不影响下次调度

## Constraints

### C-001: 清理时间窗口
默认保留天数为 60 天，不得少于 30 天（避免删除过多数据）。

### C-002: 执行时间
清理任务应在低峰期执行（如凌晨 2-4 点），避免影响正常业务。

### C-003: 事务大小
批量删除时应考虑数据库事务大小，避免单次删除过多记录。

### C-004: 级联删除
删除 `AICodeRecord` 时必须级联删除关联的 `AICodeLine`。

## Dependencies

- 调度器服务（`scheduler`）正常运行
- 数据库连接可用
- `AICodeRecord` 和 `AICodeLine` 表已创建

## Data Models

参见 `app/core/models.py`:
- `AICodeRecord`: AI 代码变更事件记录（包含 `timestamp` 字段）
- `AICodeLine`: AI 生成的代码行（通过外键关联）

## Configuration

```python
class AICodeCleanupConfig:
    # 清理配置
    cleanup_retention_days: int = 60    # 保留天数
    cleanup_interval_hours: int = 24    # 执行间隔（小时）
    cleanup_cron: str = "0 3 * * *"    # cron 表达式（默认凌晨 3 点）

    # 性能配置
    cleanup_batch_size: int = 1000     # 每批删除的记录数
```

## Algorithm

```python
def cleanup_old_ai_records(session: Session, retention_days: int = 60) -> dict:
    """
    清理指定天数前的 AI 记录和行。

    Args:
        session: 数据库会话
        retention_days: 保留天数

    Returns:
        清理统计信息
    """
    cutoff_date = datetime.utcnow() - timedelta(days=retention_days)

    # 删除过期记录（级联删除 lines）
    deleted_records = session.execute(
        delete(AICodeRecord).where(AICodeRecord.timestamp < cutoff_date)
    ).rowcount

    session.commit()

    return {
        "deleted_records": deleted_records,
        "cutoff_date": cutoff_date.isoformat()
    }
```

## Monitoring

监控指标：
- 清理任务执行频率
- 每次删除的记录数量
- `ai_code_lines` 表的总行数
- 清理任务执行耗时
- 清理任务失败次数

## Data Retention

| 数据类型 | 保留策略 | 删除时机 |
|---------|---------|---------|
| 已匹配的 AI 行 | 立即删除 | 匹配成功时 |
| 70% 已匹配的记录剩余行 | 立即删除 | 匹配达到阈值时 |
| 未匹配的 AI 行 | 60 天 | 定期清理任务 |
| AI 记录元数据 | 60 天 | 定期清理任务 |
