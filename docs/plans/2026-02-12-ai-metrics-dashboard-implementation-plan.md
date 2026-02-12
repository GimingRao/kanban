# AI 代码指标看板执行清单

## 🎯 任务概览

* **功能名称**: AI 代码指标看板（排行榜、趋势、明细）
* **实现思路**: 按数据维度划分独立模块（leaderboard/metrics/commits），每个模块包含 API 层和 domain 层（service + queries）
* **设计文档**: `docs/plans/2026-02-12-ai-metrics-dashboard-design.md`

## 🛠️ 执行清单

### Task 1: 创建 leaderboard 模块目录结构

* **📍 涉及文件**:
  - `app/domain/leaderboard/__init__.py` (新建)
  - `app/domain/leaderboard/service.py` (新建)
  - `app/domain/leaderboard/queries.py` (新建)
  - `app/domain/leaderboard/models.py` (新建)

* **💡 实现逻辑**:
  1. 在 `app/domain/` 目录下创建 `leaderboard` 文件夹
  2. 创建 `__init__.py`，内容为空，只添加 `from . import service, queries` 和 `__all__ = ["service", "queries"]`
  3. 创建 `models.py`，定义 Pydantic 响应模型：
     - `DepartmentLeaderboardItem`: 包含 rank, department(DepartmentInfo), metrics(MetricsInfo)
     - `UserLeaderboardItem`: 包含 rank, user(UserInfo), metrics(MetricsInfo)
     - `DepartmentInfo`: id, name, path, level
     - `UserInfo`: id, gitlab_user_id, name, username, department(DepartmentRef)
     - `MetricsInfo`: total_lines, ai_lines, human_lines, ai_ratio
     - `DepartmentRef`: id, name
     - `DepartmentLeaderboardResponse`: view, period, sort, items
     - `UserLeaderboardResponse`: view, period, sort, items
  4. 创建 `service.py`，暂时留空，只添加模块 docstring
  5. 创建 `queries.py`，暂时留空，只添加模块 docstring

* **🧪 验证方式**:
  * 运行 `python -c "from app.domain.leaderboard import service, queries; print('Import successful')" ` -> 输出 `Import successful`

* **💾 Commit**: `feat: 创建 leaderboard 模块目录结构和响应模型`

---

### Task 2: 实现部门排行榜数据查询 (queries.py)

* **📍 涉及文件**: `app/domain/leaderboard/queries.py`

* **💡 实现逻辑**:
  1. 添加导入：`from sqlalchemy import func, select, desc, and_, or_, case, literal`
  2. 添加导入：`from sqlalchemy.orm import Session`
  3. 添加导入：`from app.core.models import Department, DailyStat, User, CommitStat, Repo`
  4. 添加导入：`from datetime import date`
  5. 添加导入：`from typing import Any`
  6. 创建函数 `get_department_leaderboard_data(session, repo_id, parent_id, level, sort, start_date, end_date, limit) -> list[dict]`:
     - 使用 `func.extract('year', DailyStat.day)` 和 `func.extract('month', DailyStat.day)` 处理时间
     - 使用 CTE 或子查询获取指定层级的部门（通过 `Department.path` 计算层级）
     - 使用 `func.sum(DailyStat.added)` 聚合总代码量
     - 从 `CommitStat` 表使用 `func.sum(CommitStat.ai_generated_lines)` 聚合 AI 代码量
     - 根据 `sort` 参数动态排序：`ai_ratio` 使用 `(ai_lines / NULLIF(total_lines, 0))`，`ai_lines` 使用 `ai_lines`，`total_lines` 使用 `total_lines`
     - 使用 `.limit(limit)` 限制返回数量
     - 返回包含部门信息和指标数据的字典列表

* **🧪 验证方式**:
  * 在 Python REPL 中执行查询逻辑，确保 SQL 语法正确（可以使用 `print(stmt.compile(compile_kwargs={"literal_binds": True}))` 查看生成的 SQL）

