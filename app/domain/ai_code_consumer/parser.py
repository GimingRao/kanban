"""AI 代码事件的消息解析器。"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from aiokafka.structs import ConsumerRecord

logger = logging.getLogger(__name__)


class ParsedMessage:
    """从 Kafka 解析的消息。

    Attributes:
        raw_message: 原始 ConsumerRecord
        event_id: 唯一事件标识符
        worker_id: 工作器/用户标识符
        ai_tool: AI 工具名称（claude-code、cursor）
        timestamp: 事件时间戳
        repo_name: 仓库名称，格式为 "group/project"
        file_path: 修改文件的路径
        diff_content: 统一差异内容
        lines_added: 添加的行数
        metadata: 来自消息的额外元数据
        is_valid: 消息是否有效
        validation_errors: 验证错误列表
    """

    def __init__(
        self,
        raw_message: ConsumerRecord,
        event_id: str,
        worker_id: str,
        ai_tool: str,
        timestamp: datetime,
        repo_name: str,
        file_path: str,
        diff_content: str,
        lines_added: int = 0,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """初始化解析消息。

        Args:
            raw_message: 原始 ConsumerRecord
            event_id: 唯一事件标识符
            worker_id: 工作器/用户标识符
            ai_tool: AI 工具名称
            timestamp: 事件时间戳
            repo_name: 仓库名称，格式为 "group/project"
            file_path: 修改文件的路径
            diff_content: 统一差异内容
            lines_added: 添加的行数
            metadata: 额外元数据
        """
        self.raw_message = raw_message
        self.event_id = event_id
        self.worker_id = worker_id
        self.ai_tool = ai_tool
        self.timestamp = timestamp
        self.repo_name = repo_name
        self.file_path = file_path
        self.diff_content = diff_content
        self.lines_added = lines_added
        self.metadata = metadata or {}
        self.is_valid = True
        self.validation_errors: list[str] = []

    def add_error(self, error: str) -> None:
        """添加验证错误。

        Args:
            error: 错误消息
        """
        self.is_valid = False
        self.validation_errors.append(error)


class MessageParser:
    """来自 Kafka 的 AI 代码事件消息解析器。

    支持解析来自 Claude Code 和 Cursor AI 工具的消息。
    预期的消息格式（JSON）：
    {
        "event_id": "unique-id",
        "worker_id": "user-or-worker-id",
        "ai_tool": "claude-code" | "cursor",
        "timestamp": "2024-01-01T00:00:00Z",
        "file_path": "/path/to/file.py",
        "diff_content": "...",
        "metadata": {...}
    }
    """

    # 有效的 AI 工具名称
    VALID_AI_TOOLS = {"claude-code", "cursor"}

    def __init__(self) -> None:
        """初始化消息解析器。"""
        self._parsed_count = 0
        self._error_count = 0

    def parse(self, message: ConsumerRecord) -> ParsedMessage:
        """解析 Kafka 消息。

        Args:
            message: 要解析的 ConsumerRecord

        Returns:
            ParsedMessage: 解析后的消息对象
        """
        try:
            # 解码消息值
            value = message.value
            if not value:
                return self._create_invalid_message(
                    message, "Empty message value"
                )

            try:
                data = json.loads(value.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                return self._create_invalid_message(
                    message, f"Invalid JSON: {e}"
                )

            # 解析必需字段
            event_id = self._parse_event_id(data, message)
            worker_id = self._parse_worker_id(data, message)
            ai_tool = self._parse_ai_tool(data, message)
            timestamp = self._parse_timestamp(data, message)
            repo_name = self._parse_repo_name(data, message)
            file_path = self._parse_file_path(data, message)
            diff_content = self._parse_diff_content(data, message)
            lines_added = self._parse_lines_added(data)
            metadata = self._parse_metadata(data)

            parsed = ParsedMessage(
                raw_message=message,
                event_id=event_id,
                worker_id=worker_id,
                ai_tool=ai_tool,
                timestamp=timestamp,
                repo_name=repo_name,
                file_path=file_path,
                diff_content=diff_content,
                lines_added=lines_added,
                metadata=metadata,
            )

            # 验证解析后的消息
            self._validate_parsed_message(parsed, message)

            if parsed.is_valid:
                self._parsed_count += 1
            else:
                self._error_count += 1

            return parsed

        except Exception as e:
            logger.error(f"Unexpected error parsing message: {e}", exc_info=True)
            return self._create_invalid_message(
                message, f"Parsing error: {e}"
            )

    def _create_invalid_message(
        self,
        message: ConsumerRecord,
        error_message: str,
    ) -> ParsedMessage:
        """创建无效的解析消息。

        Args:
            message: 原始 ConsumerRecord
            error_message: 错误描述

        Returns:
            ParsedMessage: 无效消息对象
        """
        parsed = ParsedMessage(
            raw_message=message,
            event_id="",
            worker_id="",
            ai_tool="unknown",
            timestamp=datetime.utcnow(),
            repo_name="",
            file_path="",
            diff_content="",
        )
        parsed.add_error(error_message)
        self._error_count += 1
        return parsed

    def _parse_event_id(self, data: dict[str, Any], message: ConsumerRecord) -> str:
        """从消息数据解析 event_id。

        Args:
            data: 解析后的 JSON 数据
            message: 原始 ConsumerRecord

        Returns:
            str: 事件 ID 或生成的后备值
        """
        event_id = data.get("event_id") or data.get("event_id")
        if not event_id:
            # 从 topic/partition/offset 生成后备 event_id
            event_id = f"{message.topic}-{message.partition}-{message.offset}"
        return str(event_id)

    def _parse_worker_id(self, data: dict[str, Any], message: ConsumerRecord) -> str:
        """从消息数据解析 worker_id。

        Args:
            data: 解析后的 JSON 数据
            message: 原始 ConsumerRecord

        Returns:
            str: 工作器 ID
        """
        worker_id = data.get("worker_id") or data.get("user_id") or data.get("username")
        return str(worker_id) if worker_id else "unknown"

    def _parse_ai_tool(self, data: dict[str, Any], message: ConsumerRecord) -> str:
        """从消息数据解析 ai_tool。

        Args:
            data: 解析后的 JSON 数据
            message: 原始 ConsumerRecord

        Returns:
            str: AI 工具名称
        """
        ai_tool = (data.get("ai_tool") or data.get("tool") or "unknown").lower()
        if ai_tool not in self.VALID_AI_TOOLS:
            logger.warning(f"Unknown AI tool: {ai_tool}")
        return ai_tool

    def _parse_repo_name(self, data: dict[str, Any], message: ConsumerRecord) -> str:
        """从消息数据解析 repo_name。

        repo_name 应为 "group/project" 格式。

        Args:
            data: 解析后的 JSON 数据
            message: 原始 ConsumerRecord

        Returns:
            str: 仓库名称，未找到则返回空字符串
        """
        repo_name = data.get("repo_name") or data.get("repository") or ""
        return str(repo_name) if repo_name else ""

    def _parse_timestamp(self, data: dict[str, Any], message: ConsumerRecord) -> datetime:
        """从消息数据解析 timestamp。

        Args:
            data: 解析后的 JSON 数据
            message: 原始 ConsumerRecord

        Returns:
            datetime: 解析后的时间戳或当前时间
        """
        timestamp_str = data.get("timestamp") or data.get("time")
        if not timestamp_str:
            return datetime.utcnow()

        try:
            # 尝试 ISO 格式
            if isinstance(timestamp_str, str):
                # 处理各种 ISO 格式
                timestamp_str = timestamp_str.replace("Z", "+00:00")
                return datetime.fromisoformat(timestamp_str)
            elif isinstance(timestamp_str, (int, float)):
                # 处理 Unix 时间戳
                return datetime.fromtimestamp(timestamp_str)
        except (ValueError, TypeError) as e:
            logger.warning(f"Invalid timestamp format: {timestamp_str}, error: {e}")

        return datetime.utcnow()

    def _parse_file_path(self, data: dict[str, Any], message: ConsumerRecord) -> str:
        """从消息数据解析 file_path。

        Args:
            data: 解析后的 JSON 数据
            message: 原始 ConsumerRecord

        Returns:
            str: 文件路径
        """
        file_path = data.get("file_path") or data.get("path") or data.get("filename")
        return str(file_path) if file_path else ""

    def _parse_diff_content(self, data: dict[str, Any], message: ConsumerRecord) -> str:
        """从消息数据解析 diff_content。

        Args:
            data: 解析后的 JSON 数据
            message: 原始 ConsumerRecord

        Returns:
            str: 差异内容
        """
        diff_content = data.get("diff_content") or data.get("diff") or ""
        return str(diff_content)

    def _parse_lines_added(self, data: dict[str, Any]) -> int:
        """从消息数据解析 lines_added。

        Args:
            data: 解析后的 JSON 数据

        Returns:
            int: 添加的行数
        """
        lines_added = data.get("lines_added") or data.get("added_lines") or 0
        try:
            return int(lines_added)
        except (ValueError, TypeError):
            return 0

    def _parse_metadata(self, data: dict[str, Any]) -> dict[str, Any]:
        """从消息数据解析 metadata。

        Args:
            data: 解析后的 JSON 数据

        Returns:
            dict: 元数据字典
        """
        metadata = data.get("metadata") or {}
        if not isinstance(metadata, dict):
            metadata = {}
        return metadata

    def _validate_parsed_message(
        self,
        parsed: ParsedMessage,
        message: ConsumerRecord,
    ) -> None:
        """验证解析后的消息。

        Args:
            parsed: 要验证的解析消息
            message: 原始 ConsumerRecord
        """
        if not parsed.repo_name:
            parsed.add_error("Missing required field: repo_name")

        if not parsed.file_path:
            parsed.add_error("Missing required field: file_path")

        if not parsed.diff_content:
            parsed.add_error("Missing required field: diff_content")

        if parsed.ai_tool not in self.VALID_AI_TOOLS:
            parsed.add_error(
                f"Invalid ai_tool: {parsed.ai_tool}. "
                f"Valid tools: {self.VALID_AI_TOOLS}"
            )

    def get_stats(self) -> dict[str, int]:
        """获取解析器统计信息。

        Returns:
            dict: 统计信息字典
        """
        return {
            "parsed_count": self._parsed_count,
            "error_count": self._error_count,
        }

    def reset_stats(self) -> None:
        """重置解析器统计信息。"""
        self._parsed_count = 0
        self._error_count = 0
