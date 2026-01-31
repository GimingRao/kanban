"""Message Parser for AI Code Events."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from aiokafka.structs import ConsumerRecord

logger = logging.getLogger(__name__)


class ParsedMessage:
    """Parsed message from Kafka.

    Attributes:
        raw_message: Original ConsumerRecord
        event_id: Unique event identifier
        worker_id: Worker/user identifier
        ai_tool: AI tool name (claude-code, cursor)
        timestamp: Event timestamp
        repo_name: Repository name in format "group/project"
        file_path: Path to the modified file
        diff_content: Unified diff content
        lines_added: Number of lines added
        metadata: Additional metadata from the message
        is_valid: Whether the message is valid
        validation_errors: List of validation errors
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
        """Initialize parsed message.

        Args:
            raw_message: Original ConsumerRecord
            event_id: Unique event identifier
            worker_id: Worker/user identifier
            ai_tool: AI tool name
            timestamp: Event timestamp
            repo_name: Repository name in format "group/project"
            file_path: Path to the modified file
            diff_content: Unified diff content
            lines_added: Number of lines added
            metadata: Additional metadata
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
        """Add a validation error.

        Args:
            error: Error message
        """
        self.is_valid = False
        self.validation_errors.append(error)


class MessageParser:
    """Parser for AI code event messages from Kafka.

    Supports parsing messages from Claude Code and Cursor AI tools.
    Expected message format (JSON):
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

    # Valid AI tool names
    VALID_AI_TOOLS = {"claude-code", "cursor"}

    def __init__(self) -> None:
        """Initialize the message parser."""
        self._parsed_count = 0
        self._error_count = 0

    def parse(self, message: ConsumerRecord) -> ParsedMessage:
        """Parse a Kafka message.

        Args:
            message: ConsumerRecord to parse

        Returns:
            ParsedMessage: Parsed message object
        """
        try:
            # Decode message value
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

            # Parse required fields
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

            # Validate parsed message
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
        """Create an invalid parsed message.

        Args:
            message: Original ConsumerRecord
            error_message: Error description

        Returns:
            ParsedMessage: Invalid message object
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
        """Parse event_id from message data.

        Args:
            data: Parsed JSON data
            message: Original ConsumerRecord

        Returns:
            str: Event ID or generated fallback
        """
        event_id = data.get("event_id") or data.get("event_id")
        if not event_id:
            # Generate fallback event_id from topic/partition/offset
            event_id = f"{message.topic}-{message.partition}-{message.offset}"
        return str(event_id)

    def _parse_worker_id(self, data: dict[str, Any], message: ConsumerRecord) -> str:
        """Parse worker_id from message data.

        Args:
            data: Parsed JSON data
            message: Original ConsumerRecord

        Returns:
            str: Worker ID
        """
        worker_id = data.get("worker_id") or data.get("user_id") or data.get("username")
        return str(worker_id) if worker_id else "unknown"

    def _parse_ai_tool(self, data: dict[str, Any], message: ConsumerRecord) -> str:
        """Parse ai_tool from message data.

        Args:
            data: Parsed JSON data
            message: Original ConsumerRecord

        Returns:
            str: AI tool name
        """
        ai_tool = (data.get("ai_tool") or data.get("tool") or "unknown").lower()
        if ai_tool not in self.VALID_AI_TOOLS:
            logger.warning(f"Unknown AI tool: {ai_tool}")
        return ai_tool

    def _parse_repo_name(self, data: dict[str, Any], message: ConsumerRecord) -> str:
        """Parse repo_name from message data.

        The repo_name is expected to be in format "group/project".

        Args:
            data: Parsed JSON data
            message: Original ConsumerRecord

        Returns:
            str: Repository name or empty string if not found
        """
        repo_name = data.get("repo_name") or data.get("repository") or ""
        return str(repo_name) if repo_name else ""

    def _parse_timestamp(self, data: dict[str, Any], message: ConsumerRecord) -> datetime:
        """Parse timestamp from message data.

        Args:
            data: Parsed JSON data
            message: Original ConsumerRecord

        Returns:
            datetime: Parsed timestamp or current time
        """
        timestamp_str = data.get("timestamp") or data.get("time")
        if not timestamp_str:
            return datetime.utcnow()

        try:
            # Try ISO format
            if isinstance(timestamp_str, str):
                # Handle various ISO formats
                timestamp_str = timestamp_str.replace("Z", "+00:00")
                return datetime.fromisoformat(timestamp_str)
            elif isinstance(timestamp_str, (int, float)):
                # Handle Unix timestamp
                return datetime.fromtimestamp(timestamp_str)
        except (ValueError, TypeError) as e:
            logger.warning(f"Invalid timestamp format: {timestamp_str}, error: {e}")

        return datetime.utcnow()

    def _parse_file_path(self, data: dict[str, Any], message: ConsumerRecord) -> str:
        """Parse file_path from message data.

        Args:
            data: Parsed JSON data
            message: Original ConsumerRecord

        Returns:
            str: File path
        """
        file_path = data.get("file_path") or data.get("path") or data.get("filename")
        return str(file_path) if file_path else ""

    def _parse_diff_content(self, data: dict[str, Any], message: ConsumerRecord) -> str:
        """Parse diff_content from message data.

        Args:
            data: Parsed JSON data
            message: Original ConsumerRecord

        Returns:
            str: Diff content
        """
        diff_content = data.get("diff_content") or data.get("diff") or ""
        return str(diff_content)

    def _parse_lines_added(self, data: dict[str, Any]) -> int:
        """Parse lines_added from message data.

        Args:
            data: Parsed JSON data

        Returns:
            int: Number of lines added
        """
        lines_added = data.get("lines_added") or data.get("added_lines") or 0
        try:
            return int(lines_added)
        except (ValueError, TypeError):
            return 0

    def _parse_metadata(self, data: dict[str, Any]) -> dict[str, Any]:
        """Parse metadata from message data.

        Args:
            data: Parsed JSON data

        Returns:
            dict: Metadata dictionary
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
        """Validate a parsed message.

        Args:
            parsed: Parsed message to validate
            message: Original ConsumerRecord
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
        """Get parser statistics.

        Returns:
            dict: Statistics dictionary
        """
        return {
            "parsed_count": self._parsed_count,
            "error_count": self._error_count,
        }

    def reset_stats(self) -> None:
        """Reset parser statistics."""
        self._parsed_count = 0
        self._error_count = 0
