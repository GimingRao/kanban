# GitLab Webhook API

## Push Hook

`POST /webhooks/gitlab/push`

---

## 请求头

- `X-Gitlab-Event: Push Hook`（必需）
- `X-Gitlab-Token: <secret>`（必需）
- 幂等头（可选，优先级从高到低）：
  - `Idempotency-Key`
  - `X-Gitlab-Event-UUID`
  - `X-Gitlab-Webhook-UUID`
  - `X-Request-Id`

如果以上幂等头都没有，服务端会基于 payload 关键字段生成稳定幂等键。

---

## 请求体关键字段

- `object_kind`（必须为 `push`）
- `project.web_url`
- `ref`
- `before`
- `after`
- `commits`（数组）
- `total_commits_count`

---

## 响应语义

- `200`：同步处理完成，或重复事件短路
- `202`：事件合法但被忽略（如非目标仓库/分支、无可处理 commit）
- `400`：请求契约非法
- `401/403`：鉴权失败

---

## 响应示例

```json
{
  "status": "processed",
  "message": "webhook processed",
  "processed_commits": 3
}
```

---

## 说明

- webhook 为 commit 采集主入口。
- 事件幂等去重为进程内内存去重。
- 入库防重为双层约束：`commit_sha` 唯一 + `(repo_id, patch_fingerprint)` 唯一。
