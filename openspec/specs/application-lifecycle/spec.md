# Application Lifecycle Spec

## Overview

统一管理应用的生命周期，在 FastAPI 应用启动时自动初始化后台服务（调度器、Kafka 消费者），在应用关闭时清理这些服务。

## Purpose

确保应用的后台服务（调度器和 Kafka 消费者）在应用启动时自动初始化，在应用关闭时优雅地停止，保证服务的完整性和数据一致性。

## Requirements

### Requirement: AL-001: 应用启动时初始化调度器
系统必须在 FastAPI 应用启动时自动构建并启动后台调度器。

#### Scenario: 成功启动调度器
- **WHEN** FastAPI 应用启动
- **THEN** 系统调用 `build_scheduler()` 构建调度器
- **AND** 调用 `scheduler.start()` 启动调度器
- **AND** 调度器开始按配置的时间规则执行采集任务

#### Scenario: 调度器启动失败不影响应用启动
- **WHEN** 调度器启动过程中发生异常
- **THEN** 系统记录错误日志
- **AND** 抛出异常阻止应用启动（确保组件完整性）

### Requirement: AL-002: 应用启动时初始化 Kafka 消费者
系统必须在 FastAPI 应用启动时自动启动 Kafka 消费者服务。

#### Scenario: 成功启动 Kafka 消费者
- **WHEN** FastAPI 应用启动
- **THEN** 系统启动 Kafka 消费者
- **AND** 消费者开始消费 `code-changes` topic
- **AND** 消费者在后台线程中运行

#### Scenario: Kafka 消费者启动失败不影响应用启动
- **WHEN** Kafka 消费者启动过程中发生异常
- **THEN** 系统记录错误日志
- **AND** 抛出异常阻止应用启动（确保组件完整性）

### Requirement: AL-003: 应用关闭时停止调度器
系统必须在 FastAPI 应用关闭时优雅地停止调度器。

#### Scenario: 优雅停止调度器
- **WHEN** FastAPI 应用接收到关闭信号
- **THEN** 系统调用 `scheduler.shutdown()` 停止调度器
- **AND** 等待正在执行的任务完成
- **AND** 不再调度新任务

### Requirement: AL-004: 应用关闭时停止 Kafka 消费者
系统必须在 FastAPI 应用关闭时停止 Kafka 消费者服务。

#### Scenario: 优雅停止 Kafka 消费者
- **WHEN** FastAPI 应用接收到关闭信号
- **THEN** 系统停止 Kafka 消费者
- **AND** 关闭消费者连接
- **AND** 提交最后的 offset

### Requirement: AL-005: 后台服务启动顺序
系统必须按照正确的顺序启动后台服务，确保依赖关系正确。

#### Scenario: 按顺序启动后台服务
- **WHEN** FastAPI 应用启动
- **THEN** 系统先启动调度器
- **AND** 然后启动 Kafka 消费者
- **AND** 所有服务启动完成后应用才接收请求

### Requirement: AL-006: 后台服务关闭顺序
系统必须按照正确的顺序关闭后台服务，确保数据完整性。

#### Scenario: 按逆序关闭后台服务
- **WHEN** FastAPI 应用关闭
- **THEN** 系统先停止 Kafka 消费者
- **AND** 然后停止调度器
- **AND** 所有服务停止完成后应用才退出

## Constraints

### C-001: 启动超时
后台服务启动必须在合理时间内完成，否则应用启动失败。

### C-002: 关闭超时
后台服务关闭时设置超时时间，超时后强制关闭。

### C-003: 线程安全
调度器和消费者在后台线程中运行，与 API 服务器共享进程资源，必须确保线程安全。

### C-004: 数据库会话
后台服务使用独立的数据库会话，与 API 请求的会话隔离。

## Dependencies

- FastAPI lifespan events
- APScheduler BackgroundScheduler
- Kafka consumer
- 数据库连接

## Configuration

无新增配置。使用现有的调度器和 Kafka 消费者配置。

## Usage Example

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.domain.scheduler.service import build_scheduler
from app.domain.ai_code_consumer.service import start_consumer, stop_consumer

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动
    scheduler = build_scheduler()
    scheduler.start()
    consumer = start_consumer()
    yield
    # 关闭
    stop_consumer(consumer)
    scheduler.shutdown()

app = FastAPI(lifespan=lifespan)
```

## Monitoring Considerations

1. **启动日志**: 记录每个后台服务的启动状态
2. **关闭日志**: 记录每个后台服务的关闭状态
3. **健康检查**: 提供健康检查端点查询后台服务状态
