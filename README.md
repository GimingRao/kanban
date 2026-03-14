# Kanban Metrics

用于接收标准化 Commit 事件、AI 代码事件并提供统计查询能力的 FastAPI 服务。

## 服务组成

当前仓库包含两个可运行服务：

- 主系统：`app.main:app`
- Git Webhook 网关：`git_webhook_gateway.app.main:app`

职责划分如下：

- 主系统负责提交入库、用户归一、AI 代码事件入库、AI 匹配和指标查询。
- 网关负责接收 GitLab Push Hook，并把 commit diff 转成标准事件后投递给主系统。

## 配置拆分

主系统和网关使用各自独立的配置文件：

- 主系统配置：`config/settings.yaml`
- 网关配置：`git_webhook_gateway/config/settings.yaml`

主系统配置当前仅保留：

- `database`
- `app`
- `logging`
- `ai_code_cleanup`
- `feishu`

网关配置仅保留：

- `gitlab.webhook_token`
- `repos`
- `downstream`

## 本地启动

主系统端口为 `8100`：

```powershell
pip install -r requirements.txt
alembic upgrade head
$env:PYTHONPATH = (Get-Location).Path
uvicorn app.main:app --host 0.0.0.0 --port 8100
```

网关端口为 `8000`：

```powershell
pip install -r git_webhook_gateway/requirements.txt
$env:PYTHONPATH = (Get-Location).Path
$env:GATEWAY_CONFIG_PATH = "git_webhook_gateway/config/settings.yaml"
uvicorn git_webhook_gateway.app.main:app --host 0.0.0.0 --port 8000
```

访问地址：

- 主系统文档：`http://127.0.0.1:8100/docs`
- 网关文档：`http://127.0.0.1:8000/docs`

## Docker 启动

如果需要同时部署主系统和网关，可直接执行：

```powershell
docker compose -f deploy/docker-compose.full.yml up -d --build
```

停止：

```powershell
docker compose -f deploy/docker-compose.full.yml down
```

## 独立部署网关

网关支持单独拿出去部署，详细说明见：

- `docs/git-webhook-gateway-runbook.md`
