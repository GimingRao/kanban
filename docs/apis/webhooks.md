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

| 状态码 | 说明 |
|-------|------|
| `200` | 同步处理完成，或重复事件短路 |
| `202` | 事件合法但被忽略（如非目标仓库/分支、无可处理 commit） |
| `400` | 请求契约非法（无效 JSON 或 payload 格式错误） |
| `401/403` | 鉴权失败 |

---

## 响应示例

### 200 - 处理成功

```json
{
  "status": "processed",
  "message": "webhook processed",
  "processed_commits": 3
}
```

### 400 - 无效请求

```json
{
  "detail": "invalid JSON payload"
}
```

或

```json
{
  "detail": "payload must be a JSON object"
}
```

---

## 幂等性设计

### 进程内去重

- Webhook 支持多层幂等头机制
- 默认使用请求头中的唯一标识符进行去重
- 如无幂等头，基于 payload 关键字段生成稳定幂等键

### 数据库防重

双层约束确保数据完整性：

1. **commit_sha 唯一约束**：防止同一 commit 重复入库
2. **(repo_id, patch_fingerprint) 联合唯一约束**：防止相同代码变更重复入库

---

## 说明

- Webhook 为 commit 采集主入口
- 处理 GitLab Push Hook 事件
- 自动解析 commit 信息并统计数据指标
- 支持所有仓库的增量数据采集
