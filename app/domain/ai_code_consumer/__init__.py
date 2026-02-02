"""AI 代码 Kafka 消费者领域模块。

此模块提供 Kafka 消费者功能，用于跟踪来自 Claude Code 和 Cursor
等工具的 AI 生成代码事件。
"""

from __future__ import annotations

from .config import AICodeConsumerConfig
from .consumer import AICodeKafkaConsumer
from .parser import MessageParser
from .matcher import CodeMatcher
from .storage import Storage

__all__ = [
    "AICodeConsumerConfig",
    "AICodeKafkaConsumer",
    "MessageParser",
    "CodeMatcher",
    "Storage",
]
