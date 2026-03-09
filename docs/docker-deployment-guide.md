# Kanban Metrics Docker 部署指南

> 使用 Docker 快速部署 Kanban Metrics 到服务器

---

## 📋 准备工作

开始前，请确认：

- [ ] 服务器已安装 Docker (`docker --version`)
- [ ] 服务器已安装 Git (`git --version`)
- [ ] PostgreSQL 已在 Docker 中运行
- [ ] Kafka 已在 Docker 中运行（如需要 AI 代码消费功能）
- [ ] 有 Git 仓库访问权限

**检查现有环境（以 121 服务器为例）：**

```bash
# 检查 Docker
docker --version
docker-compose --version

# 检查 PostgreSQL
docker ps | grep postgres

# 检查 Kafka
docker ps | grep kafka
```

---

## 🖥️ 首次部署

### 第一步：克隆代码

```bash
# 克隆仓库（替换为你的仓库地址）
git clone http://172.16.0.9:30000/Giming/kanban.git /opt/kanban

# 进入目录
cd /opt/kanban
```

### 第二步：准备配置文件

```bash
# 复制配置模板
cp config/settings.yaml config/settings.yaml.local

# 编辑配置
nano config/settings.yaml.local
```

**配置项说明：**

| 配置项 | 说明 | 示例值 |
|--------|------|--------|
| `repos[].token` | 仓库专属 GitLab 访问令牌 | `x8yac1_HNsuPy476xisv` |
| `repos[].web_url` | 仓库网页地址，系统会从中推导 GitLab 实例地址 | `http://172.16.0.9:30000/group/project` |
| `database.host` | 数据库主机 | `192.168.2.121`（宿主机 IP） |
| `database.port` | 数据库端口 | `5432` |
| `database.username` | 数据库用户 | `postgres` |
| `database.password` | 数据库密码 | `Postgres_Rozh123srv` |
| `database.database` | 数据库名 | `kanban` |

> **注意**：容器内访问宿主机服务，使用 `host.docker.internal`（Mac/Windows）或宿主机 IP（Linux）

### 第三步：构建 Docker 镜像

```bash
cd /opt/kanban
docker build -t kanban-metrics:latest .
```

构建时间约 2-5 分钟，首次会下载 Python 基础镜像。

### 第四步：准备数据库迁移

```bash
# 使用容器执行数据库迁移
docker run --rm --network host \
  -v /opt/kanban:/app \
  -e CONFIG_PATH=/app/config/settings.yaml.local \
  kanban-metrics:latest \
  alembic upgrade head
```

### 第五步：启动容器

```bash
# 启动容器
docker run -d \
  --name kanban \
  --restart unless-stopped \
  -p 8000:8000 \
  -v /opt/kanban/config:/app/config \
  -v /opt/kanban/logs:/app/logs \
  -e CONFIG_PATH=/app/config/settings.yaml.local \
  kanban-metrics:latest
```

**参数说明：**

| 参数 | 说明 |
|------|------|
| `-d` | 后台运行 |
| `--name kanban` | 容器名称 |
| `--restart unless-stopped` | 自动重启 |
| `-p 8000:8000` | 端口映射 |
| `-v /opt/kanban/config:/app/config` | 挂载配置目录 |
| `-v /opt/kanban/logs:/app/logs` | 挂载日志目录 |

### 第六步：验证部署

```bash
# 检查容器状态
docker ps | grep kanban

# 查看日志
docker logs kanban

# 测试 API
curl http://localhost:8000/docs
```

如果看到 API 文档页面，部署成功！

---

## 🔄 日常更新

当有代码更新时：

```bash
cd /opt/kanban

# 1. 拉取最新代码
git pull

# 2. 重新构建镜像
docker build -t kanban-metrics:latest .

# 3. 停止并删除旧容器
docker stop kanban
docker rm kanban

# 4. 启动新容器
docker run -d \
  --name kanban \
  --restart unless-stopped \
  -p 8000:8000 \
  -v /opt/kanban/config:/app/config \
  -v /opt/kanban/logs:/app/logs \
  -e CONFIG_PATH=/app/config/settings.yaml.local \
  kanban-metrics:latest

# 5. 如果有数据库迁移
docker run --rm --network host \
  -v /opt/kanban:/app \
  -e CONFIG_PATH=/app/config/settings.yaml.local \
  kanban-metrics:latest \
  alembic upgrade head
```

**一键更新脚本：**

创建 `deploy/update.sh`:

