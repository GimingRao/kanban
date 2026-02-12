# AI 代码指标看板设计文档

**日期**: 2026-02-12
**状态**: 待实现
**版本**: 1.0

---

## 1. 概述

### 1.1 背景

平台需要为用户提供 AI 代码使用情况的全面看板，包括排行榜、趋势分析和明细查询功能。当前系统缺乏统一的指标查询接口，需要重新设计架构以满足多维度数据展示需求。

### 1.2 目标

1. 提供 **部门 AI 代码占比排行榜**（支持二级/三级部门视图）
2. 提供 **个人 AI 代码占比排行榜**
3. 提供 **组织视图代码占比趋势**（按月分组）
4. 提供 **仓库视图代码占比趋势**（按月分组）
5. 提供 **组织/仓库视图下的提交明细**

### 1.3 设计原则

- **单一职责**：每个模块只负责一类数据
- **无历史包袱**：完全重新设计，不受现有代码限制
- **易扩展**：新增看板只需添加对应的 queries

---

## 2. 架构设计

### 2.1 目录结构

```
app/
├── api/
│   ├── dependencies.py           # 数据库依赖等
│   ├── routes.py                # 用户/仓库/部门管理接口
│   ├── leaderboards.py          # 排行榜 API (新增)
│   ├── metrics.py               # 指标趋势 API (新增)
│   └── commits.py              # 提交明细 API (新增)
│
├── domain/
│   ├── leaderboard/              # 排行榜领域 (新增)
│   │   ├── __init__.py
│   │   ├── service.py          # 业务逻辑
│   │   └── queries.py          # 数据查询
│   │
│   ├── metrics/                 # 指标领域 (新增)
│   │   ├── __init__.py
│   │   ├── service.py
│   │   └── queries.py
│   │
│   ├── commits/                 # 提交领域 (新增)
│   │   ├── __init__.py
│   │   ├── service.py
│   │   └── queries.py
│   │
│   ├── departments/             # 部门管理（保留，简化）
│   ├── processor/              # 数据处理（保留）
│   └── ...
│
└── core/
    └── models.py               # 数据模型（保留）
```

### 2.2 模块职责

| 模块 | 职责 | 核心 API |
|-----|------|---------|
| `leaderboard` | 排行榜数据聚合 | `GET /leaderboards/departments`<br>`GET /leaderboards/users` |
| `metrics` | 趋势指标数据 | `GET /metrics/departments/trend`<br>`GET /metrics/repos/trend` |
| `commits` | 提交明细查询 | `GET /commits/by-department`<br>`GET /commits/by-repo` |
| `departments` | 组织架构管理 | 部门树、用户 CRUD |

---

## 3. API 接口设计

### 3.1 排行榜模块 (`/leaderboards`)

#### 3.1.1 部门排行榜

```
GET /leaderboards/departments
```

**请求参数：**

| 参数 | 类型 | 必填 | 说明 |
|-----|------|-----|------|
| `repo_id` | int | 否 | 仓库ID，-1 表示所有仓库，默认 -1 |
| `parent_id` | int \| null | 否 | 父部门ID，null 表示顶级部门 |
| `level` | int | 否 | 部门层级深度（2=二级，3=三级） |
| `sort` | string | 否 | 排序：`ai_ratio` \| `ai_lines` \| `total_lines`，默认 `ai_ratio` |
| `year` | int | 是 | 查询年份 |
| `month` | int | 是 | 查询月份 (1-12) |
| `limit` | int | 否 | 返回数量，默认 20，最大 100 |

**响应结构：**

```json
{
  "view": {
    "type": "department",
    "repo_id": -1,
    "level": 2
  },
  "period": {
    "year": 2026,
    "month": 1
  },
  "sort": "ai_ratio",
  "items": [
    {
      "rank": 1,
      "department": {
        "id": 10,
        "name": "研发中心-前端组",
        "path": "1/5/10/",
        "level": 2
      },
      "metrics": {
        "total_lines": 15000,
        "ai_lines": 7500,
        "human_lines": 7500,
        "ai_ratio": 0.5
      }
    }
  ]
}
```

#### 3.1.2 个人排行榜

```
GET /leaderboards/users
```

**请求参数：**

| 参数 | 类型 | 必填 | 说明 |
|-----|------|-----|------|
| `repo_id` | int | 否 | 仓库ID，-1 表示所有仓库，默认 -1 |
| `department_id` | int \| null | 否 | 按部门过滤 |
| `sort` | string | 否 | 排序：`ai_ratio` \| `ai_lines` \| `total_lines`，默认 `ai_ratio` |
| `year` | int | 是 | 查询年份 |
| `month` | int | 是 | 查询月份 (1-12) |
| `limit` | int | 否 | 返回数量，默认 20，最大 100 |

**响应结构：**

```json
{
  "view": {
    "type": "user",
    "repo_id": -1,
    "department_id": null
  },
  "period": {
    "year": 2026,
    "month": 1
  },
  "sort": "ai_ratio",
  "items": [
    {
      "rank": 1,
      "user": {
        "id": 100,
        "gitlab_user_id": 1234,
        "name": "张三",
        "username": "zhangsan",
        "department": {
          "id": 10,
          "name": "前端组"
        }
      },
      "metrics": {
        "total_lines": 5000,
        "ai_lines": 3000,
        "human_lines": 2000,
        "ai_ratio": 0.6,
        "commits_count": 15
      }
    }
  ]
}
```

### 3.2 指标模块 (`/metrics`)

#### 3.2.1 部门趋势

```
GET /metrics/departments/trend
```

**请求参数：**

