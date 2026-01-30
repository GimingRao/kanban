# Department Metrics Spec

## Overview

基于部门维度的代码统计功能，支持递归查询子部门数据，提供月度人均指标、时间窗口汇总指标和当前月日均指标查询能力。

## ADDED Requirements

### Requirement: 部门月度人均指标查询

系统必须提供按部门维度的月度人均代码指标查询：

**API**: `GET /departments/{department_id}/metrics/monthly`

**参数**:
- `department_id`: 部门 ID（必需）
  - `-1`: 查询未分配部门的用户指标
  - 其他值: 查询该部门及所有子部门的用户指标
- `start_year`, `start_month`: 起始月份（必需）
- `end_year`, `end_month`: 结束月份（必需）

**行为**:
1. 根据 department_id 获取该部门及所有子部门的用户（使用 path LIKE 匹配）
2. 对每个月分别统计：
   - 总新增代码行数 (`total_added`)
   - 总删除代码行数 (`total_deleted`)
   - 净增代码行数 (`net_lines`)
   - 提交次数 (`commits`)
   - 活跃用户数 (`active_users`)
   - 工作日数 (`workdays`)
   - 人均新增 (`avg_per_person = total_added / active_users`)
   - 人均删除 (`avg_per_person_deleted = total_deleted / active_users`)
3. 返回每个月的时间序列数据及整体汇总

**返回数据**:
```json
{
  "department_id": 1,
  "department_name": "研发部",
  "period": {
    "start": "2025-01-01",
    "end": "2025-03-31"
  },
  "monthly_data": [
    {
      "year": 2025,
      "month": 1,
      "total_added": 15000,
      "total_deleted": 5000,
      "net_lines": 10000,
      "commits": 200,
      "active_users": 10,
      "workdays": 22,
      "avg_per_person": 1500.0,
      "avg_per_person_deleted": 500.0
    }
  ],
  "summary": {
    "total_added": 45000,
    "total_deleted": 15000,
    "avg_per_person": 1500.0,
    "avg_per_person_deleted": 500.0
  }
}
```

#### Scenario: 查询单个部门的月度指标

- **WHEN** 请求 GET /departments/1/metrics/monthly?start_year=2025&start_month=1&end_year=2025&end_month=3
- **THEN** 系统返回部门 1 及其所有子部门用户的月度指标数据

#### Scenario: 查询未分配部门用户的月度指标

- **WHEN** 请求 GET /departments/-1/metrics/monthly?start_year=2025&start_month=1&end_year=2025&end_month=3
- **THEN** 系统返回未分配部门用户的月度指标数据

#### Scenario: 部门不存在时返回空数据

- **WHEN** 请求的 department_id 不存在
- **THEN** 系统返回空 monthly_data 列表和零值汇总

### Requirement: 部门时间窗口人均每工作日指标查询

系统必须提供按部门维度的多月平均每工作日人均指标：

**API**: `GET /departments/{department_id}/metrics/workdays`

**参数**:
- `department_id`: 部门 ID（必需，规则同上）
- `start_year`, `start_month`: 起始月份（必需）
- `end_year`, `end_month`: 结束月份（必需）

**行为**:
1. 获取该部门及所有子部门的用户
2. 统计整个时间窗口：
   - 总新增代码行数
   - 总删除代码行数
   - 总活跃用户数
   - 总工作日数（每个月工作日之和）
3. 计算平均值：
   - 每人每工作日新增 = 总新增 / 总活跃用户数 / 总工作日数
   - 每人每工作日删除 = 总删除 / 总活跃用户数 / 总工作日数

**返回数据**:
```json
{
  "department_id": 1,
  "department_name": "研发部",
  "period": {
    "start": "2025-01-01",
    "end": "2025-03-31"
  },
  "total_added": 45000,
  "total_deleted": 15000,
  "total_users": 10,
  "total_workdays": 66,
  "added_per_user_per_workday": 68.18,
  "deleted_per_user_per_workday": 22.73
}
```

