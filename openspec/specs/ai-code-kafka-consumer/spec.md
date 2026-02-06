# AI Code Kafka Consumer Spec

## Overview

Kafka 消费者服务，实时消费 AI 代码变更事件并存储到数据库，作为 AI 代码追踪系统的数据源入口。

## ADDED Requirements

### Requirement: AKC-001: Kafka 消费连接
系统必须能够连接到配置的 Kafka broker，订阅 `code-changes` topic，使用指定的 consumer group 进行消费。

#### Scenario: 成功连接 Kafka
- **WHEN** Kafka 服务配置正确且可用
- **THEN** 系统成功连接并订阅到 `code-changes` topic
- **AND** 使用指定的 consumer group ID

### Requirement: AKC-002: 消息解析
系统必须能够解析 Kafka 消息中的 AI 代码变更事件，字段契约为：
- `event_id`: 事件唯一标识（必填）
- `worker_id`: 用户/工具标识（必填）
- `timestamp`: 事件时间戳（必填）
- `git.repo_name`: 仓库名称（必填，`git` 不可为 `null`）
- `file.path`: 文件路径（必填）
- `changes.added_content`: 新增代码文本（必填）
- `changes.added`: 上游新增行数（选填）
- `changes.removed`: 上游删除行数（选填）

`ai_tool` 不是必填字段；缺失时系统使用默认值写入记录。

#### Scenario: 解析有效新结构消息
- **WHEN** 接收到包含上述必填字段的 Kafka 消息
- **THEN** 系统成功提取字段并生成可入库消息对象

#### Scenario: git 为空时丢弃消息
- **WHEN** 消息中的 `git` 为 `null` 或 `git.repo_name` 为空
- **THEN** 系统记录 warning 日志
- **AND** 跳过该条消息入库
- **AND** 允许消费继续推进（不阻塞后续消息）

### Requirement: AKC-003: 仓库解析与关联
系统必须能够根据 `repo_name` 解析仓库信息并关联到数据库中的 `Repo` 记录。

#### Scenario: 成功关联仓库
- **WHEN** `repo_name` 对应的仓库存在于数据库中
- **THEN** 系统将 `repo_id` 存储到 AI 记录中

#### Scenario: 仓库不存在
- **WHEN** `repo_name` 对应的仓库不存在于数据库中
- **THEN** 系统 AI 记录的 `repo_id` 为 `NULL`
- **AND** 记录警告日志

### Requirement: AKC-004: 用户关联
系统必须能够根据 `worker_id` 关联到数据库中的 `User` 记录。

#### Scenario: 成功关联用户
- **WHEN** `worker_id` 对应的用户存在于数据库中
- **THEN** 系统将 `user_id` 存储到 AI 记录中

#### Scenario: 用户不存在
- **WHEN** `worker_id` 对应的用户不存在于数据库中
- **THEN** 系统 AI 记录的 `user_id` 为 `NULL`
- **AND** 记录信息日志

### Requirement: AKC-005: 新增内容解析与行提取
系统必须从 `changes.added_content` 中提取新增代码行，不再依赖 unified diff（`+` 前缀）格式。

提取规则：
- 按行切分 `added_content`
- 过滤空白行
- 保留其余文本内容作为新增行

#### Scenario: added_content 多行提取
- **WHEN** `changes.added_content` 包含多行新增代码
- **THEN** 系统按行提取所有有效新增行
- **AND** 计算有效新增行总数

#### Scenario: added_content 为空或仅空白
- **WHEN** `changes.added_content` 为空字符串或仅空白字符
- **THEN** 系统不创建新增行记录
- **AND** 记录可追踪日志

### Requirement: AKC-006: 行内容标准化
系统必须对提取的每一行代码进行标准化处理：
- 将 tab 字符转换为 4 个空格
- 移除行尾空白
- 保留行首缩进

#### Scenario: 标准化包含 tab 的行
- **WHEN** 代码行包含 tab 字符
- **THEN** 系统将每个 tab 替换为 4 个空格
- **AND** 移除行尾空白