* **💾 Commit**: `feat: 实现部门排行榜数据查询逻辑`

---

### Task 3: 实现部门排行榜服务层 (service.py)

* **📍 涉及文件**: `app/domain/leaderboard/service.py`

* **💡 实现逻辑**:
  1. 添加导入：`from sqlalchemy.orm import Session`
  2. 添加导入：`from datetime import date`
  3. 添加导入：`from typing import Any`
  4. 添加导入：`from app.core.models import Department`
  5. 添加导入：`from app.domain.departments.service import get_subdepartment_ids`
  6. 添加导入：`from . import queries`
  7. 添加导入：`from .models import DepartmentLeaderboardResponse, DepartmentLeaderboardItem, DepartmentInfo, MetricsInfo`
  8. 创建函数 `get_department_leaderboard(session, repo_id, parent_id, level, sort, year, month, limit) -> dict`:
     - 计算 `start_date = date(year, month, 1)` 和 `end_date`（下月1日）
     - 调用 `queries.get_department_leaderboard_data()` 获取原始数据
     - 将原始数据转换为响应模型：使用列表推导式创建 `DepartmentLeaderboardItem` 对象
     - 计算每个部门的 `ai_ratio = round(ai_lines / total_lines, 2) if total_lines > 0 else 0.0`
     - 计算 `human_lines = total_lines - ai_lines`
     - 添加 `rank` 字段（从1开始递增）
     - 构造并返回 `DepartmentLeaderboardResponse` 对象
  9. 添加部门存在性验证：如果 `parent_id` 不为 None 且部门不存在，抛出 `ValueError("department_not_found")`

* **🧪 验证方式**:
  * 运行 `python -c "from app.domain.leaderboard import service; print('Service loaded')" ` -> 输出 `Service loaded`

* **💾 Commit**: `feat: 实现部门排行榜服务层逻辑`

---

### Task 4: 创建 leaderboard API 路由

* **📍 涉及文件**: `app/api/leaderboards.py` (新建)

* **💡 实现逻辑**:
  1. 创建文件 `app/api/leaderboards.py`
  2. 添加导入：`from fastapi import APIRouter, Depends, HTTPException, Query`
  3. 添加导入：`from sqlalchemy.orm import Session`
  4. 添加导入：`from app.api.dependencies import get_db_session`
  5. 添加导入：`from app.domain.leaderboard import service`
  6. 创建 router：`router = APIRouter(prefix="/leaderboards", tags=["leaderboards"])`
  7. 创建端点 `GET /leaderboards/departments`:
     - 参数：`repo_id: int = Query(-1, description="仓库ID，-1表示所有仓库")`
     - 参数：`parent_id: int | None = Query(None, description="父部门ID")`
     - 参数：`level: int | None = Query(None, description="部门层级深度")`
     - 参数：`sort: str = Query("ai_ratio", description="排序字段")`
     - 参数：`year: int = Query(..., description="查询年份")`
     - 参数：`month: int = Query(..., ge=1, le=12, description="查询月份")`
     - 参数：`limit: int = Query(20, ge=1, le=100)`
     - 依赖：`session: Session = Depends(get_db_session)`
     - 验证 `sort` 在 `{"ai_ratio", "ai_lines", "total_lines"}` 中，否则抛出 HTTPException 400
     - 调用 `service.get_department_leaderboard()` 并返回结果
     - 捕获 `ValueError`，转换为对应的 HTTPException（404 或 400）

* **🧪 验证方式**:
  * 启动服务后运行 `curl http://localhost:8000/leaderboards/departments?year=2026&month=1` -> 返回 JSON 响应（可能为空列表）

* **💾 Commit**: `feat: 创建 leaderboard API 路由 - 部门排行榜`

---

### Task 5: 实现个人排行榜

* **📍 涉及文件**:
  - `app/domain/leaderboard/models.py` (修改)
  - `app/domain/leaderboard/queries.py` (修改)
  - `app/domain/leaderboard/service.py` (修改)
  - `app/api/leaderboards.py` (修改)

