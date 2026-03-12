from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import AICodeLine, AICodeRecord
from app.domain.ai_code_consumer.matcher import CodeMatcher
from app.domain.ai_code_consumer.parser import ParsedMessage

logger = logging.getLogger(__name__)


class Storage:
    """Persistence workflow for AI code events."""

    def __init__(self) -> None:
        self._records_stored = 0
        self._lines_stored = 0
        self._errors = 0
        self._duplicates_skipped = 0
        self._matcher = CodeMatcher()

    def store_ai_code_event(
        self,
        session: Session,
        parsed: ParsedMessage,
    ) -> AICodeRecord | None:
        try:
            if self._event_exists(session, parsed.event_id):
                self._duplicates_skipped += 1
                logger.info("Duplicate event_id skipped: %s", parsed.event_id)
                return None

            repo = self._matcher.find_repo_by_name(session, parsed.repo_name)
            if not repo:
                logger.warning(
                    "Repo not found for repo_name: %s, event_id: %s",
                    parsed.repo_name,
                    parsed.event_id,
                )

            user = self._matcher.find_user(session, parsed.user_email, parsed.worker_id)
            if not user:
                logger.warning(
                    "User not found for email=%s worker_id=%s, event_id=%s",
                    parsed.user_email,
                    parsed.worker_id,
                    parsed.event_id,
                )

            added_lines = self._matcher.extract_added_lines(parsed.diff_content)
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

            record = AICodeRecord(
                event_id=parsed.event_id,
                worker_id=parsed.worker_id,
                ai_tool=parsed.ai_tool,
                timestamp=parsed.timestamp,
                repo_id=repo.id if repo else None,
                user_id=user.id if user else None,
                file_path=parsed.file_path,
                diff_content=parsed.diff_content,
                lines_added_total=len(added_lines),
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
        except Exception as e:
            self._errors += 1
            logger.error("Error storing AI code event: %s", e, exc_info=True)
            raise

    def _event_exists(self, session: Session, event_id: str) -> bool:
        stmt = select(AICodeRecord).where(AICodeRecord.event_id == event_id)
        existing = session.execute(stmt).scalars().first()
        return existing is not None

    def _store_lines(
        self,
        session: Session,
        record: AICodeRecord,
        added_lines: list[str],
    ) -> None:
        for line_number, line_content in enumerate(added_lines, start=1):
            normalized = self._normalize_line(line_content)
            ai_line = AICodeLine(
                record_id=record.id,
                line_number=line_number,
                line_content=line_content,
                line_content_normalized=normalized,
            )
            session.add(ai_line)
            self._lines_stored += 1

    def _normalize_line(self, line: str) -> str:
        line = line.expandtabs(4)
        line = line.rstrip()
        return line

    def update_record_status(
        self,
        session: Session,
        record: AICodeRecord,
        status: str,
    ) -> None:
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
        return {
            "records_stored": self._records_stored,
            "lines_stored": self._lines_stored,
            "errors": self._errors,
            "duplicates_skipped": self._duplicates_skipped,
        }

    def reset_stats(self) -> None:
        self._records_stored = 0
        self._lines_stored = 0
        self._errors = 0
        self._duplicates_skipped = 0
