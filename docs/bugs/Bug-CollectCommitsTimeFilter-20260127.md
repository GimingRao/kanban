# Bug 分析报告：CollectCommits 时间过滤错误

> **创建时间**：2026-01-27
> **状态**：分析中
> **优先级**：P1

## 缺陷概述

### 问题描述
`collect_commits` 按时间获取提交时，疑似使用了“合并时间/更新时间”而非“提交时间”，导致结果不符合预期。

### 涉及模块
- 页面/接口：采集器（collector）
- 代码文件：`app/domain/collector/service.py`、`app/domain/collector/gitlab.py`

### 现象对比
| 项目 | 描述 |
|------|------|
| 当前现象 | 时间过滤后的提交集合与真实提交时间不一致 |
| 期望现象 | 仅按提交时间（commit time）进行 since 过滤 |

## 排查记录
- 2026-01-27：开始定位 `collect_commits` 时间过滤逻辑与 GitLab API 参数/字段使用方式。