* **💡 实现逻辑**:
  1. 在 `models.py` 中添加 `UserLeaderboardItem` 和 `UserLeaderboardResponse` 模型
  2. 在 `queries.py` 中添加 `get_user_leaderboard_data(session, repo_id, department_id, sort, start_date, end_date, limit)`:
     - 从 `DailyStat` 表聚合用户数据，JOIN `User` 表获取用户信息
     - 外连接 `Department` 表获取部门信息
     - 添加 `department_id` 过滤条件（如果提供）
     - 从 `CommitStat` 表聚合 AI 代码量
     - 根据 `sort` 参数排序
  3. 在 `service.py` 中添加 `get_user_leaderboard(session, repo_id, department_id, sort, year, month, limit)`:
     - 计算日期范围
     - 调用查询函数
     - 转换为响应模型（包含 commits_count 统计）
  4. 在 `leaderboards.py` 中添加 `GET /leaderboards/users` 端点

* **🧪 验证方式**:
  * 运行 `curl http://localhost:8000/leaderboards/users?year=2026&month=1` -> 返回个人排行榜 JSON

* **💾 Commit**: `feat: 实现个人排行榜功能`

---

### Task 6: 创建 metrics 模块 - 目录和模型

* **📍 涉及文件**:
  - `app/domain/metrics/__init__.py` (新建)
  - `app/domain/metrics/models.py` (新建)
  - `app/domain/metrics/queries.py` (新建)
  - `app/domain/metrics/service.py` (新建)

* **💡 实现逻辑**:
  1. 创建 `app/domain/metrics/` 目录
  2. 创建 `__init__.py`，导出 service 和 queries
  3. 创建 `models.py`，定义响应模型：
     - `DataPointMetric`: year, month, metrics(total_lines, ai_lines, human_lines, ai_ratio, commits_count, active_users, workdays)
     - `DepartmentTrendResponse`: entity(type, id, name), period(start, end), data_points, summary
     - `RepoTrendResponse`: entity(type, id, name), period, data_points, summary
  4. 创建空的 `queries.py` 和 `service.py`

* **🧪 验证方式**:
  * 运行 `python -c "from app.domain.metrics import service, queries; print('OK')" ` -> 输出 `OK`

* **💾 Commit**: `feat: 创建 metrics 模块目录结构和响应模型`

---

### Task 7: 实现部门趋势查询

* **📍 涉及文件**:
  - `app/domain/metrics/queries.py` (修改)
  - `app/domain/metrics/service.py` (修改)
  - `app/domain/metrics/models.py` (修改)

* **💡 实现逻辑**:
  1. 在 `queries.py` 中添加 `get_department_trend_data(session, department_id, start_date, end_date)`:
     - 使用 `get_subdepartment_ids()` 获取部门及子部门的所有用户 ID
     - 按月聚合 `DailyStat` 数据：`func.extract('year', DailyStat.day)`, `func.extract('month', DailyStat.day)`
     - 使用 `func.sum(DailyStat.added)` 获取总代码量
     - 使用 `func.count(func.distinct(DailyStat.user_id))` 获取活跃用户数
     - 从 `CommitStat` 表按月聚合 AI 代码量
  2. 在 `service.py` 中添加 `get_department_trend(session, department_id, start_year, start_month, end_year, end_month)`:
     - 验证部门存在性
     - 计算日期范围
     - 调用查询函数
     - 计算 AI 比例和平均值
     - 构造响应模型

* **🧪 验证方式**:
  * 测试查询能正确返回月度数据点

* **💾 Commit**: `feat: 实现部门趋势查询逻辑`

---

### Task 8: 实现仓库趋势查询

* **📍 涉及文件**:
  - `app/domain/metrics/queries.py` (修改)
  - `app/domain/metrics/service.py` (修改)

