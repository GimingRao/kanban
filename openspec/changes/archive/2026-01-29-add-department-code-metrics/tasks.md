## 1. 创建部门指标服务层

- [x] 1.1 创建 `app/domain/departments/metrics_service.py` 文件
- [x] 1.2 实现 `get_department_monthly_metrics()` 函数：查询部门月度人均指标
- [x] 1.3 实现 `get_department_workday_metrics()` 函数：查询部门每工作日人均指标
- [x] 1.4 实现 `get_department_daily_metrics()` 函数：查询部门日均指标
- [x] 1.5 添加 `_get_department_user_ids()` 辅助函数：获取部门及子部门用户 ID 列表

## 2. 创建部门指标 API 路由模块

- [x] 2.1 创建 `app/api/department_metrics.py` 文件
- [x] 2.2 在 `department_metrics.py` 中添加 `MonthlyMetricData` Pydantic 模型（月度数据项）
- [x] 2.3 添加 `MonthlyMetricsResponse` Pydantic 模型（月度指标响应）
- [x] 2.4 添加 `WorkdayMetricsResponse` Pydantic 模型（工作日指标响应）
- [x] 2.5 添加 `DailyMetricsResponse` Pydantic 模型（日均指标响应）
- [x] 2.6 创建 `router = APIRouter(prefix="/departments", tags=["department-metrics"])`
- [x] 2.7 添加 `GET /departments/{department_id}/metrics/monthly` 路由
- [x] 2.8 添加 `GET /departments/{department_id}/metrics/workdays` 路由
- [x] 2.9 添加 `GET /departments/{department_id}/metrics/daily` 路由
- [x] 2.10 添加 `_ensure_department()` 辅助函数验证部门存在性
- [x] 2.11 添加 `_validate_date_range()` 辅助函数验证时间范围参数

## 3. 更新模块导出

- [x] 3.1 在 `app/domain/departments/__init__.py` 中导出 metrics_service
- [x] 3.2 在 `app/api/__init__.py` 中导入并合并 department_metrics router

## 4. 测试验证

- [x] 4.1 手动测试部门月度指标 API（使用 curl 或 Postman）
- [x] 4.2 验证递归查询子部门功能
- [x] 4.3 验证 department_id=-1 查询未分配部门用户
- [x] 4.4 验证时间范围参数校验（起始月份 > 结束月份应返回错误）
- [x] 4.5 验证空数据处理（无数据时返回零值而非错误）