```bash
#!/bin/bash
set -e
echo "🔄 开始更新 Kanban Metrics..."

cd /opt/kanban
git pull
echo "✅ 代码已更新"

echo "📦 构建镜像..."
docker build -t kanban-metrics:latest . -q
echo "✅ 镜像构建完成"

echo "🔄 重启容器..."
docker stop kanban 2>/dev/null || true
docker rm kanban 2>/dev/null || true

docker run -d \
  --name kanban \
  --restart unless-stopped \
  -p 8000:8000 \
  -v /opt/kanban/config:/app/config \
  -v /opt/kanban/logs:/app/logs \
  -e CONFIG_PATH=/app/config/settings.yaml.local \
  kanban-metrics:latest

echo "🗄️  数据库迁移..."
docker run --rm --network host \
  -v /opt/kanban:/app \
  -e CONFIG_PATH=/app/config/settings.yaml.local \
  kanban-metrics:latest \
  alembic upgrade head

echo "✅ 更新完成！"
docker ps | grep kanban
```

---

## 🔧 常用命令

| 操作 | 命令 |
|------|------|
| 查看容器状态 | `docker ps -a \| grep kanban` |
| 查看日志 | `docker logs -f kanban` |
| 重启容器 | `docker restart kanban` |
| 停止容器 | `docker stop kanban` |
| 进入容器 | `docker exec -it kanban bash` |
| 查看镜像 | `docker images \| grep kanban` |

---

## 📁 需要添加的文件

### `Dockerfile`

```dockerfile
# 使用 Python 3.12 官方镜像
FROM python:3.12-slim

# 设置工作目录
WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# 复制依赖文件并安装
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制项目文件
COPY . .

# 暴露端口
EXPOSE 8000

# 启动命令
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### `.dockerignore`

```
# Python
__pycache__/
*.py[cod]
*$py.class
*.so
.Python
venv/
env/
ENV/

# IDE
.vscode/
.idea/
*.swp
*.swo
*~

# Git
.git/
.gitignore

# Docs
docs/

# Tests
.pytest_cache/
.coverage
htmlcov/

# Logs
logs/
*.log

# Temp
temp_migrations_backup/
.nul
uvicorn.*.log

# Claude
.claude/
.codex/

# Config (敏感信息)
config/settings.yaml
config/*.local.yaml
```

### `deploy/update.sh`

见上文"一键更新脚本"。

---

## ❌ 故障排查

### 容器启动失败

```bash
# 查看详细日志
docker logs kanban

# 查看容器状态
docker inspect kanban

# 交互式运行（调试）
docker run -it --rm \
  -v /opt/kanban:/app \
  -e CONFIG_PATH=/app/config/settings.yaml.local \
  kanban-metrics:latest \
  bash
```

### 数据库连接失败

```bash
# 确认 PostgreSQL 容器运行
docker ps | grep postgres

# 测试从容器访问宿主机
docker run --rm --network host \
  python:3.12-slim \
  bash -c "apt-get update && apt-get install -y postgresql-client && psql -h 192.168.2.121 -U postgres -c 'SELECT 1'"
```

### 镜像构建失败

```bash
# 清理缓存重新构建
docker system prune -f
docker build --no-cache -t kanban-metrics:latest .
```

### 端口被占用

```bash
# 查看端口占用
sudo netstat -tlnp | grep 8000

# 或使用其他端口
docker run -d --name kanban -p 8001:8000 ...
```

---

## 🎯 Docker vs 宿主机部署对比

| 对比项 | Docker 部署 | 宿主机部署 |
|--------|-------------|------------|
| Python 环境 | ✅ 镜像自带 3.12 | ❌ 需手动安装升级 |
| 依赖管理 | ✅ 自动安装 | ❌ 手动 pip install |
| 环境隔离 | ✅ 完全隔离 | ❌ 与系统混用 |
| 部署时间 | ✅ 5 分钟 | ❌ 30 分钟+ |
| 迁移性 | ✅ 换服务器直接用 | ❌ 需重新配置 |
| 版本回滚 | ✅ 切换镜像即可 | ❌ 需重新 git checkout |

---

## 📊 部署架构图

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           121 服务器                                         │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│   ┌─────────────────────────────────────────────────────────────────────┐  │
│   │                        Docker 容器                                  │  │
│   │   ┌──────────────────────────────────────────────────────────────┐  │  │
│   │   │  kanban-metrics:latest                                       │  │  │
│   │   │  - Python 3.12                                              │  │  │
│   │   │  - FastAPI 应用                                             │  │  │
│   │   │  - 端口 8000                                                 │  │  │
│   │   └──────────────────────────────────────────────────────────────┘  │  │
│   └─────────────────────────────────────────────────────────────────────┘  │
│                                    │                                        │
│                                    ▼                                        │
│   ┌─────────────────────────────────────────────────────────────────────┐  │
│   │                      宿主机网络 (host.docker.internal)              │  │
│   │                                                                        │  │
│   │   ┌──────────────┐         ┌──────────────┐                          │  │
│   │   │  PostgreSQL  │         │    Kafka     │                          │  │
│   │   │  容器        │         │    容器      │                          │  │
│   │   │  端口 5432   │         │    端口 9092 │                          │  │
│   │   └──────────────┘         └──────────────┘                          │  │
│   └─────────────────────────────────────────────────────────────────────┘  │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

**文档版本**: v2.0 (Docker)
**最后更新**: 2026-02-11