* **💡 实现逻辑**:
  1. 在 `queries.py` 中添加 `get_repo_trend_data(session, repo_id, start_date, end_date)`:
     - 逻辑与部门趋势类似，但按仓库聚合
     - `repo_id=-1` 表示所有仓库
  2. 在 `service.py` 中添加 `get_repo_trend(session, repo_id, start_year, start_month, end_year, end_month)`

* **🧪 验证方式**:
  * 验证仓库趋势数据返回正确

* **💾 Commit**: `feat: 实现仓库趋势查询逻辑`

---

### Task 9: 创建 metrics API 路由

* **📍 涉及文件**: `app/api/metrics.py` (新建)

* **💡 实现逻辑**:
  1. 创建文件 `app/api/metrics.py`
  2. 设置 router：`router = APIRouter(prefix="/metrics", tags=["metrics"])`
  3. 添加 `GET /metrics/departments/trend` 端点：
     - 参数：department_id, start_year, start_month, end_year, end_month
     - 调用 `service.get_department_trend()`
     - 添加日期范围验证
  4. 添加 `GET /metrics/repos/trend` 端点：
     - 参数：repo_id, start_year, start_month, end_year, end_month
     - 调用 `service.get_repo_trend()`

* **🧪 验证方式**:
  * 运行 `curl http://localhost:8000/metrics/departments/trend?department_id=1&start_year=2025&start_month=10&end_year=2026&end_month=1`

* **💾 Commit**: `feat: 创建 metrics API 路由`

---

### Task 10: 创建 commits 模块

* **📍 涉及文件**:
  - `app/domain/commits/__init__.py` (新建)
  - `app/domain/commits/models.py` (新建)
  - `app/domain/commits/queries.py` (新建)
  - `app/domain/commits/service.py` (新建)

* **💡 实现逻辑**:
  1. 创建 `app/domain/commits/` 目录和 `__init__.py`
  2. 创建 `models.py`，定义响应模型：
     - `CommitDetail`: id, sha, message, committed_at
     - `UserRef`: id, name, username, department(DepartmentRef)
     - `RepoRef`: id, name, web_url
     - `CommitStats`: additions, files_changed, ai_lines, human_lines, ai_ratio
     - `CommitItem`: commit(CommitDetail), user(UserRef), repo(RepoRef), stats(CommitStats)
     - `CommitsResponse`: view, period, pagination, items
  3. 创建空的 `queries.py` 和 `service.py`

* **🧪 验证方式**:
  * 运行 `python -c "from app.domain.commits import service, queries; print('OK')" ` -> 输出 `OK`

* **💾 Commit**: `feat: 创建 commits 模块目录结构和响应模型`

---

### Task 11: 实现部门提交明细查询

* **📍 涉及文件**:
  - `app/domain/commits/queries.py` (修改)
  - `app/domain/commits/service.py` (修改)

* **💡 实现逻辑**:
  1. 在 `queries.py` 中添加 `get_commits_by_department(session, repo_id, department_id, start_date, end_date, page, page_size)`:
     - 使用 `get_subdepartment_ids()` 获取部门下所有用户
     - 从 `CommitStat` 表查询提交记录
     - JOIN `User`, `Department`, `Repo` 表获取完整信息
     - 添加分页逻辑（计算 offset）
     - 计算总数（用于分页响应）
  2. 在 `service.py` 中添加 `get_commits_by_department(session, repo_id, department_id, year, month, page, page_size)`:
     - 计算日期范围
     - 调用查询函数
     - 转换为响应模型
     - 计算总页数

* **🧪 验证方式**:
  * 验证查询能正确返回部门提交列表

* **💾 Commit**: `feat: 实现部门提交明细查询逻辑`

---

### Task 12: 实现仓库提交明细查询

* **📍 涉及文件**:
  - `app/domain/commits/queries.py` (修改)
  - `app/domain/commits/service.py` (修改)

* **💡 实现逻辑**:
  1. 在 `queries.py` 中添加 `get_commits_by_repo(session, repo_id, department_id, start_date, end_date, page, page_size)`:
     - 与部门提交明细类似，但按仓库过滤
     - 添加可选的 `department_id` 过滤
  2. 在 `service.py` 中添加 `get_commits_by_repo(session, repo_id, department_id, year, month, page, page_size)`

