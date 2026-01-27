# Kanban Metrics

GitLab 看板指标采集与查询服务：增量拉取提交，过滤无效行与文件，日统计落库，API 聚合月度日均（工作日口径）。

## 配置

`.env` 示例：

```
GITLAB_TOKEN=your_token
GITLAB_BASE_URL=https://gitlab.com
TIMEZONE=Asia/Shanghai
DATABASE_DSN=postgresql+psycopg://user:pass@localhost:5432/kanban
REPOS_PATH=config/repos.yaml
SCHEDULE_TIME=01:00
```

## 仓库列表

见 `config/repos.yaml`。

## 运行

```
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## 定时任务

```
from app.scheduler import build_scheduler

scheduler = build_scheduler()
scheduler.start()
```

## 回填

可以修改 `job_state` 中的游标或手工调用 `collect_commits` 进行回填。
