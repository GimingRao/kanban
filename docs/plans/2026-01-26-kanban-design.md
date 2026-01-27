# 看板指标设计（GitLab）

日期：2026-01-26

## 目标
构建一个简单的看板后端，统计每个仓库/每个人的每月日均代码贡献行数（新增/删除），数据来自 GitLab 提交。日均以当月总行数除以中国大陆工作日天数（当月进行中则按月初至今日），按本地时区切分日界。过滤空行、注释行、文件移动，以及文档/配置文件。

## 范围
- 只统计代码行数（新增/删除）。
- 排除 merge commit，避免重复计数（commit SHA 去重）。
- 不区分分支，不按项目组汇总。
- 提供最近 12 个月查询接口。
- 每日定时增量采集。

## 数据来源
- GitLab API（个人 Access Token）。
- 仓库列表写在本地配置文件中。

## 核心规则
- 跳过 merge commit（多父提交）。
- commit SHA 唯一，已处理的提交不再重复计算。
- 跳过纯重命名/文件移动且无内容变更的文件。
- 文件扩展名排除：.md、.markdown、.json、.yml、.yaml。
- 空行与注释行过滤：按扩展名匹配正则（可配置）。
- 月日均 = 当月总行数 / 中国大陆工作日天数（当月进行中则按月初至今日）。
- 日界按本地时区划分。

## 架构
### 组件
1. collector
   - 按仓库增量拉取 GitLab 提交列表。
   - 获取提交 diff 与文件变更。
2. processor
   - 过滤扩展名、空行与注释行。
   - 计算每个提交的新增/删除行数。
3. api
   - 提供月度指标查询接口。
4. scheduler
   - 每日定时任务。
   - 可选的按天/按月回填任务。

### 数据流
1. 从配置读取仓库列表。
2. 按仓库拉取上次游标之后的提交。
3. 对每个提交：
   - 若为 merge commit 则跳过。
   - 若 SHA 已存在则跳过。
   - 获取 diff；纯重命名不计。
   - 过滤文档/配置文件、空行与注释行。
   - 聚合到作者 + 本地日期的新增/删除行数。
4. 写入提交级别统计，并增量更新日统计。
5. API 基于日统计聚合月度日均。

## 数据模型（PostgreSQL）
- repos(id, gitlab_project_id, name)
- users(id, gitlab_user_id, username, email)
- commit_stats(commit_sha, repo_id, author_id, commit_time_local, added_lines, deleted_lines)
- daily_stats(repo_id, author_id, date_local, added_lines, deleted_lines)
- job_state(repo_id, last_seen_commit_time, last_seen_commit_sha)

说明：
- commit_sha 建唯一索引，保证去重。
- daily_stats 支持月度快速聚合。

## 接口
- GET /metrics/monthly?months=12
  - 返回最近 N 个月按仓库/人员的日均新增/删除行数。

可选：
- GET /metrics/daily?from=YYYY-MM-DD&to=YYYY-MM-DD

## 调度
- 每天 01:00（本地时区）执行增量采集。
- 支持按天/按月回填，便于规则调整或历史修正。

## 错误处理
- GitLab API 超时/限流：指数退避重试。
- 单仓库失败不影响其他仓库。
- 记录失败原因与重试次数。

## 测试
- 行过滤规则单测（空行/注释/扩展名排除）。
- merge commit 排除与 SHA 去重单测。
- 中国大陆工作日计算单测（含调休）。
- API 返回结构与聚合结果测试。

## 未决问题
- 初始范围内无。
