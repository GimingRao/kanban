## Why

项目尚未上线，数据库迁移历史对生产环境无意义。当前存在 4 个迁移文件（0001-0004），增加了不必要的维护复杂度。将迁移合并为一个可以简化开发流程并避免未来部署时的潜在问题。

## What Changes

- **BREAKING**: 将 alembic/versions 下的 4 个迁移文件合并为单个 `0001_initial_schema.py`
- 删除旧的迁移文件：0001_init.py, 0002_add_departments.py, 0003_remove_user_repo_id.py, 0004_add_job_state_branch.py
- 合并后的迁移包含所有表结构的最终状态：
  - repos（仓库表）
  - users（用户表，关联 departments，全局唯一 gitlab_user_id）
  - departments（部门表，支持层级结构）
  - commit_stats（提交统计表）
  - daily_stats（日统计表）
  - job_state（采集任务状态表，支持多分支）
- 重置 alembic 版本历史

## Capabilities

### New Capabilities
无

### Modified Capabilities
无

**Non-goals**: 此变更不涉及业务逻辑或 API 的修改，仅是数据库迁移历史的内部重组。

## Impact

- **Alembic 迁移历史**: 将被重置，数据库版本从 0003 重置为新的 0001
- **现有开发数据库**: 需要删除并重新创建（或手动更新 alembic_version 表）
- **无生产影响**: 项目尚未上线，无生产环境风险
- **开发流程**: 未来新增迁移将从合并后的版本继续
