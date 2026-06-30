#!/bin/bash
# Kanban Metrics Docker 部署更新脚本
# 适用于 121 Linux 服务器环境

set -e

# CentOS 7 默认没有 C.UTF-8，优先使用系统已安装的 UTF-8 locale，避免部署时输出告警。
if locale -a 2>/dev/null | grep -qi '^C\.UTF-8$'; then
  export LANG=C.UTF-8
  export LC_ALL=C.UTF-8
elif locale -a 2>/dev/null | grep -qi '^en_US\.utf8$'; then
  export LANG=en_US.UTF-8
  export LC_ALL=en_US.UTF-8
else
  export LANG=C
  unset LC_ALL
fi

echo "==================================="
echo "Kanban Metrics 部署更新开始"
echo "==================================="

echo "[1/4] 拉取最新代码..."
git pull

echo "[2/4] 构建 Docker 镜像并部署..."
# 使用独立 BuildKit builder (kanban-builder) 构建：
# - Docker 23.0.1 内嵌 BuildKit 在本机存在 gRPC healthcheck 卡死问题，需用独立容器绕开；
# - BUILDX_BUILDER 让 docker compose 的 build 阶段走 kanban-builder；
# - Dockerfile 里的 --mount=type=cache 缓存 pip 下载，依赖不变时秒级完成。
BUILDX_BUILDER=kanban-builder docker compose -f deploy/docker-compose.full.yml up -d --build


echo "[3/4] 执行数据库迁移..."
BUILDX_BUILDER=kanban-builder docker compose -f deploy/docker-compose.full.yml run --rm kanban alembic upgrade head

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