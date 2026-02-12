# Kanban Metrics API 文档

## API 路由概览

### 新 API 体系（推荐使用）

| 路由 | 功能 | 模块 |
|--------|------|------|
| `/leaderboards/departments` | 部门排行榜（支持二级/三级部门视图） | leaderboards.py |
| `/leaderboards/users` | 个人排行榜 | leaderboards.py |
| `/metrics/departments/trend` | 部门代码占比趋势（按月分组） | metrics.py |
| `/metrics/repos/trend` | 仓库代码占比趋势（按月分组） | metrics.py |
| `/commits/by-department` | 部门视图下的提交明细 | commits.py |
| `/commits/by-repo` | 仓库视图下的提交明细 | commits.py |

### 管理接口（保留）

| 路由 | 功能 | 模块 |
|--------|------|------|
| `/repos` | 列出仓库 | routes.py |
| `/repos/{id}/metrics/daily` | 仓库日度指标 | routes.py |
| `/repos/{id}/totals` | 仓库总计 | routes.py |
| `/departments/tree` | 部门树 | routes.py |
| `/departments/{id}/users` | 部门用户列表 | routes.py |
| `PATCH /users/department` | 批量更新用户部门 | routes.py |
| `PATCH /users/{id}` | 更新用户信息 | routes.py |
| `POST /departments` | 创建部门 | routes.py |
| `DELETE /departments/{id}` | 删除部门 | routes.py |

### 已删除的旧接口

以下接口已被删除，请前端迁移到新 API：

| 旧接口 | 替代方案 | 删除原因 |
|---------|----------|----------|
| `GET /repos/{id}/leaderboard` | `/leaderboards/users?repo_id=X` | 功能重复 |
| `GET /repos/{id}/metrics/monthly` | `/metrics/repos/trend` | 功能重复 |
| `GET /repos/{id}/users/{uid}/commits` | `/commits/by-repo` | 功能重复 |

## 新 API 详细说明

### 排行榜接口

#### 部门排行榜
```
GET /leaderboards/departments?repo_id=-1&parent_id=1&level=2&sort=ai_ratio&year=2026&month=1&limit=20
```

**参数：**
- `repo_id`: 仓库 ID（-1 表示所有仓库）
- `parent_id`: 父部门 ID（null 表示顶级部门）
- `level`: 部门层级深度（2=二级部门，3=三级部门）
- `sort`: 排序字段（ai_ratio, ai_lines, total_lines）
- `year`: 查询年份
- `month`: 查询月份
- `limit`: 返回数量

#### 个人排行榜
```
GET /leaderboards/users?repo_id=-1&department_id=1&sort=ai_ratio&year=2026&month=1&limit=20
```

**参数：**
- `repo_id`: 仓库 ID（-1 表示所有仓库）
- `department_id`: 部门 ID（null 表示未分配部门）
- `sort`: 排序字段（ai_ratio, ai_lines, total_lines）
- `year`: 查询年份
- `month`: 查询月份
- `limit`: 返回数量

### 趋势接口

#### 部门趋势
```
GET /metrics/departments/trend?department_id=1&start_year=2026&start_month=1&end_year=2026&end_month=2
```

**响应数据：**
- 按月分组的代码统计数据
- 每月：total_lines, ai_lines, human_lines, ai_ratio
- 每月：提交次数、活跃用户数

#### 仓库趋势
```
GET /metrics/repos/trend?repo_id=1&start_year=2026&start_month=1&end_year=2026&end_month=2
```

**响应数据：**
- 按月分组的代码统计数据
- 每月：total_lines, ai_lines, human_lines, ai_ratio
- 每月：提交次数、活跃用户数

### 提交明细接口

#### 部门视图提交明细
```
GET /commits/by-department?repo_id=-1&department_id=1&year=2026&month=1&page=1&page_size=20
```

**响应数据：**
- 分页信息：total, page, page_size, total_pages
- 提交列表：commit_sha, committed_at, additions, ai_generated_lines, human_generated_lines, ai_ratio

#### 仓库视图提交明细
```
GET /commits/by-repo?repo_id=1&department_id=1&year=2026&month=1&page=1&page_size=20
```

**响应数据：**
- 分页信息：total, page, page_size, total_pages
- 提交列表：commit_sha, committed_at, additions, ai_generated_lines, human_generated_lines, ai_ratio
- 包含仓库名称和 URL

## 迁移指南

1. **部门排行榜**: 使用 `/leaderboards/departments` 替代 `/repos/{id}/leaderboard`
2. **仓库月度指标**: 使用 `/metrics/repos/trend` 替代 `/repos/{id}/metrics/monthly`
3. **仓库用户提交**: 使用 `/commits/by-repo` 替代 `/repos/{id}/users/{uid}/commits`
