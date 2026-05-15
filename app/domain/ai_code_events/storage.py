from __future__ import annotations

import logging
from datetime import datetime, timedelta
import hashlib

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import AICodeLine, AICodeRecord
from app.domain.ai_code_events.line_extractor import extract_added_lines
from app.domain.ai_code_events.parser import ParsedAICodeEvent
from app.domain.users import resolve_repo, resolve_user
from app.utils import Normalizer, normalize_datetime

logger = logging.getLogger(__name__)
DEDUP_WINDOW = timedelta(minutes=5)


class AICodeEventStorage:
    """负责 AI 代码事件的持久化与落库统计。"""

    def __init__(self) -> None:
        self._records_stored = 0
        self._lines_stored = 0
        self._errors = 0
        self._duplicates_skipped = 0

    def store_ai_code_event(
        self,
        session: Session,
        parsed: ParsedAICodeEvent,
    ) -> AICodeRecord | None:
        """将解析后的 AI 代码事件保存到数据库。"""
        try:
            if self._event_exists(session, parsed.event_id):
                self._duplicates_skipped += 1
                logger.info("Duplicate event_id skipped: %s", parsed.event_id)
                return None

            user = resolve_user(
                session,
                git_name=parsed.user_name,
                email=parsed.user_email,
                worker_id=parsed.worker_id,
            )
            repo = resolve_repo(
                session,
                repo_key=Normalizer.repo_key_from_url(parsed.repo_url) or parsed.repo_name,
                repo_url=parsed.repo_url,
            )

            added_lines = extract_added_lines(parsed.diff_content)
            if parsed.lines_added is not None and parsed.lines_added != len(added_lines):
                logger.warning(
                    "Added line count mismatch for event_id=%s: changes.added=%s, extracted_lines=%s",
                    parsed.event_id,
                    parsed.lines_added,
                    len(added_lines),
                )

            if not added_lines:
                logger.warning(
                    "No added lines found in added_content for event_id: %s, file_path: %s",
                    parsed.event_id,
                    parsed.file_path,
                )
            normalized_timestamp = normalize_datetime(parsed.timestamp)
            if normalized_timestamp is None:
                raise ValueError("parsed.timestamp is required")
            dedup_fingerprint = self._build_dedup_fingerprint(
                user_id=user.id,
                repo_id=repo.id if repo is not None else None,
                file_path=parsed.file_path,
                ai_tool=parsed.ai_tool,
                diff_content=parsed.diff_content,
            )
            if self._duplicate_content_exists(
                session,
                dedup_fingerprint=dedup_fingerprint,
                timestamp=normalized_timestamp,
            ):
                self._duplicates_skipped += 1
                logger.info(
                    "Duplicate AI content skipped: event_id=%s fingerprint=%s",
                    parsed.event_id,
                    dedup_fingerprint,
                )
                return None

            record = AICodeRecord(
                event_id=parsed.event_id,
                ai_tool=parsed.ai_tool,
                timestamp=normalized_timestamp,
                repo_id=repo.id if repo is not None else None,
                user_id=user.id,
                file_path=parsed.file_path,
                diff_content=parsed.diff_content,
                lines_added_total=len(added_lines),
                dedup_fingerprint=dedup_fingerprint,
                status="pending",
            )

            session.add(record)
            session.flush()
            self._store_lines(session, record, added_lines)

            self._records_stored += 1
            logger.info(
                "Stored AI code record %s (repo_id: %s, user_id: %s, lines: %s)",
                record.event_id,
                record.repo_id,
                record.user_id,
                len(added_lines),
            )
            return record
        except Exception as exc:
            self._errors += 1
            logger.error("Error storing AI code event: %s", exc, exc_info=True)
            raise

    def _event_exists(self, session: Session, event_id: str) -> bool:
        """检查事件是否已存在，避免重复入库。"""
        stmt = select(AICodeRecord).where(AICodeRecord.event_id == event_id)
        existing = session.execute(stmt).scalars().first()
        return existing is not None

    def _build_dedup_fingerprint(
        self,
        *,
        user_id: int | None,
        repo_id: int | None,
        file_path: str,
        ai_tool: str,
        diff_content: str,
    ) -> str:
        """根据入库核心字段生成 5 分钟内容去重指纹。"""
        parts = [
            str(user_id or ""),
            str(repo_id or ""),
            Normalizer.file_path(file_path),
            ai_tool.strip().lower(),
            diff_content,
        ]
        payload = "\x1f".join(parts)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _duplicate_content_exists(
        self,
        session: Session,
        *,
        dedup_fingerprint: str,
        timestamp: datetime,
    ) -> bool:
        """检查 5 分钟窗口内是否已有相同内容的 AI 记录。"""
        window_start = timestamp - DEDUP_WINDOW
        window_end = timestamp + DEDUP_WINDOW
        stmt = (
            select(AICodeRecord.id)
            .where(AICodeRecord.dedup_fingerprint == dedup_fingerprint)
            .where(AICodeRecord.timestamp >= window_start)
            .where(AICodeRecord.timestamp <= window_end)
            .limit(1)
        )
        existing = session.execute(stmt).scalars().first()
        return existing is not None

    def _store_lines(
        self,
        session: Session,
        record: AICodeRecord,
        added_lines: list[str],
    ) -> None:
        """将新增代码行拆分为明细记录。"""
        for line_number, line_content in enumerate(added_lines, start=1):
            ai_line = AICodeLine(
                record_id=record.id,
                line_number=line_number,
                line_content=line_content,
                line_content_normalized=Normalizer.code_line(line_content),
            )
            session.add(ai_line)
            self._lines_stored += 1

    def update_record_status(
        self,
        session: Session,
        record: AICodeRecord,
        status: str,
    ) -> None:
        """更新 AI 代码记录的匹配状态。"""
        valid_statuses = ("pending", "partially_matched", "fully_matched")
        if status not in valid_statuses:
            raise ValueError(
                f"Invalid status: {status}. Valid statuses: {valid_statuses}"
            )

        record.status = status
        record.updated_at = datetime.utcnow()
        session.add(record)
        logger.debug("Updated record %s status to %s", record.event_id, status)

    def get_stats(self) -> dict[str, int]:
        """返回存储统计信息。"""
        return {
            "records_stored": self._records_stored,
            "lines_stored": self._lines_stored,
            "errors": self._errors,
            "duplicates_skipped": self._duplicates_skipped,
        }

    def reset_stats(self) -> None:
        """重置存储统计信息。"""
        self._records_stored = 0
        self._lines_stored = 0
        self._errors = 0
        self._duplicates_skipped = 0
