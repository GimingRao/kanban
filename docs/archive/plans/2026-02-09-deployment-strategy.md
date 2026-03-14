# Kanban Metrics 部署方案设计

**文档版本**: v1.0
**创建日期**: 2026-02-09
**适用场景**: 内部 AI 提效平台后端，约 200 用户

---

## 一、方案概述

本项目采用**两阶段部署策略**，根据项目生命周期选择不同的部署方式：

| 阶段 | 部署方式 | 适用场景 | 迁移触发条件 |
|------|----------|----------|--------------|
| **灰度期** | 代码直接部署 | 功能频繁变更，快速迭代 | 功能稳定，用户规模接近 200 人 |
| **稳定期** | Docker Compose | 生产环境，需要高可用 | 需要版本管理和回滚能力 |

### 现有基础设施假设

- 服务器：自有物理机/虚拟机
- 已有服务：PostgreSQL（Docker）、Kafka（Docker）
- 无需新增任何中间件

---

## 二、灰度期部署方案

### 2.1 架构设计

```
┌─────────────────────────────────────────────────────┐
│                  服务器 (单机)                        │
├─────────────────────────────────────────────────────┤
│                                                     │
│  ┌─────────────────────────────────────┐            │
│  │         Uvicorn (端口:8000)          │            │
│  │         FastAPI App                  │            │
│  │                                     │            │
│  │  - Webhook 接收                      │            │
│  │  - Kafka 消费者                      │            │
│  │  - 定时任务 (APScheduler)            │            │
│  └──────────────┬───────────────────────┘            │
│                 │                                    │
│        ┌────────┴────────┐                          │
│        │                 │                          │
│ ┌──────▼─────┐     ┌─────▼─────┐                     │
│ │ PostgreSQL │     │  Kafka    │                     │
│ │  现有容器   │     │  现有容器  │                     │
│ └────────────┘     └───────────┘                     │
└─────────────────────────────────────────────────────┘
```

### 2.2 目录结构

```
/opt/kanban/
├── app/                    # 应用代码
├── venv/                   # Python 虚拟环境
├── config/
│   └── settings.yaml       # 配置文件（连接现有 PG/Kafka）
├── deploy/
│   ├── kanban.service      # systemd 服务文件
│   └── deploy.sh           # 一键部署脚本
└── logs/                   # 日志目录
```

### 2.3 部署步骤

#### 首次部署

```bash
# 1. 在现有 PostgreSQL 容器中创建数据库
docker exec -it <postgres-container> psql -U postgres
postgres=# CREATE DATABASE kanban_db;
postgres=# CREATE USER kanban_user WITH PASSWORD 'your_password';
postgres=# GRANT ALL PRIVILEGES ON DATABASE kanban_db TO kanban_user;
postgres=# \q

# 2. 创建应用目录
sudo mkdir -p /opt/kanban
sudo chown $USER:$USER /opt/kanban
cd /opt/kanban

# 3. 克隆代码
git clone <repository-url> .

# 4. 创建虚拟环境
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 5. 配置 config/settings.yaml
# 6. 运行数据库迁移
alembic upgrade head

# 7. 配置 systemd 服务
sudo useradd -r -s /bin/false kanban
sudo cp deploy/kanban.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable kanban
sudo systemctl start kanban
```

#### systemd 服务配置

`deploy/kanban.service`:

```ini
[Unit]
Description=Kanban Metrics FastAPI Service
After=network.target

[Service]
Type=notify
User=kanban
Group=kanban
WorkingDirectory=/opt/kanban
Environment="PATH=/opt/kanban/venv/bin"
Environment="CONFIG_PATH=/opt/kanban/config/settings.yaml"
ExecStart=/opt/kanban/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

### 2.4 日常更新流程

```bash
# 方式一：使用部署脚本
cd /opt/kanban
./deploy/deploy.sh

