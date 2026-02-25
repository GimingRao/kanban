#!/bin/bash
# Kanban Metrics Docker 部署更新脚本
# 适用于 121 Linux 服务器环境

set -e  # 任何错误时立即退出

echo "==================================="
echo "Kanban Metrics 部署更新开始"
echo "==================================="

# 1. 拉取最新代码
echo "[1/6] 拉取最新代码..."
git pull

# 2. 构建 Docker 镜像 (使用 -q 静默模式，减少输出以兼容 MCP 工具)
echo "[2/6] 构建 Docker 镜像..."
docker build -q -t kanban-metrics:latest . && echo "镜像构建成功"

# 3. 停止并删除旧容器
echo "[3/6] 停止并删除旧容器..."
docker stop kanban || true
docker rm kanban || true

# 4. 启动新容器
echo "[4/6] 启动新容器..."
docker run -d \
  --name kanban \
  --restart unless-stopped \
  -p 8000:8000 \
  -v /opt/kanban/config:/app/config \
  -v /opt/kanban/logs:/app/logs \
  -e CONFIG_PATH=/app/config/settings.yaml.local \
  kanban-metrics:latest

# 5. 执行数据库迁移
echo "[5/6] 执行数据库迁移..."
docker run --rm \
  --network host \
  -v /opt/kanban:/app \
  -e CONFIG_PATH=/app/config/settings.yaml.local \
  kanban-metrics:latest \
  alembic upgrade head

# 6. 验证容器状态
echo "[6/6] 验证容器状态..."
sleep 3
docker ps | grep kanban
echo ""
echo "容器日志 (最近 20 行):"
docker logs --tail 20 kanban

echo "==================================="
echo "部署更新完成!"
echo "API 文档: http://localhost:8000/docs"
echo "==================================="
