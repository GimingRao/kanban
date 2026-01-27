# Bug 分析报告：WhitespaceStillModified

> **创建时间**：2026-01-27 14:09
> **状态**：分析中
> **优先级**：P1

---

## 缺陷概述

### 问题描述
- 去掉空格后代码未实际变更，但仍被判定为修改（diff 显示为修改）。

### 涉及模块
- 页面/接口：疑似采集器相关接口（collector）
- 代码文件：pp/domain/collector/service.py（关注 collect_commits）

### 现象对比
| 项目 | 描述 |
|------|------|
| 当前现象 | 仅空白差异（如空格/缩进）仍被计为修改 |
| 期望现象 | 忽略空白差异，不应计为修改 |

### 入参信息
`json
{}
`

---

## 数据流图（待完善）

`mermaid
flowchart TD
    A[collect_commits] --> B[获取提交/变更]
    B --> C[计算 diff/修改统计]
    C --> D[持久化/返回结果]
`

---

## 可能原因分析（待完善）

- 待代码分析后补充。

---

## 排查过程记录

### 第 1 轮排查 - 2026-01-27 14:09
- 已创建追踪文档
- 下一步：阅读 collect_commits 与 diff 计算逻辑

## 可能原因分析（更新）
- 原因 1：`_count_diff_lines` 仅过滤空行/注释行，但没有消除“去空格后等价”的增删行配对，导致空白差异仍被统计为修改。

## 根因确认
- 位置：`app/domain/collector/service.py:54`
- 说明：对 diff 的 `+/-` 行仅做逐行计数（在过滤后），未进行空白归一化比较。

## 修复方案（已实施）
- 在 `_count_diff_lines` 中加入“空白归一化 + Counter 抵消”逻辑：
  - 使用 `re.sub(r"\s+", "", line)` 将所有空白压缩移除
  - 对归一化后的新增/删除行做计数并抵消共同部分
  - 仅统计剩余差异

## 回归测试（已添加）
- 新增：`tests/test_collector_diff.py`
  - `test_count_diff_lines_ignores_whitespace_only_changes`
  - `test_count_diff_lines_counts_real_changes`
