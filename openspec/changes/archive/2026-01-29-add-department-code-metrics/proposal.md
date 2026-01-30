## Why

当前系统仅支持按仓库维度统计代码指标，无法按部门进行团队维度的绩效分析。部门管理者需要查看本部门及子部门的代码贡献情况，以便进行团队管理和绩效评估。

## What Changes

添加部门维度的代码统计 API：
- 按部门统计每个月的人均代码增加/减少（支持递归查询子部门）
- 按部门统计几个月平均的每人每工作日代码增删
- 查询指定部门当前月份的日均新增/删除代码量

## Capabilities

### New Capabilities
- `department-metrics`: 部门代码统计功能，提供按部门维度的代码指标查询能力，包括月度人均指标、时间窗口汇总指标，支持递归查询子部门数据

### Modified Capabilities
- 无

## Impact

- 新增 API 文件：`app/api/department_metrics.py`
- 依赖现有功能：`DailyStat` 日聚合统计、`Department` 部门树结构、工作日计算工具
- 新增部门与用户递归查询逻辑（复用 `Organization Management` 的 path 匹配机制）
