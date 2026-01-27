# 看板指标实现执行清单

## 🎯 任务概览

* **功能名称**: GitLab 看板指标采集与查询
* **实现思路**: 通过 GitLab SDK 增量拉取提交，过滤无效行与文件，落库日统计，API 聚合月度日均（工作日口径）。
* **设计文档**: `docs/plans/2026-01-26-kanban-design.md`

## 🛠️ 执行清单

### Task 1: 初始化 Python 项目结构

* **📍 涉及文件**: `pyproject.toml`
* **💡 实现逻辑**:
    1. 创建最小 Python 项目配置，设置 Python 版本与基础元信息。
    2. 预留依赖管理入口（后续任务补充依赖）。
* **🧪 验证方式**:
    * `python -c "import sys; print(sys.version)"` -> 输出 Python 版本
* **💾 Commit**: `chore: init python project metadata`

### Task 2: 添加依赖清单

* **📍 涉及文件**: `requirements.txt`
* **💡 实现逻辑**:
    1. 添加核心依赖：`fastapi`, `uvicorn`, `python-gitlab`, `sqlalchemy`, `psycopg`, `alembic`, `apscheduler`, `pydantic`, `python-dotenv`, `chinese-calendar`, `httpx`。
    2. 添加测试依赖：`pytest`, `pytest-asyncio`。
* **🧪 验证方式**:
    * `python -c "print('deps file created')"` -> 输出 `deps file created`
* **💾 Commit**: `chore: add requirements list`

### Task 3: 定义配置与环境变量加载

* **📍 涉及文件**: `app/config.py`, `app/__init__.py`
* **💡 实现逻辑**:
    1. 新建 `app/config.py`，使用 Pydantic 定义配置类（GitLab token、base url、本地时区、数据库 DSN、仓库列表路径、调度时间）。
    2. 支持 `.env` 加载（使用 `python-dotenv`）。
    3. 在 `app/__init__.py` 中暴露 `get_settings()` 便于复用。
* **🧪 验证方式**:
    * `python -c "from app.config import get_settings; print(get_settings().timezone)"` -> 输出配置中的时区
* **💾 Commit**: `feat: add config loading`

### Task 4: 建立数据库连接与模型

* **📍 涉及文件**: `app/db.py`, `app/models.py`
* **💡 实现逻辑**:
    1. `app/db.py` 中创建 SQLAlchemy engine/session 工厂。
    2. `app/models.py` 定义表：`repos`, `users`, `commit_stats`, `daily_stats`, `job_state`，并设置必要索引（如 `commit_sha` 唯一）。
    3. 明确字段类型：时间统一存本地时区的 `timestamp` 或 `date`。
* **🧪 验证方式**:
    * `python -c "from app.db import Base; print(Base.metadata.tables.keys())"` -> 输出表名列表
* **💾 Commit**: `feat: add db models`

### Task 5: 初始化迁移脚本并生成首版 schema

* **📍 涉及文件**: `alembic.ini`, `alembic/env.py`, `alembic/versions/0001_init.py`
* **💡 实现逻辑**:
    1. 初始化 Alembic 并指向 `app.db.Base`。
    2. 创建首个迁移文件，包含 5 张表结构。
* **🧪 验证方式**:
    * `alembic upgrade head` -> 无错误退出
* **💾 Commit**: `feat: add initial db migration`

### Task 6: 实现文件与行过滤规则

* **📍 涉及文件**: `app/filters.py`
* **💡 实现逻辑**:
    1. 定义排除扩展名集合：`.md`, `.markdown`, `.json`, `.yml`, `.yaml`。
    2. 建立“扩展名 -> 注释正则”映射（可配置默认值）。
    3. 提供 `filter_lines(ext, lines)`，去空行与注释行。
* **🧪 验证方式**:
    * `pytest -q tests/test_filters.py` -> `PASSED`
* **💾 Commit**: `feat: add line and file filters`

### Task 7: GitLab 提交采集与去重逻辑

* **📍 涉及文件**: `app/gitlab_client.py`, `app/collector.py`
* **💡 实现逻辑**:
    1. `gitlab_client.py` 封装 GitLab SDK 初始化与分页查询。
    2. `collector.py` 实现 `collect_commits(repo_id, since)`：
        - 跳过 merge commit（父提交数 > 1）。
        - 对每个 commit 拉 diff，跳过纯重命名。
        - 对新增/删除行应用 `filters`。
        - 生成 commit 统计记录。
    3. 检查 `commit_sha` 是否已存在，已存在则跳过。
* **🧪 验证方式**:
    * `python -c "from app.collector import collect_commits; print('ok')"` -> 输出 `ok`
* **💾 Commit**: `feat: add gitlab collection`

### Task 8: 日统计与月度聚合

* **📍 涉及文件**: `app/processor.py`, `app/workdays.py`
* **💡 实现逻辑**:
    1. `processor.py` 中将 commit 统计写入 `commit_stats` 并增量更新 `daily_stats`。
    2. `workdays.py` 使用 `chinese_calendar` 计算指定月份的工作日数（含调休）。
    3. 提供月度聚合函数：`get_monthly_avg(repo_id, user_id, year, month)`。
* **🧪 验证方式**:
    * `pytest -q tests/test_workdays.py` -> `PASSED`
* **💾 Commit**: `feat: add daily stats and monthly aggregation`

### Task 9: 定时任务与增量游标

* **📍 涉及文件**: `app/scheduler.py`
* **💡 实现逻辑**:
    1. 使用 APScheduler 定义每日任务（本地时区 01:00）。
    2. 使用 `job_state` 保存每仓库上次游标（时间 + SHA）。
    3. 提供手动回填入口（按日/按月）。
* **🧪 验证方式**:
    * `python -c "from app.scheduler import build_scheduler; print('ok')"` -> 输出 `ok`
* **💾 Commit**: `feat: add scheduler and cursor state`

### Task 10: 提供 API 查询接口

* **📍 涉及文件**: `app/api.py`, `app/main.py`
* **💡 实现逻辑**:
    1. 用 FastAPI 定义 `GET /metrics/monthly?months=12`。
    2. 返回结构包含 repo、user、month、avg_added、avg_deleted。
    3. 在 `main.py` 组装应用与路由。
* **🧪 验证方式**:
    * `uvicorn app.main:app --host 0.0.0.0 --port 8000` -> 访问 `/docs` 能看到接口
* **💾 Commit**: `feat: add metrics api`

### Task 11: 添加基础测试用例

* **📍 涉及文件**: `tests/test_filters.py`, `tests/test_workdays.py`, `tests/test_dedup.py`
* **💡 实现逻辑**:
    1. 覆盖过滤规则与工作日计算。
    2. 覆盖 merge commit 排除与 SHA 去重。
* **🧪 验证方式**:
    * `pytest -q` -> `PASSED`
* **💾 Commit**: `test: add core unit tests`

### Task 12: 文档与运行说明

* **📍 涉及文件**: `README.md`, `config/repos.yaml`
* **💡 实现逻辑**:
    1. 说明配置项、启动方式、定时任务、回填方法。
    2. 添加仓库列表示例 `config/repos.yaml`。
* **🧪 验证方式**:
    * `python -c "print('docs ok')"` -> 输出 `docs ok`
* **💾 Commit**: `docs: add setup and usage`

## 🏁 最终验收

- [ ] 计划通过零背景测试
- [ ] 100% 覆盖设计文档需求
- [ ] 处理了关键异常边界（超时/限流/单仓库失败）
- [ ] 路径和命名符合项目规范

---

**生成时间**: 2026-01-26
**预期工时**: 2-3 天
**风险等级**: 中
