# Kanban Metrics Docker 容器化设计方案

**文档日期**: 2026-02-11
**状态**: Approved
**作者**: Claude + 用户

---

## 概述

为 Kanban Metrics 项目添加 Docker 容器化部署能力，实现开发端创建文件、服务器端构建镜像并部署的工作流。

---

## 设计目标

1. 支持在 121 服务器上通过 Docker 部署 Kanban Metrics
2. 开发端创建 Dockerfile 并推送到 Git
3. 服务器端拉取代码后构建镜像并运行
4. 保持部署流程简单、可重复

---

## 架构方案

### 选择的方案：单阶段基础构建

选择此方案的原因：
- 项目为内部服务，镜像大小差异（100MB）影响不大
- 文档已给出 Dockerfile 示例，简单直观更利于维护
- 调试方便，出现问题可直接进入容器排查
- 遵循 YAGNI 原则，避免过度优化

### 方案对比

| 方案 | 镜像大小 | 构建时间 | 复杂度 | 维护性 |
|------|----------|----------|--------|--------|
| A. 单阶段基础 | ~550MB | 2-3分钟 | 简单 | ⭐⭐⭐⭐⭐ |
| B. 多阶段优化 | ~450MB | 3-5分钟 | 中等 | ⭐⭐⭐⭐ |
| C. 极简运行时 | ~380MB | 1分钟+预构建 | 复杂 | ⭐⭐⭐ |

---

## 文件设计

### 1. Dockerfile

**文件位置**: 项目根目录 `Dockerfile`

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

**关键设计决策**:

| 决策 | 说明 |
|------|------|
| 基础镜像 | `python:3.12-slim` - 精简版，比 alpine 兼容性好 |
| 系统依赖 | 仅安装 gcc - psycopg2 编译需要 |
| 依赖安装 | `--no-cache-dir` 减少 30-50MB 镜像大小 |
| 工作目录 | `/app` - 与文档保持一致 |
| 启动方式 | 直接 CMD - 保持简单 |

### 2. .dockerignore

**文件位置**: 项目根目录 `.dockerignore`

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

**安全考虑**:
- `config/settings.yaml` 被排除，防止敏感信息泄露
- `config/*.local.yaml` 被排除，本地配置不进镜像
- 服务器端需自行创建 `config/settings.yaml.local`

### 3. deploy/update.sh

**文件位置**: `deploy/update.sh`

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

**关键特性**:
- `set -e`: 任何步骤失败立即退出
- `|| true`: 容器不存在时不报错（首次部署兼容）
- `-q`: 静默构建，减少输出
- 数据库迁移在容器启动后执行

### 4. requirements.txt 修改

在 `requirements.txt` 末尾添加：
```
aiokafka>=0.9.0
```

统一依赖管理，避免分属 `pyproject.toml` 的复杂性。

---

## 部署流程

### 目录结构

```
kanban/
├── deploy/
│   └── update.sh          # 一键更新脚本
├── Dockerfile             # 新增
├── .dockerignore          # 新增
├── config/
│   └── settings.yaml.local  # 服务器端自行创建
├── requirements.txt       # 修改（添加 aiokafka）
└── ...
```

### 开发端工作流

1. 创建 `Dockerfile`
2. 创建 `.dockerignore`
3. 创建 `deploy/update.sh`
4. 修改 `requirements.txt`（添加 aiokafka）
5. `git add` + `git commit` + `git push`

### 服务器端首次部署

```bash
# 1. 拉取代码
git clone http://172.16.0.9:30000/Giming/kanban.git /opt/kanban
cd /opt/kanban

# 2. 准备配置
cp config/settings.yaml config/settings.yaml.local
nano config/settings.yaml.local  # 修改敏感信息

# 3. 构建镜像
docker build -t kanban-metrics:latest .

# 4. 数据库迁移
docker run --rm --network host \
  -v /opt/kanban:/app \
  -e CONFIG_PATH=/app/config/settings.yaml.local \
  kanban-metrics:latest \
  alembic upgrade head

# 5. 启动容器
docker run -d \
  --name kanban \
  --restart unless-stopped \
  -p 8000:8000 \
  -v /opt/kanban/config:/app/config \
  -v /opt/kanban/logs:/app/logs \
  -e CONFIG_PATH=/app/config/settings.yaml.local \
  kanban-metrics:latest
```

### 服务器端日常更新

```bash
cd /opt/kanban
chmod +x deploy/update.sh
./deploy/update.sh
```

---

## 验证清单

部署完成后，验证以下项目：

- [ ] 容器运行：`docker ps | grep kanban`
- [ ] 日志正常：`docker logs kanban`
- [ ] 服务器端本地访问：`curl http://localhost:8000/docs`
- [ ] 外部访问验证：从本地浏览器访问 `http://121服务器IP:8000/docs`

---

## 故障排查

### 常用命令

| 操作 | 命令 |
|------|------|
| 查看容器状态 | `docker ps -a \| grep kanban` |
| 查看日志 | `docker logs -f kanban` |
| 重启容器 | `docker restart kanban` |
| 停止容器 | `docker stop kanban` |
| 进入容器 | `docker exec -it kanban bash` |
| 查看端口映射 | `docker port kanban` |

### 外部无法访问

检查防火墙是否开放 8000 端口：

```bash
# CentOS/RHEL:
sudo firewall-cmd --add-port=8000/tcp --permanent
sudo firewall-cmd --reload

# Ubuntu:
sudo ufw allow 8000/tcp
```

---

## 技术决策总结

| 决策 | 选择 | 原因 |
|------|------|------|
| 架构方案 | 单阶段构建 | 简单、易维护、适合内部服务 |
| 依赖版本 | 灵活版本 | 保持现有 requirements.txt 格式 |
| 依赖管理 | 合并到 requirements.txt | 统一管理，简化 Dockerfile |
| 编排方式 | 仅 Dockerfile | PostgreSQL/Kafka 已在外部运行 |

---

## 相关文档

- [Docker 部署指南](../docker-deployment-guide.md)
- [API 文档](../apis/metrics.md)
