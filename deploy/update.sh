#!/bin/bash
# Kanban Metrics Docker 部署更新脚本
# 适用于 121 Linux 服务器环境

set -e

echo "==================================="
echo "Kanban Metrics 部署更新开始"
echo "==================================="

echo "[1/4] 拉取最新代码..."
git pull

echo "[2/4] 构建 Docker 镜像并部署..."
docker compose -f deploy/docker-compose.full.yml up -d --build


echo "[3/4] 执行数据库迁移..."
docker compose -f deploy/docker-compose.full.yml run --rm kanban alembic upgrade head

echo "[4/4] 验证容器状态..."
sleep 10
docker ps | grep deploy-kanban
echo ""
echo "容器日志（最近 20 行）："
docker logs --tail 20 deploy-kanban

echo "==================================="
echo "部署更新完成"
echo "API 文档: http://localhost:8100/docs"
echo "==================================="