#### Scenario: 标准化包含行尾空白的行
- **WHEN** 代码行包含行尾空白
- **THEN** 系统移除所有行尾空白
- **AND** 保留行首缩进

### Requirement: AKC-007: AI 记录存储
系统必须将解析后的 AI 代码变更存储到 `AICodeRecord` 与 `AICodeLine` 记录。

记录口径：
- `lines_added_total` 以 `added_content` 实际提取的有效行数为准
- `changes.added` 作为参考值用于一致性校验，不作为唯一统计依据

#### Scenario: 存储完整的 AI 记录
- **WHEN** 消息解析成功且有新增行
- **THEN** 系统创建一条 `AICodeRecord` 记录
- **AND** 为每一行创建 `AICodeLine` 记录
- **AND** 存储原始行内容和标准化后的行内容
- **AND** 记录状态为 `pending`

#### Scenario: added 计数与实际行数不一致
- **WHEN** `changes.added` 与 `added_content` 实际有效行数不一致
- **THEN** 系统记录 warning 日志
- **AND** `lines_added_total` 仍使用实际提取行数

### Requirement: AKC-008: 事件去重
系统必须根据 `event_id` 去重，避免重复处理同一事件。

#### Scenario: 拒绝重复事件
- **WHEN** 接收到已存在的 `event_id`
- **THEN** 系统不创建新记录
- **AND** 记录信息日志
- **AND** 提交 offset（允许继续消费）

### Requirement: AKC-009: 异常处理与持久化
系统必须处理消息处理失败的情况，将失败消息持久化到本地文件，支持后续重放。

#### Scenario: 处理失败并持久化
- **WHEN** 消息处理过程中发生异常
- **THEN** 系统捕获异常并记录错误日志
- **AND** 将原始消息序列化后追加到本地文件
- **AND** 不提交 offset（下次重新消费）
- **AND** 继续处理下一条消息

#### Scenario: 从本地文件重放消息
- **WHEN** 管理员触发重放操作
- **THEN** 系统读取本地文件中的失败消息
- **AND** 重新处理每条消息
- **AND** 处理成功后删除文件中的对应消息

### Requirement: AKC-010: Offset 提交策略
系统必须在消息成功处理并持久化到数据库后提交 offset。

#### Scenario: 成功处理后提交 offset
- **WHEN** 消息成功处理并写入数据库
- **THEN** 系统提交该消息的 offset
- **AND** 确保数据不丢失

#### Scenario: 处理失败不提交 offset
- **WHEN** 消息处理失败
- **THEN** 系统不提交 offset
- **AND** 下次重新消费该消息

## Constraints

### C-001: 消息顺序
Kafka topic 应使用单个分区，确保同一文件的事件按时间顺序处理。

### C-002: 消费者性能
消费者必须能够处理每秒至少 100 条消息的吞吐量。

### C-003: 数据一致性
`AICodeRecord` 和 `AICodeLine` 的创建必须在同一数据库事务中，确保数据一致性。

### C-004: 失败消息文件
失败消息文件应按日期轮转，避免单文件过大。

### C-005: 消息结构兼容策略
系统按新结构消费，不要求兼容旧结构（例如 `changes.diff` / `changes.lines_added`）。

## Dependencies

- Kafka broker 可用性
- `code-changes` topic 已创建
- 数据库连接可用
- `users` 和 `repos` 表数据已同步

## Data Models

参见 `app/core/models.py`:
- `AICodeRecord`: AI 代码变更事件记录
- `AICodeLine`: AI 生成的代码行
- `User`: GitLab 用户（包含 `worker_id` 字段）
- `Repo`: GitLab 仓库

## Configuration

```python
class AICodeConsumerConfig:
    # Kafka 配置
    kafka_brokers: str
    kafka_topic: str = "code-changes"
    consumer_group: str = "ai-code-consumer-group"

    # 存储配置
    failed_messages_path: str = "/var/log/ai_code_consumer/failed_messages"

    # 性能配置
    poll_timeout_ms: int = 1000
    max_poll_records: int = 100
```

## Monitoring

监控指标：
- 消息消费速率（messages/second）
- 消息处理失败率
- 消费延迟（lag）
- AI 记录创建速率（records/second）