# 方式二：手动更新
cd /opt/kanban
git pull origin main
source venv/bin/activate
pip install -r requirements.txt  # 如有新增依赖
alembic upgrade head              # 如有数据库变更
sudo systemctl restart kanban
```

### 2.5 部署脚本

`deploy/deploy.sh`:

```bash
#!/bin/bash
# Kanban Metrics 一键部署脚本

set -e

echo "🔄 开始更新..."
git pull origin main

echo "📦 检查依赖变更..."
source venv/bin/activate
pip install -r requirements.txt --quiet

echo "🗄️  检查数据库迁移..."
alembic upgrade head

echo "🔄 重启服务..."
sudo systemctl restart kanban

echo "✅ 部署完成！"
sudo systemctl status kanban --no-pager
```

---

## 三、稳定期部署方案

### 3.1 架构设计

```
┌─────────────────────────────────────────────────────┐
│                  服务器 (单机)                        │
├─────────────────────────────────────────────────────┤
│                                                     │
│              Docker Compose 编排                     │
│                                                     │
│  ┌─────────────┐       ┌─────────────┐             │
│  │   kanban    │       │   kanban    │             │
│  │  :8000 (1)  │       │  :8001 (2)  │  (可选扩展)  │
│  └──────┬──────┘       └──────┬──────┘             │
│         │                     │                     │
│         └──────────┬──────────┘                     │
│                    │                                │
│             ┌──────▼──────┐                         │
│             │  (可选)     │                         │
│             │  负载均衡   │                         │
│             └─────────────┘                         │
│                    │                                │
│        ┌───────────┴───────────┐                    │
│        │                       │                    │
│ ┌──────▼─────┐         ┌───────▼──────┐             │
│ │ PostgreSQL │         │    Kafka     │             │
│ │  独立容器   │         │  独立容器     │             │
│ └────────────┘         └──────────────┘             │
└─────────────────────────────────────────────────────┘
```

### 3.2 Dockerfile

```dockerfile
FROM python:3.12-slim

WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y \
    gcc \
    postgresql-client \
    && rm -rf /var/lib/apt/lists/*

# 安装 Python 依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制应用代码
COPY . .

# 创建日志目录
RUN mkdir -p /app/logs

# 暴露端口
EXPOSE 8000

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import httpx; httpx.get('http://localhost:8000/health')"

# 启动命令
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### 3.3 Docker Compose 配置

`docker-compose.yml`:

```yaml
version: '3.8'

services:
  kanban:
    build:
      context: .
      dockerfile: Dockerfile
    image: kanban:${VERSION:-latest}
    container_name: kanban-app
    restart: unless-stopped
    ports:
      - "${APP_PORT:-8000}:8000"
    environment:
      - CONFIG_PATH=/app/config/settings.yaml
      - DB_PASSWORD=${DB_PASSWORD}
    volumes:
      - ./config:/app/config:ro
      - ./logs:/app/logs
    networks:
      - kanban-network
    logging:
      driver: "json-file"
      options:
        max-size: "10m"
        max-file: "3"

networks:
  kanban-network:
    external: true  # 使用现有网络连接 PG/Kafka
```

### 3.4 稳定期部署流程

```bash
# 1. 构建镜像
docker build -t kanban:v1.0 .

# 2. 更新 docker-compose.yml 中的版本
export VERSION=v1.0

# 3. 滚动更新（零停机）
docker-compose up -d --no-deps --build kanban

# 4. 验证健康状态
docker ps
curl http://localhost:8000/health

# 5. 查看日志
docker-compose logs -f kanban
```

---

## 四、灰度到稳定的迁移路径

### 4.1 迁移决策

满足以下条件时考虑迁移：

- ☑ 功能基本稳定，不再频繁大改
- ☑ 用户规模接近或达到 200 人
- ☑ 需要更高的可用性保障
- ☑ 需要版本管理和快速回滚能力

### 4.2 迁移步骤

```bash
# === 迁移准备 ===
# 1. 备份当前配置
cp -r /opt/kanban /opt/kanban.backup

# 2. 构建生产镜像
cd /opt/kanban
docker build -t kanban:v1.0 .

# 3. 准备 docker-compose.yml
cp deploy/docker-compose.yml /opt/kanban/

# 4. 验证配置
docker-compose config

# === 执行迁移 ===
# 5. 停止旧服务
sudo systemctl stop kanban

# 6. 启动容器
docker-compose up -d

# 7. 验证健康
curl http://localhost:8000/health
curl http://localhost:8000/docs

# === 验证不通过则回滚 ===
# docker-compose down
# sudo systemctl start kanban
```

### 4.3 回滚策略

```bash
# 方式一：回滚到旧版本容器
docker-compose down
export PREVIOUS_VERSION=v0.9
docker-compose up -d

# 方式二：回滚到 systemd 服务
docker-compose down
sudo systemctl start kanban
```

---

## 五、配置管理

### 5.1 环境变量

`config/settings.yaml` 敏感信息使用环境变量：

```yaml
gitlab:
  token: ${GITLAB_TOKEN}
  webhook_token: ${GITLAB_WEBHOOK_TOKEN}

database:
  host: ${DB_HOST}
  port: ${DB_PORT:-5432}
  username: ${DB_USERNAME}
  password: ${DB_PASSWORD}
  database: ${DB_NAME}

ai_code_consumer:
  kafka_brokers: ${KAFKA_BROKERS}
  kafka_topic: ${KAFKA_TOPIC:-code-changes}
```

### 5.2 环境变量文件

`.env` (不提交到 Git):

```bash
# GitLab
GITLAB_TOKEN=your_token_here
GITLAB_WEBHOOK_TOKEN=your_webhook_secret

# Database
DB_HOST=localhost
DB_PORT=5432
DB_USERNAME=kanban_user
DB_PASSWORD=your_secure_password
DB_NAME=kanban_db

# Kafka
KAFKA_BROKERS=localhost:9092
KAFKA_TOPIC=code-changes
```

---

## 六、监控与日志

### 6.1 日志管理

```bash
# 灰度期：systemd 日志
sudo journalctl -u kanban -f

# 稳定期：Docker 日志
docker-compose logs -f kanban

# 应用日志文件
tail -f /opt/kanban/logs/app.log
```

### 6.2 健康检查

```bash
# 检查服务状态
curl http://localhost:8000/health

# 检查进程
ps aux | grep uvicorn

# 检查端口
netstat -tlnp | grep 8000
```

---

## 七、故障处理

### 7.1 常见问题

| 问题 | 灰度期解决方案 | 稳定期解决方案 |
|------|----------------|----------------|
| 服务启动失败 | `journalctl -u kanban` 查看日志 | `docker-compose logs` 查看日志 |
| 数据库连接失败 | 检查 PG 容器状态，确认网络 | 确认网络配置 `kanban-network` |
| Kafka 消费异常 | 检查 Kafka 地址配置 | 检查容器间网络连接 |
| 内存不足 | `systemctl restart kanban` | `docker-compose restart` |

### 7.2 应急重启

```bash
# 灰度期
sudo systemctl restart kanban

# 稳定期
docker-compose restart kanban
```

---

## 八、决策记录

| 决策 | 理由 |
|------|------|
| 灰度期使用代码直接部署 | 频繁变更，需要最快迭代速度，无需构建镜像 |
| 稳定期使用 Docker Compose | 200 用户规模需要环境一致性和回滚能力 |
| 不使用 Kubernetes | 单机部署，K8s 过于复杂 |
| 使用 systemd 管理 | 标准 Linux 服务管理，开机自启动 |
| 配置文件使用环境变量 | 敏感信息不进版本库 |

---

## 九、后续优化方向

1. **CI/CD 自动化**：Git push 后自动构建和部署
2. **多实例部署**：负载均衡 + 健康检查
3. **监控告警**：Prometheus + Grafana
4. **日志聚合**：ELK/Loki 统一日志管理
5. **备份策略**：数据库定期备份

---

**文档维护者**: DevOps Team
**最后更新**: 2026-02-09
