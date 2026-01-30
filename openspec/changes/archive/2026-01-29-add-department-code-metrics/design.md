## Context

当前系统已支持按仓库维度查询代码指标（`/repos/{repo_id}/metrics/*`），但缺少部门维度的统计功能。系统已有：
- 部门树结构和递归查询逻辑（`app/domain/departments/service.py`）
- 日聚合统计数据（`DailyStat` 表）
- 工作日计算工具（`utils/workdays.py`）
- 按仓库聚合的指标计算逻辑（`app/domain/processor/service.py`）

部门管理者需要查看本部门及子部门的团队代码贡献情况，用于绩效评估和团队管理。

## Goals / Non-Goals

**Goals:**
- 提供按部门维度的代码指标查询 API
- 支持递归查询子部门数据（复用现有 path 匹配机制）
- 计算人均指标和每工作日指标
- 保持与现有 API 风格一致

**Non-Goals:**
- 不修改现有的仓库维度指标 API
- 不引入新的数据模型或数据库迁移
- 不实现部门间的对比或排名功能

## Decisions

### 1. 新建独立的 service 模块

**决策**: 创建 `app/domain/departments/metrics_service.py` 专门处理部门指标逻辑

**理由**:
- 部门指标是独立的业务领域，与现有的 processor.service（仓库指标）职责分离
- 复用 departments.service 中的部门用户查询逻辑，避免代码重复
- 便于未来扩展部门维度的其他功能

**替代方案**: 在 processor.service 中添加部门指标函数
- **不采用原因**: processor.service 已专注于仓库维度指标，添加部门逻辑会增加耦合

### 2. API 路由结构

**决策**: 创建独立的 `app/api/department_metrics.py` 路由模块

**理由**:
- 避免 routes.py 文件膨胀，保持代码模块化
- 部门指标 API 是独立的功能领域，应单独管理
- 便于未来扩展其他部门相关 API
- 与主路由分离，便于维护和测试

**实现方式**:
```python
# app/api/department_metrics.py
from fastapi import APIRouter
router = APIRouter(prefix="/departments", tags=["department-metrics"])

# app/api/__init__.py
from .routes import router as main_router
from .department_metrics import router as department_metrics_router
```

### 3. URL 路径设计

**决策**: 使用 `/departments/{department_id}/metrics/*` 路径结构

**理由**:
- 与现有的部门 API 保持一致（`/departments/{id}/users`）
- RESTful 风格，资源路径清晰
- 便于 API 版本管理和权限控制

### 4. 部门递归查询策略

**决策**: 复用 departments.service 中的 `get_department_users()` 逻辑

**理由**:
- 已验证的 path LIKE 查询方式（`path LIKE '{dept.path}%'`）
- 支持 `department_id = -1` 查询未分配部门用户
- 避免重复实现部门树遍历

**实现**:
```python
user_ids = [u["id"] for u in departments_service.get_department_users(session, department_id)]
```

### 5. 数据聚合方式

**决策**: 基于 DailyStat 表进行聚合查询

**理由**:
- DailyStat 已包含按 (repo_id, user_id, day) 聚合的数据
- 无需额外的预聚合表
- 查询性能可接受（有索引支持）

**SQL 查询模式**:
```python
# 按月聚合
session.query(
    func.strftime('%Y-%m', DailyStat.day).label('month'),
    func.sum(DailyStat.additions).label('total_added'),
    func.count(DailyStat.user_id.distinct()).label('active_users')
).filter(
    DailyStat.user_id.in_(user_ids),
    DailyStat.day >= start_date,
    DailyStat.day < end_date
).group_by('month')
```

## Risks / Trade-offs

### Risk 1: 大部门数据查询性能

**风险**: 当部门包含大量用户或时间窗口很长时，查询可能较慢

**缓解措施**:
- 使用 (user_id, day) 索引加速查询
- 限制时间窗口范围（已在 spec 中建议不超过 36 个月）
- 考虑未来添加查询结果缓存

### Risk 2: 人均计算除零错误

**风险**: 当活跃用户数为 0 时，人均计算会产生除零错误

**缓解措施**:
- 在代码中显式处理：`avg = total_added / active_users if active_users else 0`
- 返回 0 而非 null 或抛出异常

### Trade-off 1: 未分配部门用户的处理

**权衡**: `department_id = -1` 返回未分配部门的用户

**考虑**: 是否应该在部门指标中包含这部分用户

**决策**: 包含，与现有部门用户查询 API 保持一致

### Trade-off 2: 时间窗口参数设计

**权衡**: 使用 (start_year, start_month, end_year, end_month) 还是 (months)

**决策**: 使用明确的起止月份参数
- **优点**: 更灵活，支持任意时间窗口
- **缺点**: 参数更多，API 调用稍复杂
- **理由**: 部门指标可能需要跨月但不连续的查询场景

## Migration Plan

### 部署步骤

1. 创建 `app/domain/departments/metrics_service.py` 实现业务逻辑
2. 创建 `app/api/department_metrics.py` 存放部门指标 API 路由
3. 在 `app/api/__init__.py` 中导入并合并新的 router
4. 更新 API 文档（如有）
5. 运行单元测试验证功能

### 回滚策略

- 从 `app/api/__init__.py` 中移除 department_metrics router 的导入
- 删除 `department_metrics.py` 和 `metrics_service.py` 文件
- 无数据库变更，无需回滚数据

## Open Questions

1. **Q**: 是否需要添加部门指标的权限控制？
   - **A**: 当前 API 无权限控制，保持一致即可。未来如需添加，可在全局中间件层实现。

2. **Q**: 大部门查询是否需要分页？
   - **A**: 月度数据最多 36 条，无需分页。用户列表查询已有部门用户 API。

3. **Q**: 是否需要支持按仓库过滤部门的指标？
   - **A**: 当前需求未提及，预留扩展接口。可在 API 中添加可选的 `repo_id` 参数。
