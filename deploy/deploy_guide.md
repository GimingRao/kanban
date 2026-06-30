# 更新仓库
```bash
cd /opt/kanban
git pull
BUILDX_BUILDER=kanban-builder docker compose -f deploy/docker-compose.full.yml up -d --build
BUILDX_BUILDER=kanban-builder docker compose -f deploy/docker-compose.full.yml run --rm kanban alembic upgrade head
```

Kafka 消费失败消息会写入宿主机目录 `/opt/kanban/data/kafka_failed_messages`，容器内对应路径为 `/app/logs/ai_code_consumer/failed_messages`。

只重建某一个服务：
```bash
BUILDX_BUILDER=kanban-builder docker compose -f deploy/docker-compose.full.yml up -d --build kanban
BUILDX_BUILDER=kanban-builder docker compose -f deploy/docker-compose.full.yml up -d --build git-webhook-gateway
```
查看状态和日志：
```bash
docker compose -f deploy/docker-compose.full.yml ps
docker compose -f deploy/docker-compose.full.yml logs -f kanban
docker compose -f deploy/docker-compose.full.yml logs -f git-webhook-gateway
```

# 重启服务
用 compose 最稳妥，进入项目根目录执行即可：
```bash
cd /opt/kanban
```

重启单个服务：
```bash
docker compose -f deploy/docker-compose.full.yml restart kanban
docker compose -f deploy/docker-compose.full.yml restart git-webhook-gateway
```
一起重启两个服务：
```bash
docker compose -f deploy/docker-compose.full.yml restart
```
