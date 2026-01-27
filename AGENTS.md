# 仓库指南（Repository Guidelines）

## 项目结构与模块组织
- `app/` 存放 FastAPI 服务与核心逻辑（API 路由、GitLab 客户端、采集器、调度器、数据库模型）。
- `tests/` 放置 pytest 测试模块（如 `tests/test_filters.py`）。
- `alembic/` 与 `alembic.ini` 管理数据库迁移。
- `config/` 存放运行时配置（例如 `config/repos.yaml`）。
- `scripts/` 为一次性工具脚本（如回填 `scripts/init.py`）。
- `docs/` 保留用于项目文档。

## 构建、测试与本地运行命令
- `pip install -r requirements.txt` 安装运行与测试依赖。
- `alembic upgrade head` 迁移数据库到最新版本。
- `uvicorn app.main:app --host localhost --port 8000` 本地启动 API。
- `python -m scripts.init` 使用已配置的仓库执行一次性回填。

## 编码风格与命名规范
- 遵循 PEP 8，4 空格缩进，尽量使用类型标注。
- 函数/变量/文件使用 `snake_case`，类名使用 `PascalCase`。
- import 分组顺序：标准库、第三方库、本地模块。
- 仓库未配置格式化/检查工具，请保持与 `app/` 现有风格一致。

## 测试规范
- 使用 `pytest` 与 `pytest-asyncio`。
- 测试文件命名 `tests/test_*.py`，测试函数命名 `test_*`。
- 执行 `pytest`（或 `pytest -q` 获取简洁输出）。

## 提交与合并请求（PR）规范
- 目前只有初始提交，无固定约定；建议使用简短、祈使句摘要（如“Add GitLab pagination handling”）。
- PR 需包含：清晰描述、关联问题/工单（如有）、涉及 `alembic/` 或 `config/` 时的迁移或配置说明。

## 配置与密钥
- 创建本地 `.env` 并配置 GitLab 与数据库参数（键名见 `README.md`）。
- 不要提交 token/凭据，`.env` 仅保留在本地。
