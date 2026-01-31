"""Storage Handler for AI Code Events."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import AICodeLine, AICodeRecord, Repo, User
from app.domain.ai_code_consumer.matcher import CodeMatcher
from app.domain.ai_code_consumer.parser import ParsedMessage

logger = logging.getLogger(__name__)


class Storage:
    """Storage handler for AI code events.

    This class handles database operations for storing AI-generated code
    events and related data.
    """

    def __init__(self) -> None:
        """Initialize the storage handler."""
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
        """Store an AI code event in the database.

        This method:
        1. Checks for duplicate event_id
        2. Finds associated repo by repo_name
        3. Finds associated user by worker_id
        4. Extracts added lines from diff
        5. Creates AICodeRecord and AICodeLine records

        Args:
            session: Database session
            parsed: Parsed message to store

        Returns:
            AICodeRecord | None: Created record instance or None if duplicate/error
        """
        try:
            # Check for duplicate event_id
            if self._event_exists(session, parsed.event_id):
                self._duplicates_skipped += 1
                logger.info(f"Duplicate event_id skipped: {parsed.event_id}")
                return None

            # Find repo by repo_name
            repo = self._matcher.find_repo_by_name(session, parsed.repo_name)
            if not repo:
                logger.warning(
                    f"Repo not found for repo_name: {parsed.repo_name}, "
                    f"event_id: {parsed.event_id}"
                )

            # Find user by worker_id
            user = self._matcher.find_user_by_worker_id(session, parsed.worker_id)
            if not user:
                logger.warning(
                    f"User not found for worker_id: {parsed.worker_id}, "
                    f"event_id: {parsed.event_id}"
                )

            # Extract added lines from diff
            added_lines = self._matcher.extract_added_lines(parsed.diff_content)

            if not added_lines:
                logger.warning(
                    f"No added lines found in diff for event_id: {parsed.event_id}, "
                    f"file_path: {parsed.file_path}"
                )
                # We still create the record even if no lines were extracted,
                # as the diff_content is stored for reference

            # Create the AI code record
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
            session.flush()  # Flush to get the record ID

            # Store individual lines
            self._store_lines(session, record, added_lines)

            self._records_stored += 1
            logger.info(
                f"Stored AI code record {record.event_id} "
                f"(repo_id: {record.repo_id}, user_id: {record.user_id}, "
                f"lines: {len(added_lines)})"
            )

            return record

        except Exception as e:
            self._errors += 1
            logger.error(f"Error storing AI code event: {e}", exc_info=True)
            raise

    def _event_exists(self, session: Session, event_id: str) -> bool:
        """Check if an event with the given event_id already exists.

        Args:
            session: Database session
            event_id: Event ID to check

        Returns:
            bool: True if event exists, False otherwise
        """
        stmt = select(AICodeRecord).where(AICodeRecord.event_id == event_id)
        existing = session.execute(stmt).scalars().first()
        return existing is not None

    def _store_lines(
        self,
        session: Session,
        record: AICodeRecord,
        added_lines: list[str],
    ) -> None:
        """Store individual lines for an AI code record.

        Args:
            session: Database session
            record: AI code record
            added_lines: List of added line contents (without '+' prefix)
        """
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
        """Normalize a line for storage and matching.

        Normalization strategy:
        1. Convert tabs to 4 spaces
        2. Remove trailing whitespace

        Args:
            line: Line content to normalize

        Returns:
            str: Normalized line
        """
        # Convert tabs to 4 spaces
        line = line.expandtabs(4)

        # Remove trailing whitespace
        line = line.rstrip()

        return line

    def update_record_status(
        self,
        session: Session,
        record: AICodeRecord,
        status: str,
    ) -> None:
        """Update the status of an AI code record.

        Args:
            session: Database session
            record: AI code record to update
            status: New status (pending, partially_matched, fully_matched)

        Raises:
            ValueError: If status is not valid
        """
        valid_statuses = ("pending", "partially_matched", "fully_matched")
        if status not in valid_statuses:
            raise ValueError(
                f"Invalid status: {status}. Valid statuses: {valid_statuses}"
            )

        record.status = status
        record.updated_at = datetime.utcnow()
        session.add(record)

        logger.debug(f"Updated record {record.event_id} status to {status}")

    def get_stats(self) -> dict[str, int]:
        """Get storage statistics.

        Returns:
            dict: Statistics dictionary
        """
        return {
            "records_stored": self._records_stored,
            "lines_stored": self._lines_stored,
            "errors": self._errors,
            "duplicates_skipped": self._duplicates_skipped,
        }

    def reset_stats(self) -> None:
        """Reset storage statistics."""
        self._records_stored = 0
        self._lines_stored = 0
        self._errors = 0
        self._duplicates_skipped = 0
