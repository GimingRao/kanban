# Kanban Metrics 服务器升级指南

## 快速升级

登录 121 服务器，执行以下命令：

```bash
cd /opt/kanban
./deploy/update.sh
```

## 脚本执行流程

1. 拉取最新代码
2. 构建 Docker 镜像
3. 停止并删除旧容器
4. 启动新容器
5. 执行数据库迁移
6. 验证容器状态

## 验证升级结果

升级完成后，访问 API 文档确认服务正常：

```
http://192.168.2.121:8000/docs
```

## 故障排查

| 问题 | 命令 |
|------|------|
| 查看容器状态 | `docker ps \| grep kanban` |
| 查看容器日志 | `docker logs kanban` |
| 检查数据库 | `docker ps \| grep postgres` |
| 检查端口占用 | `sudo netstat -tlnp \| grep 8000` |
