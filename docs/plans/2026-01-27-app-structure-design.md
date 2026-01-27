# App 目录结构重构设计

**日期**: 2026-01-27
**目标**: 重构 app 目录，采用分层架构 + 模块化设计

---

## 1. 背景

当前 app 目录包含 13 个文件平铺存放，职责边界模糊：
- API 路由、业务逻辑、数据模型、工具函数混在一起
- 导入路径不清晰（如 `from .processor import ...`）
- 难以独立测试业务逻辑
- 添加新功能（如支持其他代码托管平台）时改动范围大

---

## 2. 目标

1. **分层架构** - 清晰区分 models、services、handlers
2. **功能模块分组** - collector、processor、api 等功能分离
3. **提高可维护性** - 代码组织清晰，易于定位
4. **提高可测试性** - 业务逻辑独立，便于单元测试

---

## 3. 设计方案

### 3.1 目标目录结构

```
app/
├── __init__.py           # 导出 get_settings
├── main.py               # FastAPI 应用入口
│
├── core/                 # 核心层：基础设施
│   ├── __init__.py
│   ├── config.py         # 配置管理
│   ├── db.py             # 数据库会话
│   └── models.py         # 所有数据模型
│
├── domain/               # 领域服务层：业务逻辑
│   ├── __init__.py
│   ├── collector/        # commit 收集模块
│   │   ├── __init__.py
│   │   ├── service.py    # collect_commits 核心逻辑
│   │   └── gitlab.py     # GitLab 客户端
│   ├── processor/        # 数据处理模块
│   │   ├── __init__.py
│   │   ├── service.py    # process_commit_stats, get_monthly_avg
│   │   └── filters.py    # 代码行过滤
│   └── scheduler/        # 调度模块
│       ├── __init__.py
│       └── service.py    # build_scheduler, _run_for_repo
│
├── api/                  # API 层：对外接口
│   ├── __init__.py
│   ├── routes.py         # 路由定义
│   └── dependencies.py   # FastAPI 依赖
│
└── utils/                # 工具模块
    ├── __init__.py
    └── workdays.py       # 工作日计算
```

### 3.2 层间依赖

```
main.py
   │
   ▼
api/ (routes.py, dependencies.py)
   │
   ▼ 调用
domain/ (collector/, processor/, scheduler/)
   │
   ▼ 使用
core/ (models.py, db.py, config.py)
   │
   ▼ 被所有层使用
utils/ (workdays.py)
```

**依赖规则**: api → domain → core，禁止反向依赖

### 3.3 模块职责

| 层 | 模块 | 职责 |
|---|------|------|
| **api** | routes.py | 处理 HTTP 请求，返回 JSON |
| **domain** | collector.service | 从 GitLab 获取 commit，解析 diff |
| **domain** | processor.service | 处理 commit 数据，生成统计 |
| **domain** | scheduler.service | 定时任务调度 |
| **domain** | collector.gitlab | GitLab API 客户端 |
| **domain** | processor.filters | 过滤注释、排除非代码文件 |
| **core** | models | SQLAlchemy 数据模型 |
| **core** | db | 数据库会话管理 |
| **core** | config | YAML 配置加载 |
| **utils** | workdays | 中国工作日计算 |

---

## 4. 迁移计划

### 阶段 1: 创建目录结构
创建空目录：core/, domain/collector/, domain/processor/, domain/scheduler/, api/, utils/

### 阶段 2: 移动核心模块
```
app/config.py   → app/core/config.py
app/db.py       → app/core/db.py
app/models.py   → app/core/models.py
```

### 阶段 3: 移动领域服务
```
app/gitlab_client.py        → app/domain/collector/gitlab.py
app/collector.py            → app/domain/collector/service.py
app/filters.py              → app/domain/processor/filters.py
app/processor.py            → app/domain/processor/service.py
app/scheduler.py            → app/domain/scheduler/service.py
```

### 阶段 4: 移动 API 和工具
```
app/api.py                  → app/api/routes.py
                             新建 app/api/dependencies.py
app/workdays.py             → app/utils/workdays.py
```

### 阶段 5: 更新所有导入路径

---

## 5. 设计优势

| 方面 | 现状 | 重构后 |
|------|------|--------|
| **可维护性** | 13 个文件平铺，边界模糊 | 按层分组，职责清晰 |
| **可测试性** | 业务逻辑耦合在 API 中 | domain 层独立，易于单元测试 |
| **可扩展性** | 添加新数据源需修改多处 | 新增 domain 模块即可 |
| **导入清晰度** | `from .processor import ...` | `from app.domain.processor.service import ...` |
