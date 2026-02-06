# GitLab Webhook API

## Push Hook

`POST /webhooks/gitlab/push`

### 请求头

- `X-Gitlab-Event: Push Hook`
- `X-Gitlab-Token: <secret>`
- `Idempotency-Key: <key>` 或 `X-Gitlab-Event-UUID: <uuid>`

### 请求体（关键字段）

- `object_kind` 必须为 `push`
- `project.web_url`
- `ref`
- `before`
- `after`
- `commits`（数组）
- `total_commits_count`

### 响应语义

- `200`：同步处理完成（含重复事件短路）
- `202`：已受理但当前事件被忽略（例如非目标仓库/分支）
- `400`：请求契约不合法
- `401/403`：鉴权失败

### 响应示例

```json
{
  "status": "processed",
  "message": "webhook processed",
  "processed_commits": 3
}
```
