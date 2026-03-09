# Kanban Metrics

用于采集 GitLab Push Webhook 提交数据、过滤无效变更，并按工作日口径提供 add-only 指标的 FastAPI 服务。

## App 目录结构（分层 + 模块化）

当前 `app/` 采用分层结构：

- `app/core/`: 配置、数据库会话、SQLAlchemy 模型
- `app/domain/collector/`: GitLab 客户端与提交采集逻辑
- `app/domain/processor/`: 过滤规则与统计聚合逻辑
- `app/domain/scheduler/`: 定时任务编排（当前仅保留 AI cleanup）
- `app/api/`: FastAPI 路由与依赖注入
- `app/utils/`: 通用工具（如工作日计算）

分层依赖方向：`api -> domain -> core`，`utils` 可被多层复用。

## 配置

默认从 `config/settings.yaml` 加载配置（见 `app/core/config.py` 中的 `get_settings`）。

建议：

1. 在本地维护 `config/settings.yaml`，不要提交真实 token/密码。
2. 配置项至少包含：`gitlab`、`database`、`repos`、`app`、`logging`。
3. `gitlab.webhook_token` 需与 GitLab 项目 Webhook 的 Secret Token 保持一致。
4. 系统会从 `repos[].web_url` 自动推导 GitLab 实例地址，无需额外配置 `gitlab.base_url`。
5. `repos` 中使用 `branches` 数组指定需要采集的分支，例如：

```yaml
repos:
  - name: example-repo
    web_url: https://gitlab.com/your-group/example-repo
    token: <gitlab-access-token-for-this-repo>
    branches:
      - main
      - release
```

## 安装依赖

```bash
pip install -r requirements.txt
```

## 数据库迁移

```bash
alembic upgrade head
```

## 本地运行 API

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

启动后访问 `/docs` 查看接口文档。

## Webhook 接入

请在 GitLab 项目中配置 Push Webhook：

- URL: `http://<host>:<port>/webhooks/gitlab/push`
- Secret Token: 对应 `config/settings.yaml` 的 `gitlab.webhook_token`
- Event: 勾选 `Push events`

## 定时任务

```python
from app.domain.scheduler.service import build_scheduler

scheduler = build_scheduler()
scheduler.start()
```

说明：调度器不再注册 commit 扫描任务，仅用于 AI cleanup 任务。

## 一次性回填

```bash
python -m scripts.init
# 或指定窗口
python -m scripts.init --days 365
python -m scripts.init --since 2025-01-01T00:00:00+08:00
# 如需同步推进 JobState（默认不推进）
python -m scripts.init --since 2025-01-01T00:00:00+08:00 --update-state
```

说明：
- 默认回补窗口为“一年前至今”。
- 回补默认不更新 `JobState`，避免影响实时 webhook 游标。
- 提交入库采用双层防重：`commit_sha` + `patch_fingerprint`（同仓库维度）。

## 测试

```bash
pytest -q
```

## Kafka AI 代码消息结构

AI 代码消费者当前使用如下消息结构（仅统计 add）：

```json
{
  "event_id": "2b005b43-94c3-4320-9dad-0c1b2cf63149",
  "timestamp": "2026-02-05T08:24:40.645Z",
  "worker_id": "001508",
  "git": {
    "repo_name": "ronds.supercare.backend"
  },
  "file": {
    "path": "01.src\\infrastructure\\Ronds.SuperCare.Basic\\Application\\AttachmentAppService.cs",
    "operation": "edit"
  },
  "changes": {
    "added_content": "aaab",
    "added": 1,
    "removed": 1
  }
}
```

说明：

- `changes.added_content` 是新增代码内容来源。
- `changes.added` 是上游新增行数参考值。
- `git` 为 `null` 或 `git.repo_name` 为空时，消息会被直接丢弃。
