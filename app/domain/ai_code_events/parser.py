from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.domain.processor.filters import EXCLUDED_EXTENSIONS
from app.utils import Normalizer, normalize_datetime

logger = logging.getLogger(__name__)


class ParsedAICodeEvent:
    """表示单条 AI 代码事件解析后的统一结果。"""

    def __init__(
        self,
        raw_payload: Any,
        event_id: str,
        worker_id: str,
        user_name: str | None,
        user_email: str | None,
        ai_tool: str,
        timestamp: datetime,
        repo_name: str,
        repo_url: str | None,
        file_path: str,
        diff_content: str,
        lines_added: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.raw_payload = raw_payload
        self.event_id = event_id
        self.worker_id = worker_id
        self.user_name = user_name
        self.user_email = user_email
        self.ai_tool = ai_tool
        self.timestamp = timestamp
        self.repo_name = repo_name
        self.repo_url = repo_url
        self.file_path = file_path
        self.diff_content = diff_content
        self.lines_added = lines_added
        self.metadata = metadata or {}
        self.is_valid = True
        self.is_discarded = False
        self.discard_reason: str | None = None
        self.validation_errors: list[str] = []

    def add_error(self, error: str) -> None:
        """记录结构校验错误。"""
        self.is_valid = False
        self.validation_errors.append(error)

    def mark_discarded(self, reason: str) -> None:
        """记录业务丢弃原因。"""
        self.is_discarded = True
        self.discard_reason = reason


class AICodeEventParser:
    """解析 HTTP 入站的 AI 代码事件载荷。"""

    def __init__(self) -> None:
        self._parsed_count = 0
        self._error_count = 0
        self._discarded_count = 0

    def parse_payload(
        self,
        data: dict[str, Any],
        *,
        raw_payload: Any = None,
        fallback_event_id: str | None = None,
    ) -> ParsedAICodeEvent:
        """将原始事件载荷解析为统一的领域对象。"""
        parsed = ParsedAICodeEvent(
            raw_payload=raw_payload,
            event_id=self._parse_event_id(data, fallback_event_id),
            worker_id=self._parse_worker_id(data),
            user_name=self._parse_user_name(data),
            user_email=self._parse_user_email(data),
            ai_tool=self._parse_ai_tool(data),
            timestamp=self._parse_timestamp(data),
            repo_name=self._parse_repo_name(data),
            repo_url=self._parse_repo_url(data),
            file_path=self._parse_file_path(data),
            diff_content=self._parse_added_content(data),
            lines_added=self._parse_lines_added(data),
            metadata=self._parse_metadata(data),
        )
        self._finalize_parse_result(parsed)
        return parsed

    def _finalize_parse_result(self, parsed: ParsedAICodeEvent) -> None:
        """执行统一校验并更新解析统计。"""
        self._validate_parsed_message(parsed)

        if parsed.is_discarded:
            self._discarded_count += 1
        elif parsed.is_valid:
            self._parsed_count += 1
        else:
            self._error_count += 1

    def _parse_event_id(
        self,
        data: dict[str, Any],
        fallback_event_id: str | None = None,
    ) -> str:
        """解析事件唯一标识。"""
        event_id = data.get("event_id")
        if not event_id:
            event_id = fallback_event_id or ""
        return str(event_id)

    def _parse_worker_id(self, data: dict[str, Any]) -> str:
        """优先读取 worker_id，并兼容 user_id 回填。"""
        worker_id = data.get("worker_id") or data.get("user_id")
        return Normalizer.optional_string(worker_id) or "unknown"

    def _parse_user_name(self, data: dict[str, Any]) -> str | None:
        """解析 Git 作者名。"""
        git = data.get("git")
        if not isinstance(git, dict):
            return None
        user_name = git.get("user.name")
        if not user_name:
            return None
        return Normalizer.optional_string(user_name)

    def _parse_user_email(self, data: dict[str, Any]) -> str | None:
        """解析 Git 作者邮箱。"""
        git = data.get("git")
        if not isinstance(git, dict):
            return None
        user_email = git.get("user.email")
        if not user_email:
            return None
        return Normalizer.email(user_email)

    def _parse_ai_tool(self, data: dict[str, Any]) -> str:
        """解析 AI 工具来源。"""
        ai_tool = (
            data.get("ai_tool")
            or data.get("tool")
            or data.get("source")
            or "unknown"
        ).lower()
        return ai_tool.replace("_", "-")

    def _parse_repo_name(self, data: dict[str, Any]) -> str:
        """解析仓库标识。"""
        git = data.get("git")
        if not isinstance(git, dict):
            return ""
        repo_name = git.get("repo_name")
        return Normalizer.optional_string(repo_name) or ""

    def _parse_repo_url(self, data: dict[str, Any]) -> str | None:
        """解析仓库远端地址。"""
        git = data.get("git")
        if not isinstance(git, dict):
            return None
        remote_url = git.get("remote_url")
        if not remote_url:
            return None
        return Normalizer.optional_string(remote_url)

    def _parse_timestamp(self, data: dict[str, Any]) -> datetime:
        """解析事件时间，失败时退回当前时间。"""
        timestamp_value = data.get("timestamp") or data.get("time")
        if not timestamp_value:
            return datetime.utcnow()

        try:
            if isinstance(timestamp_value, str):
                parsed = datetime.fromisoformat(timestamp_value.replace("Z", "+00:00"))
                return normalize_datetime(parsed) or datetime.utcnow()
            if isinstance(timestamp_value, (int, float)):
                parsed = datetime.fromtimestamp(timestamp_value, tz=timezone.utc)
                return normalize_datetime(parsed) or datetime.utcnow()
        except (ValueError, TypeError) as exc:
            logger.warning(
                "Invalid timestamp format: %s, error: %s",
                timestamp_value,
                exc,
            )

        return datetime.utcnow()

    def _parse_file_path(self, data: dict[str, Any]) -> str:
        """解析文件路径。"""
        file_data = data.get("file")
        if not isinstance(file_data, dict):
            return ""
        file_path = file_data.get("path")
        return Normalizer.optional_string(file_path) or ""

    def _parse_added_content(self, data: dict[str, Any]) -> str:
        """解析新增代码内容。"""
        changes = data.get("changes")
        if not isinstance(changes, dict):
            return ""
        added_content = changes.get("added_content")
        return str(added_content) if added_content else ""

    def _parse_lines_added(self, data: dict[str, Any]) -> int | None:
        """解析上报的新增行数。"""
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
        """解析附加元数据。"""
        metadata = data.get("metadata") or {}
        if not isinstance(metadata, dict):
            return {}
        return metadata

    def _validate_parsed_message(self, parsed: ParsedAICodeEvent) -> None:
        """执行事件结构与业务校验。"""
        if not parsed.event_id:
            parsed.add_error("Missing required field: event_id")

        if self._is_git_info_empty(parsed):
            parsed.mark_discarded("Business-discarded: empty git info")
            return

        if not parsed.repo_url:
            parsed.mark_discarded("Business-discarded: missing git.remote_url")
            return

        if not parsed.file_path:
            parsed.add_error("Missing required field: file.path")
        elif self._is_excluded_file(parsed.file_path):
            parsed.mark_discarded("Business-discarded: excluded file extension")
            return

        if not parsed.diff_content:
            parsed.add_error("Missing required field: changes.added_content")

    def _is_git_info_empty(self, parsed: ParsedAICodeEvent) -> bool:
        """判断解析后的 git 关键信息是否整体为空。"""
        return not any(
            (
                parsed.repo_name,
                parsed.repo_url,
                parsed.user_name,
                parsed.user_email,
            )
        )

    def _is_excluded_file(self, file_path: str) -> bool:
        """判断文件路径是否命中过滤扩展名。"""
        suffix = Path(file_path).suffix.lower()
        return suffix in EXCLUDED_EXTENSIONS

    def get_stats(self) -> dict[str, int]:
        """返回解析统计信息。"""
        return {
            "parsed_count": self._parsed_count,
            "error_count": self._error_count,
            "discarded_count": self._discarded_count,
        }

    def reset_stats(self) -> None:
        """重置解析统计信息。"""
        self._parsed_count = 0
        self._error_count = 0
        self._discarded_count = 0
