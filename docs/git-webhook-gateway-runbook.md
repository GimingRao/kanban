# Git Webhook Gateway 运行说明

本文档说明三个场景：

1. 只启动独立网关服务
2. 网关和当前 `kanban` 服务一起本地运行
3. 使用 Docker 同时部署主系统和网关

## 相关文件

- 网关入口：`git_webhook_gateway/app/main.py`
- 当前系统入口：`app/main.py`
- 当前系统提交接收接口：`POST /api/v1/commits/ingest`
- 网关独立配置示例：`git_webhook_gateway/config/settings.example.yaml`
- 网关联动配置示例：`git_webhook_gateway/config/settings.compose.example.yaml`
- 主系统配置：`config/settings.yaml`
- 网关配置：`git_webhook_gateway/config/settings.yaml`
- Docker 编排：`deploy/docker-compose.full.yml`

## 一、配置拆分说明

当前仓库已经把主系统和网关配置拆开：

- 主系统使用 `config/settings.yaml`
- 网关使用 `git_webhook_gateway/config/settings.yaml`

主系统配置不再包含以下内容：

- `gitlab`
- `repos`
- `downstream`

这些配置全部由网关单独维护。

## 二、只启动独立网关服务

独立网关服务职责：

- 接收 GitLab Push Hook
- 使用 `python-gitlab` 拉取 commit 详情和 diff
- 组装标准化 commit 事件
- 转发到下游 `commit ingest` 接口

### 1. 准备配置

复制示例配置：

```powershell
Copy-Item git_webhook_gateway/config/settings.example.yaml git_webhook_gateway/config/settings.yaml
```

然后修改 `git_webhook_gateway/config/settings.yaml`：

- `gitlab.webhook_token`：GitLab Webhook Secret Token
- `repos`：需要接收的仓库列表
- `repos[].token`：对应仓库的 GitLab Access Token
- `downstream.base_url`：下游主系统地址
- `downstream.ingest_path`：保持 `/api/v1/commits/ingest`
- `downstream.auth_token`：如果下游启用鉴权，在这里配置

### 2. 启动命令

在仓库根目录执行：

```powershell
pip install -r git_webhook_gateway/requirements.txt
$env:PYTHONPATH = (Get-Location).Path
$env:GATEWAY_CONFIG_PATH = "git_webhook_gateway/config/settings.yaml"
uvicorn git_webhook_gateway.app.main:app --host 0.0.0.0 --port 8000
```

### 3. GitLab Webhook 配置

在 GitLab 项目中将 Webhook 地址配置为：

```text
http://<gateway-host>:8000/webhooks/gitlab/push
```

## 三、网关和当前系统一起本地运行

本地联调时，请分别启动两个服务。

主系统：

```powershell
pip install -r requirements.txt
alembic upgrade head
$env:PYTHONPATH = (Get-Location).Path
uvicorn app.main:app --host 0.0.0.0 --port 8100
```

网关：

```powershell
pip install -r git_webhook_gateway/requirements.txt
$env:PYTHONPATH = (Get-Location).Path
$env:GATEWAY_CONFIG_PATH = "git_webhook_gateway/config/settings.yaml"
uvicorn git_webhook_gateway.app.main:app --host 0.0.0.0 --port 8000
```

联调链路：

```text
GitLab Push Hook
-> git_webhook_gateway :8000/webhooks/gitlab/push
-> kanban :8100/api/v1/commits/ingest
-> 当前系统内部做用户匹配、指纹、去重、AI 匹配、DailyStat 聚合
```

## 四、Docker 同时部署主系统和网关

使用 Docker Compose 时，网关配置里的下游地址应写成容器服务名：

```yaml
downstream:
  base_url: http://kanban:8100
```

启动命令：

```powershell
docker compose -f deploy/docker-compose.full.yml up -d --build
```

停止命令：

```powershell
docker compose -f deploy/docker-compose.full.yml down
```

服务端口：

- 主系统：`8100`
- 网关：`8000`