#### Scenario: 查询部门多月平均每工作日人均指标

- **WHEN** 请求 GET /departments/1/metrics/workdays?start_year=2025&start_month=1&end_year=2025&end_month=3
- **THEN** 系统计算并返回该部门用户在这三个月的每人每工作日平均指标

#### Scenario: 时间窗口内无数据时返回零值

- **WHEN** 请求的时间窗口内部门用户无任何代码提交
- **THEN** 系统返回 total_added=0, total_deleted=0, added_per_user_per_workday=0, deleted_per_user_per_workday=0

### Requirement: 部门当前月份日均指标查询

系统必须提供指定部门当前月份的日均新增/删除代码量：

**API**: `GET /departments/{department_id}/metrics/daily`

**参数**:
- `department_id`: 部门 ID（必需，规则同上）
- `year`, `month`: 查询月份（必需，默认为当前月份）

**行为**:
1. 获取该部门及所有子部门的用户
2. 统计指定月份：
   - 总新增代码行数
   - 总删除代码行数
   - 工作日数
3. 计算日均指标：
   - 日均新增 = 总新增 / 工作日数
   - 日均删除 = 总删除 / 工作日数

**返回数据**:
```json
{
  "department_id": 1,
  "department_name": "研发部",
  "year": 2025,
  "month": 1,
  "total_added": 15000,
  "total_deleted": 5000,
  "workdays": 22,
  "added_per_day": 681.82,
  "deleted_per_day": 227.27
}
```

#### Scenario: 查询部门当前月份日均指标

- **WHEN** 请求 GET /departments/1/metrics/daily?year=2025&month=1
- **THEN** 系统返回该部门用户在 2025 年 1 月的日均新增和删除代码量

#### Scenario: 未指定月份时使用当前月份

- **WHEN** 请求 GET /departments/1/metrics/daily（不指定 year 和 month）
- **THEN** 系统使用当前年份和月份进行统计

## Constraints

### C-001: 部门递归查询

- 使用 `path LIKE '{department.path}%'` 匹配所有子部门
- `department_id = -1` 表示查询未分配部门的用户
- 部门不存在时返回空数据而非错误

### C-002: 参数验证

- `start_year/start_month` 和 `end_year/end_month` 必须构成有效的时间范围
- 起始月份不能晚于结束月份
- 月份必须在 1-12 范围内

### C-003: 数据聚合规则

- 活跃用户数：指定时间窗口内有代码提交的唯一用户数
- 工作日数：排除周末和法定节假日的实际工作日数
- 人均计算：总指标 / 活跃用户数（避免除以零）

### C-004: 空值处理

- 当部门无用户或无数据时，返回零值而非 null
- 当活跃用户数为 0 时，人均指标为 0

## Dependencies

- `DailyStat` 表提供日聚合数据
- `Department` 表提供部门树结构
- `User` 表提供用户与部门关联
- `utils/workdays.py` 提供工作日计算函数
- 部门用户查询复用 `Organization Management` 的 path 匹配逻辑

## Data Models

参见 `app/core/models.py`:
- `DailyStat`: 日聚合统计 (repo_id, user_id, day, additions, deletions)
- `Department`: 部门实体 (id, name, parent_id, path)
- `User`: 用户实体 (id, gitlab_user_id, department_id)

## API Endpoints

- `GET /departments/{department_id}/metrics/monthly` - 部门月度人均指标
- `GET /departments/{department_id}/metrics/workdays` - 部门每工作日人均指标
- `GET /departments/{department_id}/metrics/daily` - 部门日均指标

## Performance Considerations

- 使用索引查询：(user_id, day) 索引用于日聚合数据
- 部门递归查询使用 path LIKE，确保 path 字段有索引
- 时间窗口查询限制在合理范围内（建议不超过 36 个月）