| 参数 | 类型 | 必填 | 说明 |
|-----|------|-----|------|
| `department_id` | int | 是 | 部门ID |
| `start_year` | int | 是 | 起始年份 |
| `start_month` | int | 是 | 起始月份 (1-12) |
| `end_year` | int | 是 | 结束年份 |
| `end_month` | int | 是 | 结束月份 (1-12) |

**响应结构：**

```json
{
  "entity": {
    "type": "department",
    "id": 10,
    "name": "前端组"
  },
  "period": {
    "start": "2025-10-01",
    "end": "2026-01-31"
  },
  "data_points": [
    {
      "year": 2025,
      "month": 10,
      "metrics": {
        "total_lines": 12000,
        "ai_lines": 4000,
        "human_lines": 8000,
        "ai_ratio": 0.33,
        "commits_count": 80,
        "active_users": 12,
        "workdays": 22
      }
    }
  ],
  "summary": {
    "avg_total_lines": 13500,
    "avg_ai_ratio": 0.4
  }
}
```

#### 3.2.2 仓库趋势

```
GET /metrics/repos/trend
```

**请求参数：**

| 参数 | 类型 | 必填 | 说明 |
|-----|------|-----|------|
| `repo_id` | int | 是 | 仓库ID，-1 表示所有仓库 |
| `start_year` | int | 是 | 起始年份 |
| `start_month` | int | 是 | 起始月份 |
| `end_year` | int | 是 | 结束年份 |
| `end_month` | int | 是 | 结束月份 |

**响应结构：** 与部门趋势类似，`entity.type` 为 `repo`。

### 3.3 提交模块 (`/commits`)

#### 3.3.1 部门提交明细

```
GET /commits/by-department
```

**请求参数：**

| 参数 | 类型 | 必填 | 说明 |
|-----|------|-----|------|
| `repo_id` | int | 否 | 仓库ID，-1 表示所有仓库，默认 -1 |
| `department_id` | int | 是 | 部门ID |
| `year` | int | 是 | 查询年份 |
| `month` | int | 是 | 查询月份 |
| `page` | int | 否 | 页码，默认 1 |
| `page_size` | int | 否 | 每页数量，默认 20，最大 100 |

**响应结构：**

```json
{
  "view": {
    "type": "department",
    "department_id": 10,
    "repo_id": -1
  },
  "period": {
    "year": 2026,
    "month": 1
  },
  "pagination": {
    "page": 1,
    "page_size": 20,
    "total": 150,
    "total_pages": 8
  },
  "items": [
    {
      "commit": {
        "id": 12345,
        "sha": "abc123def456...",
        "message": "feat: add new feature",
        "committed_at": "2026-01-15T10:30:00Z"
      },
      "user": {
        "id": 100,
        "name": "张三",
        "username": "zhangsan",
        "department": {
          "id": 10,
          "name": "前端组"
        }
      },
      "repo": {
        "id": 5,
        "name": "frontend-app",
        "web_url": "https://gitlab.example.com/frontend-app"
      },
      "stats": {
        "additions": 150,
        "files_changed": 3,
        "ai_lines": 90,
        "human_lines": 60,
        "ai_ratio": 0.6
      }
    }
  ]
}
```

#### 3.3.2 仓库提交明细

```
GET /commits/by-repo
```

**请求参数：**

| 参数 | 类型 | 必填 | 说明 |
|-----|------|-----|------|
| `repo_id` | int | 是 | 仓库ID |
| `department_id` | int \| null | 否 | 按部门过滤 |
| `year` | int | 是 | 查询年份 |
| `month` | int | 是 | 查询月份 |
| `page` | int | 否 | 页码 |
| `page_size` | int | 否 | 每页数量 |

**响应结构：** 与部门提交明细类似，`view.type` 为 `repo`。

---

## 4. 数据库查询设计

### 4.1 现有索引利用

| 索引名 | 用途 |
|-------|------|
| `ix_commit_stats_repo_user_time` | 排行榜和趋势查询 |
| `ix_departments_path` | 部门层级查询 |
| `ix_daily_stats_repo_user_day` | 提交明细查询 |
| `ix_ai_code_records_repo_id` | AI 代码匹配 |

### 4.2 查询优化策略

1. **部门层级聚合**：使用 CTE (Common Table Expression) 处理
2. **AI 代码统计**：单独查询后内存合并，避免复杂 JOIN
3. **分页查询**：使用 cursor 优化大数据集

---

## 5. 错误处理

### 5.1 统一错误响应格式

```json
{
  "error": {
    "code": "DEPARTMENT_NOT_FOUND",
    "message": "部门不存在",
    "details": {
      "department_id": 999
    }
  }
}
```

### 5.2 错误码定义

| 错误码 | 说明 |
|-------|------|
| `DEPARTMENT_NOT_FOUND` | 部门不存在 |
| `REPO_NOT_FOUND` | 仓库不存在 |
| `INVALID_DATE_RANGE` | 日期范围无效 |
| `INVALID_LEVEL` | 部门层级无效 |
| `INVALID_SORT_FIELD` | 排序字段无效 |

---

## 6. 决策记录

| 决策 | 理由 |
|-----|------|
| 创建独立的 leaderboard/metrics/commits 模块 | 职责清晰，易于扩展，无历史包袱 |
| 按数据维度而非功能划分模块 | 代码组织更清晰，便于维护 |
| 统一 API 响应格式 | 前端集成更简单 |
| 分离查询逻辑到 queries.py | 数据访问层独立，便于单元测试 |

---

## 7. 后续工作

- [ ] 实现 leaderboard 模块
- [ ] 实现 metrics 模块
- [ ] 实现 commits 模块
- [ ] 更新 departments 模块（简化）
- [ ] API 路由注册
- [ ] 单元测试
- [ ] API 文档生成
