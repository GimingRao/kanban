"""Message parser for AI code events consumed from Kafka or HTTP."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from aiokafka.structs import ConsumerRecord

logger = logging.getLogger(__name__)


class ParsedMessage:
    """Parsed AI code event message."""

    def __init__(
        self,
        raw_message: Any,
        event_id: str,
        worker_id: str,
        user_email: str | None,
        ai_tool: str,
        timestamp: datetime,
        repo_name: str,
        file_path: str,
        diff_content: str,
        lines_added: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.raw_message = raw_message
        self.event_id = event_id
        self.worker_id = worker_id
        self.user_email = user_email
        self.ai_tool = ai_tool
        self.timestamp = timestamp
        self.repo_name = repo_name
        self.file_path = file_path
        # Keep field name for storage-model compatibility. Content now comes from changes.added_content.
        self.diff_content = diff_content
        self.lines_added = lines_added
        self.metadata = metadata or {}
        self.is_valid = True
        self.is_discarded = False
        self.discard_reason: str | None = None
        self.validation_errors: list[str] = []

    def add_error(self, error: str) -> None:
        self.is_valid = False
        self.validation_errors.append(error)

    def mark_discarded(self, reason: str) -> None:
        self.is_discarded = True
        self.discard_reason = reason


class MessageParser:
    """Parser for AI code events."""

    def __init__(self) -> None:
        self._parsed_count = 0
        self._error_count = 0
        self._discarded_count = 0

    def parse(self, message: ConsumerRecord) -> ParsedMessage:
        try:
            if not message.value:
                return self._create_invalid_message(message, "Empty message value")

            try:
                data = json.loads(message.value.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                return self._create_invalid_message(message, f"Invalid JSON: {e}")

            parsed = self.parse_payload(
                data,
                raw_message=message,
                fallback_event_id=f"{message.topic}-{message.partition}-{message.offset}",
            )
            self._finalize_parse_result(parsed)
            return parsed
        except Exception as e:
            logger.error(f"Unexpected error parsing message: {e}", exc_info=True)
            return self._create_invalid_message(message, f"Parsing error: {e}")

    def parse_payload(
        self,
        data: dict[str, Any],
        *,
        raw_message: Any = None,
        fallback_event_id: str | None = None,
    ) -> ParsedMessage:
        parsed = ParsedMessage(
            raw_message=raw_message,
            event_id=self._parse_event_id(data, fallback_event_id),
            worker_id=self._parse_worker_id(data),
            user_email=self._parse_user_email(data),
            ai_tool=self._parse_ai_tool(data),
            timestamp=self._parse_timestamp(data),
            repo_name=self._parse_repo_name(data),
            file_path=self._parse_file_path(data),
            diff_content=self._parse_added_content(data),
            lines_added=self._parse_lines_added(data),
            metadata=self._parse_metadata(data),
        )
        self._finalize_parse_result(parsed)
        return parsed

    def _finalize_parse_result(self, parsed: ParsedMessage) -> None:
        self._validate_parsed_message(parsed)

        if parsed.is_discarded:
            self._discarded_count += 1
        elif parsed.is_valid:
            self._parsed_count += 1
        else:
            self._error_count += 1

    def _create_invalid_message(
        self,
        message: Any,
        error_message: str,
    ) -> ParsedMessage:
        parsed = ParsedMessage(
            raw_message=message,
            event_id="",
            worker_id="",
            user_email=None,
            ai_tool="unknown",
            timestamp=datetime.utcnow(),
            repo_name="",
            file_path="",
            diff_content="",
        )
        parsed.add_error(error_message)
        self._error_count += 1
        return parsed

    def _parse_event_id(
        self,
        data: dict[str, Any],
        fallback_event_id: str | None = None,
    ) -> str:
        event_id = data.get("event_id")
        if not event_id:
            event_id = fallback_event_id or ""
        return str(event_id)

    def _parse_worker_id(self, data: dict[str, Any]) -> str:
        worker_id = data.get("worker_id") or data.get("user_id") or data.get("username")
        return str(worker_id) if worker_id else "unknown"

    def _parse_user_email(self, data: dict[str, Any]) -> str | None:
        git = data.get("git")
        if not isinstance(git, dict):
            return None
        user_email = git.get("user.email")
        if not user_email:
            return None
        normalized = str(user_email).strip().lower()
        return normalized or None

    def _parse_ai_tool(self, data: dict[str, Any]) -> str:
        ai_tool = (
            data.get("ai_tool")
            or data.get("tool")
            or data.get("source")
            or "unknown"
        ).lower()
        return ai_tool.replace("_", "-")

    def _parse_repo_name(self, data: dict[str, Any]) -> str:
        git = data.get("git")
        if not isinstance(git, dict):
            return ""
        repo_name = git.get("repo_name")
        return str(repo_name).strip() if repo_name else ""

    def _parse_timestamp(self, data: dict[str, Any]) -> datetime:
        timestamp_str = data.get("timestamp") or data.get("time")
        if not timestamp_str:
            return datetime.utcnow()

        try:
            if isinstance(timestamp_str, str):
                return datetime.fromisoformat(timestamp_str.replace("Z", "+00:00"))
            if isinstance(timestamp_str, (int, float)):
                return datetime.fromtimestamp(timestamp_str)
        except (ValueError, TypeError) as e:
            logger.warning(f"Invalid timestamp format: {timestamp_str}, error: {e}")

        return datetime.utcnow()

    def _parse_file_path(self, data: dict[str, Any]) -> str:
        file_data = data.get("file")
        if not isinstance(file_data, dict):
            return ""
        file_path = file_data.get("path")
        return str(file_path) if file_path else ""

    def _parse_added_content(self, data: dict[str, Any]) -> str:
        changes = data.get("changes")
        if not isinstance(changes, dict):
            return ""
        added_content = changes.get("added_content")
        return str(added_content) if added_content else ""

    def _parse_lines_added(self, data: dict[str, Any]) -> int | None:
        changes = data.get("changes")
        if not isinstance(changes, dict):
            return None

        lines_added = changes.get("added")
        if lines_added is None:
            return None
        try:
            return int(lines_added)
        except (ValueError, TypeError):
            return None

    def _parse_metadata(self, data: dict[str, Any]) -> dict[str, Any]:
        metadata = data.get("metadata") or {}
        if not isinstance(metadata, dict):
            return {}
        return metadata

    def _validate_parsed_message(self, parsed: ParsedMessage) -> None:
        if not parsed.event_id:
            parsed.add_error("Missing required field: event_id")

        if not parsed.repo_name:
            parsed.mark_discarded(
                "Business-discarded: missing git.repo_name (git is null or empty)"
            )
            return

        if not parsed.file_path:
            parsed.add_error("Missing required field: file.path")

        if not parsed.diff_content:
            parsed.add_error("Missing required field: changes.added_content")

    def get_stats(self) -> dict[str, int]:
        return {
            "parsed_count": self._parsed_count,
            "error_count": self._error_count,
            "discarded_count": self._discarded_count,
        }

    def reset_stats(self) -> None:
        self._parsed_count = 0
        self._error_count = 0
        self._discarded_count = 0
