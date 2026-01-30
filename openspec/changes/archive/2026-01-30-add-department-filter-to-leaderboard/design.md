# Design: Department Filter for Leaderboard

## Context

当前的排行榜查询 (`GET /repos/{repo_id}/leaderboard`) 仅支持按仓库和时间维度过滤，无法按部门查看贡献排行。随着组织架构的完善，管理者需要按部门维度分析代码贡献指标。

**当前状态**:
- `User` 表已有 `department_id` 字段 (FK → `departments.id`)，且有索引 `ix_users_department_id`
- `get_repo_leaderboard` 函数已 join `User` 表，但未使用 `department_id` 过滤
- 返回结果不包含用户部门信息

**技术约束**:
- 分层架构: API 层 (`routes.py`) → Domain 层 (`processor/service.py`) → Core 层 (models)
- 使用 SQLAlchemy ORM，数据库会话通过依赖注入获取
- 遵循现有代码风格和命名约定

## Goals / Non-Goals

**Goals:**
- 为 leaderboard 接口添加按部门过滤能力
- 返回用户所属部门信息
- 保持向后兼容（`department_id` 为可选参数）

**Non-Goals:**
- 不支持级联查询子部门用户（仅匹配直接属于该部门的用户）
- 不影响其他 metrics 接口 (`/totals`, `/metrics/monthly`)
- 不修改数据库 schema

## Decisions

### D-001: 部门过滤逻辑在 Domain 层实现

**选择**: 在 `get_repo_leaderboard` 函数中添加部门过滤逻辑

**理由**:
- 部门过滤是业务逻辑的一部分，属于 Domain 层职责
- 与现有的 `repo_id` 过滤逻辑保持一致
- API 层仅负责参数验证和传递

**替代方案**: 在 API 层预先查询部门用户列表，再传递给 Domain 层
- **拒绝理由**: 增加数据库查询次数，且职责划分不清

### D-002: 使用 SQLAlchemy 关系加载部门信息

**选择**: 使用 `func.max(Department.name)` 或 LEFT JOIN 获取部门名称

**理由**:
- 当前 `get_repo_leaderboard` 已使用聚合函数 (`func.max`) 处理用户信息
- 部门名称可通过 LEFT JOIN `Department` 表获取，对未分配部门的用户返回 `NULL`

**SQL 查询结构**:
```python
# LEFT JOIN Department 获取部门名称
stmt = (
    select(...)
    .join(DailyStat, DailyStat.user_id == User.id)
    .outerjoin(Department, Department.id == User.department_id)  # 新增
    .where(*where_clauses)
    .group_by(User.gitlab_user_id)
)
```

### D-003: department_id 参数特殊值处理

**选择**:
- `None` 或不传: 不过滤，返回所有用户
- `-1`: 使用 `User.department_id.is_(None)` 过滤未分配部门的用户
- 正整数: 使用 `User.department_id == department_id` 过滤

**理由**:
- 与现有的 `repo_id = -1` (全局仓库) 特殊值保持一致
- 符合 proposal 中的 spec 定义
- 实现简单清晰

**实现代码**:
```python
where_clauses = [DailyStat.day >= start, DailyStat.day < end]
if not _is_global_repo(repo_id):
    where_clauses.append(DailyStat.repo_id == repo_id)

# 新增部门过滤
if department_id is not None:
    if department_id == -1:
        where_clauses.append(User.department_id.is_(None))
    else:
        where_clauses.append(User.department_id == department_id)
```

### D-004: 返回数据结构扩展

**选择**: 在返回的 items 中添加 `department_id` 和 `department_name` 字段

**理由**:
- 前端可能需要显示部门信息
- 与 spec 中的返回数据定义一致

**实现**:
```python
department_id_expr = func.max(User.department_id).label("department_id")
department_name_expr = func.max(Department.name).label("department_name")

# 在 items.append 中添加:
"department_id": int(row.department_id) if row.department_id else None,
"department_name": row.department_name,
```

## Risks / Trade-offs

### R-001: 部门 ID 不存在时返回空结果

**风险**: 用户传入不存在的 `department_id`，查询返回空列表但无错误提示

**缓解**:
- 这与 spec 中的行为定义一致 ("部门不存在时返回空结果，不抛出错误")
- 前端可通过空列表判断，无需额外错误处理

### R-002: 性能影响

**风险**: 增加 LEFT JOIN 可能影响查询性能

**缓解**:
- `User.department_id` 已有索引 (`ix_users_department_id`)
- Department 表通常较小，JOIN 开销可控
- 后续可通过性能测试监控

### R-003: 未分配部门用户的 department_name 显示

**风险**: 未分配部门的用户 `department_name` 为 `NULL`，前端显示可能不友好

**缓解**:
- 前端可将 `NULL` 显示为 "未分配" 或类似标签
- 这是预期行为，符合 spec 定义

## Migration Plan

### 部署步骤

1. **代码变更**:
   - 修改 `app/api/routes.py`: 添加 `department_id` 查询参数
   - 修改 `app/domain/processor/service.py`: 更新 `get_repo_leaderboard` 函数

2. **测试**:
   - 单元测试: 验证部门过滤逻辑
   - 集成测试: 验证 API 返回数据结构

3. **部署**:
   - 无需数据库迁移
   - 向后兼容，可灰度发布

### 回滚策略

- 代码回滚: 移除 `department_id` 参数和相关逻辑
- 无数据迁移，回滚无风险

## Open Questions

**Q1**: 是否需要支持级联查询子部门用户？
- **状态**: 当前版本不支持 (Non-goal)
- **后续**: 如有需求，可通过 `Department.path` 字段实现 `LIKE` 查询

**Q2**: 是否需要为其他 metrics 接口添加部门过滤？
- **状态**: 当前版本不涉及 (Non-goal)
- **后续**: 根据业务需求评估

## Implementation Notes

### 文件修改清单

1. `app/api/routes.py`:
   - `api_repo_leaderboard` 函数添加 `department_id` 参数
   - 参数验证（可选，支持 `None` 和 `-1`）

2. `app/domain/processor/service.py`:
   - `get_repo_leaderboard` 函数添加 `department_id` 参数
   - 添加部门过滤逻辑到 `where_clauses`
   - LEFT JOIN `Department` 表
   - 返回结果添加 `department_id`, `department_name` 字段

### 数据库查询

现有查询已 JOIN `User` 表，只需：
1. 添加 `outerjoin(Department, ...)`
2. 在 `where_clauses` 中添加部门过滤条件
3. 在 `select()` 中添加部门字段

无需修改索引或表结构。
