"""AI Code Kafka Consumer Domain Module.

This module provides Kafka consumer functionality for tracking AI-generated code
events from tools like Claude Code and Cursor.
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
