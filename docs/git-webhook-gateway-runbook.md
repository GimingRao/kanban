# Git Webhook Gateway 运行说明

本文档说明三个场景：

1. 只启动独立网关服务
2. 网关和当前 `kanban` 服务一起本地运行
3. 使用 Docker 同时部署主系统和网关

## 相关文件

- 网关入口：`git_webhook_gateway/app/main.py`
- 当前系统入口：`app/main.py`
- AI 事件接收接口：`POST /api/v1/ai-code-events`
- 提交存在性查询接口：`POST /api/v1/commits/exists`
- 网关独立配置示例：`git_webhook_gateway/config/settings.example.yaml`
- 网关联动配置示例：`git_webhook_gateway/config/settings.compose.example.yaml`
- 主系统配置：`config/settings.yaml`
- 网关配置：`git_webhook_gateway/config/settings.yaml`
- Docker 编排：`deploy/docker-compose.full.yml`

## 一、配置拆分说明

当前仓库已经将主系统和网关配置拆开：

- 主系统使用 `config/settings.yaml`
- 网关使用 `git_webhook_gateway/config/settings.yaml`

主系统配置不再包含以下内容：

- `gitlab`
- `repos`

网关配置不再包含旧版 `downstream` HTTP 转发配置，提交事件统一改为写入 Kafka 共享 Topic。

## 二、事件链路说明

当前链路如下：

1. GitLab 发送 Push Hook 到网关
2. 网关拉取每个 commit 的详情和 diff
3. 网关按“一个 commit 一条消息”写入 Kafka
4. Kafka 消息统一使用共享 Topic，消息结构为：

```json
{
  "event": "git.commit",
  "body": {
    "...": "原始 commit 事件内容"
  }
}
```

约定如下：

- 网关发送 git 提交事件时，`event` 固定为 `git.commit`
- AI HTTP 入站事件写入同一个 Topic 时，`event` 固定为 `ai.code`
- 网关侧 Kafka message key 使用 `AuthorPayload`
- AI 事件入库侧 Kafka message key 使用 `git.user.email`
- Kafka Topic 分区数建议配置为 `3`

说明：

- `POST /api/v1/commits/exists` 仍然保留，可供外部按需查询
- 网关主链路不再调用 `/api/v1/commits/ingest`

## 三、只启动独立网关服务

独立网关服务职责：

- 接收 GitLab Push Hook
- 使用 `python-gitlab` 拉取 commit 详情和 diff
- 组装标准化 commit 事件
- 将每个 commit 写入 Kafka 共享 Topic

### 1. 准备配置

复制示例配置：

```powershell
Copy-Item git_webhook_gateway/config/settings.example.yaml git_webhook_gateway/config/settings.yaml
```

然后修改 `git_webhook_gateway/config/settings.yaml`：

- `gitlab.webhook_token`：GitLab Webhook Secret Token
- `repos`：需要接收的仓库列表
- `repos[].token`：对应仓库的 GitLab Access Token
- `kafka.bootstrap_servers`：Kafka Broker 地址
- `kafka.topic_code_events`：共享代码事件 Topic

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

## 四、网关和当前系统一起本地运行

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
-> Kafka Topic: code-events
-> kanban Kafka Consumer
-> 当前系统内部做用户匹配、指纹、去重、AI 匹配、DailyStat 聚合
```

## 五、Docker 同时部署主系统和网关

使用 Docker Compose 时，需要保证主系统和网关都能连通 Kafka，并使用相同的共享 Topic。

示例：

```yaml
kafka:
  bootstrap_servers:
    - kafka:9092
  topic_code_events: code-events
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
