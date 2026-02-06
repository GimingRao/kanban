# Webhook Auth And Idempotency Spec

## Overview

系统为 GitLab Push Webhook 提供鉴权与幂等处理能力。

## Requirements

### Requirement: Webhook Header 契约
系统 MUST 按约定请求头处理 webhook 鉴权与幂等。

#### Scenario: 请求头满足契约
- **WHEN** 请求包含 `X-Gitlab-Event`、`X-Gitlab-Token`
- **THEN** 系统进入鉴权与幂等处理流程

#### Scenario: 请求头不满足契约
- **WHEN** 请求缺失必要头
- **THEN** 系统返回 HTTP `400` 或 `401/403` 并终止处理

### Requirement: Webhook Token 鉴权
系统 MUST 使用 `X-Gitlab-Token` 与服务端配置密钥进行鉴权。

#### Scenario: Token 校验通过
- **WHEN** `X-Gitlab-Token` 与配置一致
- **THEN** 系统继续执行后续处理

#### Scenario: Token 校验失败
- **WHEN** `X-Gitlab-Token` 缺失或与配置不一致
- **THEN** 系统返回 HTTP `401` 或 `403`

### Requirement: 进程内幂等去重
系统 MUST 基于幂等键在进程内内存中去重 webhook 重试请求。

#### Scenario: 使用主幂等键
- **WHEN** 请求包含 `Idempotency-Key`
- **THEN** 系统使用该值作为去重键

#### Scenario: 使用回退幂等键
- **WHEN** 缺失 `Idempotency-Key` 但存在 `X-Gitlab-Event-UUID`
- **THEN** 系统使用 `X-Gitlab-Event-UUID` 作为去重键

#### Scenario: 无头部幂等键
- **WHEN** 上述幂等头都缺失
- **THEN** 系统基于 payload 关键字段生成稳定幂等键

#### Scenario: 同进程重复事件
- **WHEN** 去重键已存在于内存缓存
- **THEN** 系统跳过重复处理并返回成功响应

### Requirement: Webhook 成功响应语义
系统 MUST 按处理阶段返回 `200/202`。

#### Scenario: 同步处理完成
- **WHEN** 事件在响应前完成处理
- **THEN** 系统返回 HTTP `200`

#### Scenario: 事件被忽略
- **WHEN** 事件通过基础校验但不满足处理条件（如非目标分支）
- **THEN** 系统返回 HTTP `202`