* **🧪 验证方式**:
  * 验证仓库提交明细查询正确

* **💾 Commit**: `feat: 实现仓库提交明细查询逻辑`

---

### Task 13: 创建 commits API 路由

* **📍 涉及文件**: `app/api/commits.py` (新建)

* **💡 实现逻辑**:
  1. 创建文件 `app/api/commits.py`
  2. 设置 router：`router = APIRouter(prefix="/commits", tags=["commits"])`
  3. 添加 `GET /commits/by-department` 端点：
     - 参数：repo_id, department_id, year, month, page, page_size
     - 调用 `service.get_commits_by_department()`
  4. 添加 `GET /commits/by-repo` 端点：
     - 参数：repo_id, department_id, year, month, page, page_size
     - 调用 `service.get_commits_by_repo()`

* **🧪 验证方式**:
  * 运行 `curl http://localhost:8000/commits/by-department?department_id=1&year=2026&month=1`

* **💾 Commit**: `feat: 创建 commits API 路由`

---

### Task 14: 注册新 API 路由到主应用

* **📍 涉及文件**: `app/main.py` (修改)

* **💡 实现逻辑**:
  1. 在 `app/main.py` 顶部添加导入：
     - `from app.api.leaderboards import router as leaderboards_router`
     - `from app.api.metrics import router as metrics_router`
     - `from app.api.commits import router as commits_router`
  2. 在 FastAPI 应用创建后、路由注册前（第 50 行附近），添加：
     - `app.include_router(leaderboards_router)`
     - `app.include_router(metrics_router)`
     - `app.include_router(commits_router)`

* **🧪 验证方式**:
  * 启动服务，访问 `http://localhost:8000/docs` -> 能看到新的 API 分组：leaderboards, metrics, commits

* **💾 Commit**: `feat: 注册新 API 路由到主应用`

---

### Task 15: 添加通用错误处理和验证辅助函数

* **📍 涉及文件**: `app/api/leaderboards.py` (修改), `app/api/metrics.py` (修改), `app/api/commits.py` (修改)

* **💡 实现逻辑**:
  1. 在 `app/api/` 下创建 `validators.py` (新文件)：
     - 添加 `validate_sort_field(sort: str, valid_fields: set[str]) -> None`: 如果 sort 不在有效字段中，抛出 HTTPException 400
     - 添加 `validate_year_month(year: int, month: int) -> None`: 验证年月范围
     - 添加 `validate_date_range(start_year, start_month, end_year, end_month) -> None`: 验证日期范围
  2. 在各 API 文件中导入并使用这些验证函数

* **🧪 验证方式**:
  * 测试无效参数返回 400 错误

* **💾 Commit**: `feat: 添加通用验证辅助函数`

---

### Task 16: 更新 API 文档描述

* **📍 涉及文件**: `app/main.py` (修改)

* **💡 实现逻辑**:
  1. 更新 FastAPI 应用的 `description` 字段
  2. 添加新的 API 模块说明：
     - Leaderboards: 部门和个人 AI 代码占比排行榜
     - Metrics: 部门和仓库代码占比趋势
     - Commits: 提交明细查询
  3. 确保中文描述准确

* **🧪 验证方式**:
  * 访问 `http://localhost:8000/docs` -> 检查 API 描述是否更新

* **💾 Commit**: `docs: 更新 API 文档描述`

---

## 🏁 最终验收

- [ ] 计划是否通过了"零背景测试"（无需查看代码库也能理解每一步做什么）？
- [ ] 所有变更是否 100% 覆盖了设计文档中的核心需求？
- [ ] 是否处理了关键的异常边界（如部门不存在、日期无效、空结果）？
- [ ] 路径和命名是否符合项目既有的规范和风格？

---

**生成时间**: 2026-02-12
**预期工时**: 8-12 小时
**风险等级**: 中
