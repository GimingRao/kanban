## Why

当前的 `/repos/{repoId}/leaderboard` 接口不支持按部门过滤用户数据，管理者无法查看特定部门的贡献排行。随着部门组织架构的完善，按部门维度查看代码贡献指标已成为实际业务需求。

## What Changes

- 为 `GET /repos/{repoId}/leaderboard` 接口新增 `department_id` 查询参数
- 修改 `get_repo_leaderboard` 函数支持按部门过滤用户
- 返回结果中包含用户所属部门信息

## Capabilities

### New Capabilities
- `department-filter`: 为排行榜相关接口添加按部门过滤的能力

### Modified Capabilities
- `metrics-calculation`: 扩展现有指标计算能力，支持部门维度过滤

## Impact

- **API**: `app/api/routes.py` 中的 `api_repo_leaderboard` 函数
- **Domain**: `app/domain/processor/service.py` 中的 `get_repo_leaderboard` 函数
- **依赖**: 无新增依赖

---

## Non-goals

- 本变更不涉及其他 metrics 相关接口的部门过滤（如 `/repos/{repoId}/totals`、`/repos/{repoId}/metrics/monthly`）
- 不修改部门树结构或部门管理逻辑
