## Context

当前数据库迁移历史包含 4 个独立迁移文件：
- `0001_init.py` - 创建基础表结构（repos, users, commit_stats, daily_stats, job_state）
- `0002_add_departments.py` - 添加 departments 表和关联
- `0003_remove_user_repo_id.py` - 移除 users.repo_id，改用全局唯一 gitlab_user_id
- `0004_add_job_state_branch.py` - 为 job_state 添加 branch 字段

开发数据库当前处于版本 `0003`，版本 `0004` 尚未应用。

**约束条件**:
- 项目尚未上线，无生产环境
- 可以安全删除和重建数据库
- 需要确保合并后的迁移与现有 SQLAlchemy 模型完全一致

## Goals / Non-Goals

**Goals:**
- 将 4 个迁移合并为单个 `0001_initial_schema.py`
- 确保合并后的迁移创建所有表的最终状态
- 清理 alembic 历史记录
- 保持与 SQLAlchemy 模型的一致性

**Non-Goals:**
- 不修改任何业务逻辑代码
- 不影响 SQLAlchemy 模型定义
- 不改变 API 或应用行为

## Decisions

### 1. 迁移合并策略

**选择**: 创建新的 `0001_initial_schema.py`，包含所有表的最终 DDL

**理由**:
- 项目未上线，可以安全重置迁移历史
- 单个迁移更简洁，易于维护
- 避免逐步应用多个迁移的潜在问题

**备选方案**（未采纳）:
- 保留现有迁移链：增加不必要的复杂度
- 使用 alembic squash：生成的代码不够清晰，可读性差

### 2. 数据库处理方式

**选择**: 删除并重建开发数据库

**理由**:
- 项目未上线，无数据丢失风险
- 确保从干净的初始状态开始
- 避免 alembic_version 表的手动更新错误

**备选方案**（未采纳）:
- 手动更新 alembic_version：容易出错，残留约束/索引

### 3. 合并后迁移的内容

合并后的迁移应包含所有表的**最终状态**（包含所有索引、外键、约束）：

1. **departments** - 部门表（支持层级结构）
2. **repos** - 仓库表
3. **users** - 用户表（关联 departments，全局唯一 gitlab_user_id）
4. **commit_stats** - 提交统计表
5. **daily_stats** - 日统计表
6. **job_state** - 采集任务状态表（支持多分支）

**重要**: 需要确保创建顺序正确（先创建被引用的表）

## Risks / Trade-offs

| 风险 | 缓解措施 |
|------|----------|
| 合并后迁移与 SQLAlchemy 模型不一致 | 合并前对比所有迁移与当前模型，确保完全一致 |
| 删除数据库后需要重新初始化 | 项目未上线，无实际数据影响 |
| 其他开发者本地数据库状态不同步 | 在团队沟通后执行，或提供迁移脚本 |

## Migration Plan

### 步骤

1. **备份当前数据**（如有需要）
   ```bash
   # 如果有需要保留的数据，先导出
   pg_dump ... > backup.sql
   ```

2. **创建合并后的迁移文件**
   - 创建 `alembic/versions/0001_initial_schema.py`
   - 包含所有表的 DDL（按正确顺序）

3. **删除旧迁移文件**
   ```bash
   rm alembic/versions/000{2,3,4}_*.py
   ```

4. **重置数据库**
   ```bash
   # PostgreSQL
   dropdb <database_name>
   createdb <database_name>

   # 或使用 alembic
   alembic downgrade base
   alembic upgrade head
   ```

5. **验证**
   ```bash
   # 检查当前版本
   alembic current
   # 应显示: 0001_initial_schema

   # 检查表结构
   alembic check
   ```

### Rollback 策略

如果出现问题：
1. 保留旧迁移文件的备份
2. 可从 git 恢复删除的文件
3. 重新应用原有迁移链

## Open Questions

无
