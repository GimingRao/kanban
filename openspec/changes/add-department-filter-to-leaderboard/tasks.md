## 1. API 层修改

- [x] 1.1 在 `api_repo_leaderboard` 函数中添加 `department_id` 查询参数
- [x] 1.2 验证 `department_id` 参数类型（可选，支持 `None`）
- [x] 1.3 将 `department_id` 参数传递给 `get_repo_leaderboard` 函数

## 2. Domain 层核心实现

- [x] 2.1 在 `get_repo_leaderboard` 函数签名中添加 `department_id` 参数
- [x] 2.2 在 SQL 查询中添加 `outerjoin(Department, Department.id == User.department_id)`
- [x] 2.3 实现部门过滤逻辑（处理 `None`、`-1`、正整数三种情况）
- [x] 2.4 在 `select()` 中添加 `department_id` 和 `department_name` 聚合字段
- [x] 2.5 在返回的 `items` 中添加 `department_id` 和 `department_name` 字段

## 3. 测试

- [x] 3.1 测试不传 `department_id` 返回所有用户
- [x] 3.2 测试 `department_id=2` 返回指定部门用户
- [x] 3.3 测试 `department_id=-1` 返回未分配部门用户
- [x] 3.4 测试不存在的 `department_id` 返回空结果
- [x] 3.5 验证返回数据中包含正确的 `department_id` 和 `department_name`

## 4. 验证与发布

- [x] 4.1 本地启动服务验证 API 功能正常
- [x] 4.2 使用 Postman 或 curl 测试各种 `department_id` 参数组合
- [x] 4.3 确认返回数据结构符合 spec 定义
