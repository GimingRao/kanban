## 1. 准备工作

- [x] 1.1 备份现有的 4 个迁移文件到临时目录
- [x] 1.2 验证当前数据库状态（alembic current）
- [x] 1.3 对比所有迁移与当前 SQLAlchemy 模型，确保完全一致

## 2. 创建合并后的迁移

- [x] 2.1 创建新文件 `alembic/versions/0001_initial_schema.py`
- [x] 2.2 按正确顺序添加所有表的 DDL（departments → repos → users → commit_stats → daily_stats → job_state）
- [x] 2.3 确保所有索引、外键、唯一约束都已包含
- [x] 2.4 验证 revision 和 down_revision 配置正确

## 3. 清理旧迁移

- [x] 3.1 删除 `0001_init.py`
- [x] 3.2 删除 `0002_add_departments.py`
- [x] 3.3 删除 `0003_remove_user_repo_id.py` 和 `0004_add_job_state_branch.py`

## 4. 重置数据库

- [ ] 4.1 删除现有数据库（dropdb）
- [ ] 4.2 创建新数据库（createdb）
- [ ] 4.3 应用新迁移（alembic upgrade head）

## 5. 验证

- [ ] 5.1 检查 alembic current 显示 `0001_initial_schema`
- [ ] 5.2 使用 `alembic check` 验证迁移与模型一致
- [ ] 5.3 确认所有表、索引、约束已正确创建
- [ ] 5.4 运行应用测试确保功能正常
