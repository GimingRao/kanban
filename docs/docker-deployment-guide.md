# Docker 部署指南

本文档说明如何使用 Docker 部署主系统 `kanban`，以及如何与 Git Webhook 网关一起部署。

## 一、准备工作

部署前请确认：

- 已安装 Docker
- 已安装 Git
- PostgreSQL 可访问
- 已准备好主系统配置文件 `config/settings.yaml`
- 已准备好网关配置文件 `git_webhook_gateway/config/settings.yaml`

## 二、构建主系统镜像

在仓库根目录执行：

```bash
docker build -t kanban-metrics:latest .
```

## 三、执行数据库迁移

```bash
docker run --rm \
  -v $(pwd)/config:/app/config \
  -e CONFIG_PATH=/app/config/settings.yaml \
  kanban-metrics:latest \
  alembic upgrade head
```

## 四、启动主系统容器

```bash
docker run -d \
  --name kanban \
  --restart unless-stopped \
  -p 8100:8100 \
  -v $(pwd)/config:/app/config \
  -v $(pwd)/logs:/app/logs \
  -e CONFIG_PATH=/app/config/settings.yaml \
  kanban-metrics:latest
```

启动后可访问：

- `http://127.0.0.1:8100/docs`

## 五、同时部署主系统和网关

```powershell
docker compose -f deploy/docker-compose.full.yml up -d --build
```

停止命令：

```powershell
docker compose -f deploy/docker-compose.full.yml down
```

## 六、日常更新

更新代码后重新构建并重启：

```bash
git pull
docker build -t kanban-metrics:latest .
docker stop kanban || true
docker rm kanban || true
docker run -d \
  --name kanban \
  --restart unless-stopped \
  -p 8100:8100 \
  -v $(pwd)/config:/app/config \
  -v $(pwd)/logs:/app/logs \
  -e CONFIG_PATH=/app/config/settings.yaml \
  kanban-metrics:latest
```

如果有迁移，再执行一次 `alembic upgrade head`。
