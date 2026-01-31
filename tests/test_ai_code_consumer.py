"""Unit tests for AI Code Kafka Consumer.

This module tests the following components:
- MessageParser: Parse and validate Kafka messages
- CodeMatcher: Match AI code events with repos/users
- Storage: Store AI code events in database
- AICodeKafkaConsumer: Orchestrate consumption and processing
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from aiokafka.structs import ConsumerRecord, TopicPartition
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import Base
from app.core.models import AICodeLine, AICodeRecord, CommitStat, Department, Repo, User
from app.domain.ai_code_consumer.config import AICodeConsumerConfig
from app.domain.ai_code_consumer.consumer import AICodeKafkaConsumer, ConsumerStats
from app.domain.ai_code_consumer.matcher import CodeMatcher
from app.domain.ai_code_consumer.parser import MessageParser, ParsedMessage
from app.domain.ai_code_consumer.storage import Storage


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def db_session() -> Session:
    """Create a test database session.

    Returns:
        A new SQLAlchemy session with an in-memory SQLite database.
    """
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    return Session()


@pytest.fixture
def sample_repo(db_session: Session) -> Repo:
    """Create a sample repository for testing.

    Args:
        db_session: Test database session.

    Returns:
        A Repo instance.
    """
    repo = Repo(
        repo_key="test-group/test-project",
        name="Test Project",
        web_url="https://gitlab.example.com/test-group/test-project",
    )
    db_session.add(repo)
    db_session.commit()
    return repo


@pytest.fixture
def sample_user(db_session: Session) -> User:
    """Create a sample user for testing.

    Args:
        db_session: Test database session.

    Returns:
        A User instance.
    """
    user = User(
        gitlab_user_id=12345,
        username="testuser",
        name="Test User",
        email="test@example.com",
        worker_id="worker_abc123",
    )
    db_session.add(user)
    db_session.commit()
    return user


@pytest.fixture
def sample_department(db_session: Session) -> Department:
    """Create a sample department for testing.

    Args:
        db_session: Test database session.

    Returns:
        A Department instance.
    """
    dept = Department(name="Engineering", path="1/")
    db_session.add(dept)
    db_session.commit()
    return dept


@pytest.fixture
def consumer_config(tmp_path: Path) -> AICodeConsumerConfig:
    """Create a consumer config for testing.

    Args:
        tmp_path: Temporary directory path.

    Returns:
        AICodeConsumerConfig instance.
    """
    return AICodeConsumerConfig(
        kafka_brokers="localhost:9092",
        kafka_topic="ai-code-events",
        consumer_group="test-consumer-group",
        failed_messages_path=str(tmp_path / "failed_messages"),
        poll_timeout_ms=1000,
        max_poll_records=100,
    )


@pytest.fixture
def message_parser() -> MessageParser:
    """Create a MessageParser instance.

    Returns:
        MessageParser instance.
    """
    return MessageParser()


@pytest.fixture
def code_matcher() -> CodeMatcher:
    """Create a CodeMatcher instance.

    Returns:
        CodeMatcher instance.
    """
    return CodeMatcher()


@pytest.fixture
def storage() -> Storage:
    """Create a Storage instance.

    Returns:
        Storage instance.
    """
    return Storage()


def _create_consumer_record(
    topic: str = "ai-code-events",
    partition: int = 0,
    offset: int = 0,
    key: bytes | None = None,
    value: bytes | None = None,
) -> ConsumerRecord:
    """Helper to create a ConsumerRecord.

    Args:
        topic: Kafka topic name.
        partition: Partition number.
        offset: Message offset.
        key: Message key bytes.
        value: Message value bytes.

    Returns:
        ConsumerRecord instance.
    """
    return ConsumerRecord(
        topic=topic,
        partition=partition,
        offset=offset,
        key=key,
        value=value,
        checksum=0,
        serialized_key_size=len(key) if key else 0,
        serialized_value_size=len(value) if value else 0,
        timestamp=0,
        timestamp_type=0,
        headers=None,
    )


# =============================================================================
# MessageParser Tests
# =============================================================================


class TestMessageParser:
    """Test cases for MessageParser."""

    def test_parse_valid_claude_code_message(self, message_parser: MessageParser) -> None:
        """Test parsing a valid Claude Code message.

        Args:
            message_parser: MessageParser fixture.
        """
        message_data = {
            "event_id": "evt_claude_20250131_120000",
            "worker_id": "worker_abc123",
            "ai_tool": "claude-code",
            "timestamp": "2025-01-31T12:00:00Z",
            "repo_name": "test-group/test-project",
            "file_path": "src/module.py",
            "diff_content": "@@ -1,1 +1,2 @@\n+def new_function():\n+    pass",
            "lines_added": 2,
            "metadata": {"model": "claude-3-opus"},
        }

        message = _create_consumer_record(
            value=json.dumps(message_data).encode("utf-8")
        )

        parsed = message_parser.parse(message)

        assert parsed.is_valid is True
        assert parsed.event_id == "evt_claude_20250131_120000"
        assert parsed.worker_id == "worker_abc123"
        assert parsed.ai_tool == "claude-code"
        assert parsed.repo_name == "test-group/test-project"
        assert parsed.file_path == "src/module.py"
        assert parsed.diff_content.startswith("@@ -1,1")
        assert parsed.lines_added == 2
        assert parsed.metadata == {"model": "claude-3-opus"}
        assert len(parsed.validation_errors) == 0

    def test_parse_valid_cursor_message(self, message_parser: MessageParser) -> None:
        """Test parsing a valid Cursor message.

        Args:
            message_parser: MessageParser fixture.
        """
        message_data = {
            "event_id": "evt_cursor_12345",
            "worker_id": "user_xyz",
            "ai_tool": "cursor",
            "timestamp": "2025-01-31T12:00:00+00:00",
            "repo_name": "myorg/myrepo",
            "file_path": "lib/file.js",
            "diff_content": "+const x = 1;",
            "lines_added": 1,
        }

        message = _create_consumer_record(
            value=json.dumps(message_data).encode("utf-8")
        )

        parsed = message_parser.parse(message)

        assert parsed.is_valid is True
        assert parsed.event_id == "evt_cursor_12345"
        assert parsed.ai_tool == "cursor"

    def test_parse_message_missing_event_id(self, message_parser: MessageParser) -> None:
        """Test parsing message with missing event_id generates fallback.

        Args:
            message_parser: MessageParser fixture.
        """
        message_data = {
            "worker_id": "worker_123",
            "ai_tool": "claude-code",
            "timestamp": "2025-01-31T12:00:00Z",
            "repo_name": "group/repo",
            "file_path": "file.py",
            "diff_content": "+line",
        }

        message = _create_consumer_record(
            value=json.dumps(message_data).encode("utf-8")
        )

        parsed = message_parser.parse(message)

        # Should generate fallback event_id from topic/partition/offset
        assert parsed.event_id == "ai-code-events-0-0"
        # Message is still invalid because missing repo_name makes it invalid
        # but event_id should be populated

    def test_parse_message_missing_required_fields(self, message_parser: MessageParser) -> None:
        """Test parsing message with missing required fields.

        Args:
            message_parser: MessageParser fixture.
        """
        message_data = {
            "event_id": "evt_missing",
            "worker_id": "worker_123",
            "ai_tool": "claude-code",
            "timestamp": "2025-01-31T12:00:00Z",
            # Missing: repo_name, file_path, diff_content
        }

        message = _create_consumer_record(
            value=json.dumps(message_data).encode("utf-8")
        )

        parsed = message_parser.parse(message)

        assert parsed.is_valid is False
        assert "Missing required field: repo_name" in parsed.validation_errors
        assert "Missing required field: file_path" in parsed.validation_errors
        assert "Missing required field: diff_content" in parsed.validation_errors

    def test_parse_empty_message(self, message_parser: MessageParser) -> None:
        """Test parsing an empty message.

        Args:
            message_parser: MessageParser fixture.
        """
        message = _create_consumer_record(value=b"")

        parsed = message_parser.parse(message)

        assert parsed.is_valid is False
        assert "Empty message value" in parsed.validation_errors

    def test_parse_invalid_json(self, message_parser: MessageParser) -> None:
        """Test parsing invalid JSON.

        Args:
            message_parser: MessageParser fixture.
        """
        message = _create_consumer_record(value=b"{invalid json")

        parsed = message_parser.parse(message)

        assert parsed.is_valid is False
        # Check that the error message contains "Invalid JSON"
        assert any("Invalid JSON" in err for err in parsed.validation_errors)

    def test_parse_invalid_utf8(self, message_parser: MessageParser) -> None:
        """Test parsing invalid UTF-8.

        Args:
            message_parser: MessageParser fixture.
        """
        message = _create_consumer_record(value=b"\xff\xfe invalid")

        parsed = message_parser.parse(message)

        assert parsed.is_valid is False

    def test_parse_unknown_ai_tool(self, message_parser: MessageParser) -> None:
        """Test parsing message with unknown AI tool.

        Args:
            message_parser: MessageParser fixture.
        """
        message_data = {
            "event_id": "evt_unknown_tool",
            "worker_id": "worker_123",
            "ai_tool": "unknown-ai-tool",
            "timestamp": "2025-01-31T12:00:00Z",
            "repo_name": "group/repo",
            "file_path": "file.py",
            "diff_content": "+line",
        }

        message = _create_consumer_record(
            value=json.dumps(message_data).encode("utf-8")
        )

        parsed = message_parser.parse(message)

        assert parsed.is_valid is False
        assert any("Invalid ai_tool" in err for err in parsed.validation_errors)

    def test_parse_unix_timestamp(self, message_parser: MessageParser) -> None:
        """Test parsing Unix timestamp.

        Args:
            message_parser: MessageParser fixture.
        """
        message_data = {
            "event_id": "evt_unix_ts",
            "worker_id": "worker_123",
            "ai_tool": "claude-code",
            "timestamp": 1706707200,  # 2024-01-31 12:00:00 UTC
            "repo_name": "group/repo",
            "file_path": "file.py",
            "diff_content": "+line",
        }

        message = _create_consumer_record(
            value=json.dumps(message_data).encode("utf-8")
        )

        parsed = message_parser.parse(message)

        assert parsed.is_valid is True
        assert isinstance(parsed.timestamp, datetime)

    def test_parse_alternate_field_names(self, message_parser: MessageParser) -> None:
        """Test parsing with alternate field names.

        Args:
            message_parser: MessageParser fixture.
        """
        message_data = {
            "event_id": "evt_alt",
            "user_id": "user_123",  # Instead of worker_id
            "tool": "claude-code",  # Instead of ai_tool
            "time": "2025-01-31T12:00:00Z",  # Instead of timestamp
            "repository": "group/repo",  # Instead of repo_name
            "path": "file.py",  # Instead of file_path
            "diff": "+line",  # Instead of diff_content
            "added_lines": 1,  # Instead of lines_added
        }

        message = _create_consumer_record(
            value=json.dumps(message_data).encode("utf-8")
        )

        parsed = message_parser.parse(message)

        assert parsed.is_valid is True
        assert parsed.worker_id == "user_123"
        assert parsed.ai_tool == "claude-code"
        assert parsed.repo_name == "group/repo"
        assert parsed.file_path == "file.py"
        assert parsed.diff_content == "+line"
        assert parsed.lines_added == 1

    def test_parser_stats(self, message_parser: MessageParser) -> None:
        """Test parser statistics.

        Args:
            message_parser: MessageParser fixture.
        """
        # Parse valid message
        valid_data = {
            "event_id": "evt1",
            "worker_id": "worker_123",
            "ai_tool": "claude-code",
            "timestamp": "2025-01-31T12:00:00Z",
            "repo_name": "group/repo",
            "file_path": "file.py",
            "diff_content": "+line",
        }
        valid_message = _create_consumer_record(
            value=json.dumps(valid_data).encode("utf-8")
        )
        message_parser.parse(valid_message)

        # Parse invalid message
        invalid_message = _create_consumer_record(value=b"")
        message_parser.parse(invalid_message)

        stats = message_parser.get_stats()
        assert stats["parsed_count"] == 1
        assert stats["error_count"] == 1

    def test_parser_reset_stats(self, message_parser: MessageParser) -> None:
        """Test resetting parser statistics.

        Args:
            message_parser: MessageParser fixture.
        """
        valid_data = {
            "event_id": "evt1",
            "worker_id": "worker_123",
            "ai_tool": "claude-code",
            "timestamp": "2025-01-31T12:00:00Z",
            "repo_name": "group/repo",
            "file_path": "file.py",
            "diff_content": "+line",
        }
        message = _create_consumer_record(
            value=json.dumps(valid_data).encode("utf-8")
        )
        message_parser.parse(message)

        message_parser.reset_stats()

        stats = message_parser.get_stats()
        assert stats["parsed_count"] == 0
        assert stats["error_count"] == 0


# =============================================================================
# CodeMatcher Tests
# =============================================================================


class TestCodeMatcher:
    """Test cases for CodeMatcher."""

    def test_find_repo_by_repo_key(self, code_matcher: CodeMatcher, db_session: Session) -> None:
        """Test finding repo by repo_key.

        Args:
            code_matcher: CodeMatcher fixture.
            db_session: Database session fixture.
        """
        repo = Repo(
            repo_key="mygroup/myproject",
            name="My Project",
            web_url="https://gitlab.example.com/mygroup/myproject",
        )
        db_session.add(repo)
        db_session.commit()

        found = code_matcher.find_repo_by_name(db_session, "mygroup/myproject")

        assert found is not None
        assert found.id == repo.id
        assert found.repo_key == "mygroup/myproject"

    def test_find_repo_by_name(self, code_matcher: CodeMatcher, db_session: Session) -> None:
        """Test finding repo by name field.

        Args:
            code_matcher: CodeMatcher fixture.
            db_session: Database session fixture.
        """
        repo = Repo(
            repo_key="different-key",
            name="searchable-name",
            web_url="https://gitlab.example.com/repo",
        )
        db_session.add(repo)
        db_session.commit()

        found = code_matcher.find_repo_by_name(db_session, "searchable-name")

        assert found is not None
        assert found.id == repo.id

    def test_find_repo_case_insensitive(self, code_matcher: CodeMatcher, db_session: Session) -> None:
        """Test finding repo with case-insensitive match.

        Args:
            code_matcher: CodeMatcher fixture.
            db_session: Database session fixture.
        """
        repo = Repo(
            repo_key="MyGroup/MyProject",
            name="My Project",
            web_url="https://gitlab.example.com/repo",
        )
        db_session.add(repo)
        db_session.commit()

        # Try with lowercase version of the name (not repo_key)
        found = code_matcher.find_repo_by_name(db_session, "my project")

        assert found is not None
        assert found.id == repo.id

    def test_find_repo_not_found(self, code_matcher: CodeMatcher, db_session: Session) -> None:
        """Test finding non-existent repo returns None.

        Args:
            code_matcher: CodeMatcher fixture.
            db_session: Database session fixture.
        """
        found = code_matcher.find_repo_by_name(db_session, "nonexistent/repo")
        assert found is None

    def test_find_repo_empty_name(self, code_matcher: CodeMatcher, db_session: Session) -> None:
        """Test finding repo with empty name returns None.

        Args:
            code_matcher: CodeMatcher fixture.
            db_session: Database session fixture.
        """
        found = code_matcher.find_repo_by_name(db_session, "")
        assert found is None

    def test_find_user_by_worker_id(self, code_matcher: CodeMatcher, db_session: Session) -> None:
        """Test finding user by worker_id.

        Args:
            code_matcher: CodeMatcher fixture.
            db_session: Database session fixture.
        """
        user = User(
            gitlab_user_id=12345,
            username="testuser",
            name="Test User",
            email="test@example.com",
            worker_id="worker_abc123",
        )
        db_session.add(user)
        db_session.commit()

        found = code_matcher.find_user_by_worker_id(db_session, "worker_abc123")

        assert found is not None
        assert found.id == user.id
        assert found.worker_id == "worker_abc123"

    def test_find_user_not_found(self, code_matcher: CodeMatcher, db_session: Session) -> None:
        """Test finding non-existent user returns None.

        Args:
            code_matcher: CodeMatcher fixture.
            db_session: Database session fixture.
        """
        found = code_matcher.find_user_by_worker_id(db_session, "nonexistent_worker")
        assert found is None

    def test_find_user_unknown_worker_id(self, code_matcher: CodeMatcher, db_session: Session) -> None:
        """Test finding user with 'unknown' worker_id returns None.

        Args:
            code_matcher: CodeMatcher fixture.
            db_session: Database session fixture.
        """
        found = code_matcher.find_user_by_worker_id(db_session, "unknown")
        assert found is None

    def test_extract_added_lines_from_diff(self, code_matcher: CodeMatcher) -> None:
        """Test extracting added lines from diff.

        Args:
            code_matcher: CodeMatcher fixture.
        """
        diff_content = """diff --git a/file.py b/file.py
index 123..456 789
--- a/file.py
+++ b/file.py
@@ -1,1 +1,3 @@
 def old_func():
     pass
+    new_line_1
+    new_line_2
"""

        lines = code_matcher.extract_added_lines(diff_content)

        assert len(lines) == 2
        assert "    new_line_1" in lines
        assert "    new_line_2" in lines

    def test_extract_added_lines_skip_headers(self, code_matcher: CodeMatcher) -> None:
        """Test that diff headers are not included.

        Args:
            code_matcher: CodeMatcher fixture.
        """
        diff_content = """+++ b/file.py
--- a/file.py
@@ -1,1 +1,2 @@
+actual content
"""

        lines = code_matcher.extract_added_lines(diff_content)

        assert len(lines) == 1
        assert lines[0] == "actual content"

    def test_extract_added_lines_skip_empty(self, code_matcher: CodeMatcher) -> None:
        """Test that empty lines are skipped.

        Args:
            code_matcher: CodeMatcher fixture.
        """
        diff_content = """+line 1
+
+line 2
+
+line 3
"""

        lines = code_matcher.extract_added_lines(diff_content)

        # Empty lines should be skipped
        assert len(lines) == 3
        assert "line 1" in lines
        assert "line 2" in lines
        assert "line 3" in lines

    def test_extract_added_lines_python_code(self, code_matcher: CodeMatcher) -> None:
        """Test extracting added lines from Python code diff.

        Args:
            code_matcher: CodeMatcher fixture.
        """
        # Define diff content using string concatenation
        diff_content = (
            "@@ -0,0 +1,5 @@\n"
            "+def calculate_metrics(data: list[dict]) -> dict:\n"
            '+    """Calculate metrics from data."""\n'
            "+    total = sum(item.get(\"value\", 0) for item in data)\n"
            "+    return {\"total\": total}\n"
        )

        lines = code_matcher.extract_added_lines(diff_content)

        # Extract only 4 lines (empty lines are skipped)
        assert len(lines) == 4
        assert 'def calculate_metrics(data: list[dict]) -> dict:' in lines
        assert '    """Calculate metrics from data."""' in lines

    def test_normalize_diff_line(self, code_matcher: CodeMatcher) -> None:
        """Test normalizing a diff line.

        Args:
            code_matcher: CodeMatcher fixture.
        """
        # Test with + prefix - removes all whitespace including spaces between tokens
        result = code_matcher.normalize_diff_line("+    def foo():")
        assert result == "deffoo():"

        # Test with - prefix
        assert code_matcher.normalize_diff_line("-    def foo():") == "deffoo():"

        # Test with space prefix
        assert code_matcher.normalize_diff_line("    def foo():") == "deffoo():"

        # Test with extra whitespace - collapses ALL whitespace
        assert code_matcher.normalize_diff_line("+def     foo(   ):") == "deffoo():"

    def test_matcher_stats(self, code_matcher: CodeMatcher) -> None:
        """Test matcher statistics.

        Args:
            code_matcher: CodeMatcher fixture.
        """
        # Call find_matching_commit to increment matches_attempted
        from app.core.models import AICodeRecord

        record = AICodeRecord(
            event_id="evt_stats",
            worker_id="worker_123",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            file_path="file.py",
            diff_content="+line",
        )

        code_matcher.find_matching_commit(None, record)  # type: ignore[arg-type]

        stats = code_matcher.get_stats()
        assert stats["matches_attempted"] == 1
        assert stats["matches_found"] == 0

    def test_matcher_reset_stats(self, code_matcher: CodeMatcher) -> None:
        """Test resetting matcher statistics.

        Args:
            code_matcher: CodeMatcher fixture.
        """
        from app.core.models import AICodeRecord

        record = AICodeRecord(
            event_id="evt_reset",
            worker_id="worker_123",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            file_path="file.py",
            diff_content="+line",
        )

        code_matcher.find_matching_commit(None, record)  # type: ignore[arg-type]
        code_matcher.reset_stats()

        stats = code_matcher.get_stats()
        assert stats["matches_attempted"] == 0
        assert stats["matches_found"] == 0


# =============================================================================
# Storage Tests
# =============================================================================


class TestStorage:
    """Test cases for Storage."""

    def test_store_ai_code_event(
        self, storage: Storage, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test storing a valid AI code event.

        Args:
            storage: Storage fixture.
            db_session: Database session fixture.
            sample_repo: Sample repo fixture.
            sample_user: Sample user fixture.
        """
        parsed = ParsedMessage(
            raw_message=_create_consumer_record(
                value=b'{"event_id": "evt1"}'
            ),
            event_id="evt_test_store",
            worker_id="worker_abc123",
            ai_tool="claude-code",
            timestamp=datetime(2025, 1, 31, 12, 0, 0),
            repo_name="test-group/test-project",
            file_path="src/module.py",
            diff_content="@@ -1,1 +1,2 @@\n+def new_function():\n+    pass",
            lines_added=2,
        )

        record = storage.store_ai_code_event(db_session, parsed)

        assert record is not None
        assert record.event_id == "evt_test_store"
        assert record.worker_id == "worker_abc123"
        assert record.ai_tool == "claude-code"
        assert record.repo_id == sample_repo.id
        assert record.user_id == sample_user.id
        assert record.status == "pending"
        assert record.lines_added_total == 2

        # Verify lines were stored
        lines = (
            db_session.query(AICodeLine)
            .filter_by(record_id=record.id)
            .order_by(AICodeLine.line_number)
            .all()
        )
        assert len(lines) == 2

    def test_store_duplicate_event_id(
        self, storage: Storage, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test that duplicate event_id is skipped.

        Args:
            storage: Storage fixture.
            db_session: Database session fixture.
            sample_repo: Sample repo fixture.
            sample_user: Sample user fixture.
        """
        parsed = ParsedMessage(
            raw_message=_create_consumer_record(
                value=b'{"event_id": "evt_dup"}'
            ),
            event_id="evt_duplicate",
            worker_id="worker_123",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            repo_name="test-group/test-project",
            file_path="file.py",
            diff_content="+line",
        )

        # Store first time
        record1 = storage.store_ai_code_event(db_session, parsed)
        assert record1 is not None

        # Try to store again
        record2 = storage.store_ai_code_event(db_session, parsed)
        assert record2 is None

        # Verify only one record exists
        count = (
            db_session.query(AICodeRecord)
            .filter_by(event_id="evt_duplicate")
            .count()
        )
        assert count == 1

    def test_store_event_missing_repo(
        self, storage: Storage, db_session: Session
    ) -> None:
        """Test storing event when repo is not found.

        Args:
            storage: Storage fixture.
            db_session: Database session fixture.
        """
        parsed = ParsedMessage(
            raw_message=_create_consumer_record(
                value=b'{"event_id": "evt_no_repo"}'
            ),
            event_id="evt_no_repo",
            worker_id="worker_123",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            repo_name="nonexistent/repo",
            file_path="file.py",
            diff_content="+line",
        )

        record = storage.store_ai_code_event(db_session, parsed)

        # Should still create record with NULL repo_id
        assert record is not None
        assert record.repo_id is None

    def test_store_event_missing_user(
        self, storage: Storage, db_session: Session, sample_repo: Repo
    ) -> None:
        """Test storing event when user is not found.

        Args:
            storage: Storage fixture.
            db_session: Database session fixture.
            sample_repo: Sample repo fixture.
        """
        parsed = ParsedMessage(
            raw_message=_create_consumer_record(
                value=b'{"event_id": "evt_no_user"}'
            ),
            event_id="evt_no_user",
            worker_id="nonexistent_worker",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            repo_name="test-group/test-project",
            file_path="file.py",
            diff_content="+line",
        )

        record = storage.store_ai_code_event(db_session, parsed)

        # Should still create record with NULL user_id
        assert record is not None
        assert record.user_id is None

    def test_store_event_no_added_lines(
        self, storage: Storage, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test storing event with no added lines in diff.

        Args:
            storage: Storage fixture.
            db_session: Database session fixture.
            sample_repo: Sample repo fixture.
            sample_user: Sample user fixture.
        """
        parsed = ParsedMessage(
            raw_message=_create_consumer_record(
                value=b'{"event_id": "evt_no_lines"}'
            ),
            event_id="evt_no_lines",
            worker_id="worker_123",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            repo_name="test-group/test-project",
            file_path="file.py",
            diff_content="--- a/file.py\n+++ b/file.py",  # No actual diff
        )

        record = storage.store_ai_code_event(db_session, parsed)

        assert record is not None
        assert record.lines_added_total == 0

    def test_normalize_line_for_storage(self, storage: Storage) -> None:
        """Test line normalization for storage.

        Args:
            storage: Storage fixture.
        """
        # Tab to spaces
        assert storage._normalize_line("\t\tdef foo():") == "        def foo():"

        # Trailing whitespace removal
        assert storage._normalize_line("def foo():   ") == "def foo():"

        # Combined
        assert storage._normalize_line("\tdef bar():\t  ") == "    def bar():"

    def test_update_record_status(
        self, storage: Storage, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test updating record status.

        Args:
            storage: Storage fixture.
            db_session: Database session fixture.
            sample_repo: Sample repo fixture.
            sample_user: Sample user fixture.
        """
        parsed = ParsedMessage(
            raw_message=_create_consumer_record(
                value=b'{"event_id": "evt_status"}'
            ),
            event_id="evt_status_update",
            worker_id="worker_123",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            repo_name="test-group/test-project",
            file_path="file.py",
            diff_content="+line",
        )

        record = storage.store_ai_code_event(db_session, parsed)
        assert record is not None
        assert record.status == "pending"

        # Update to partially_matched
        storage.update_record_status(db_session, record, "partially_matched")
        db_session.commit()

        retrieved = (
            db_session.query(AICodeRecord)
            .filter_by(event_id="evt_status_update")
            .first()
        )
        assert retrieved is not None
        assert retrieved.status == "partially_matched"

        # Update to fully_matched
        storage.update_record_status(db_session, retrieved, "fully_matched")
        db_session.commit()

        retrieved = (
            db_session.query(AICodeRecord)
            .filter_by(event_id="evt_status_update")
            .first()
        )
        assert retrieved is not None
        assert retrieved.status == "fully_matched"

    def test_update_record_status_invalid(self, storage: Storage, db_session: Session) -> None:
        """Test updating record with invalid status raises error.

        Args:
            storage: Storage fixture.
            db_session: Database session fixture.
        """
        record = AICodeRecord(
            event_id="evt_invalid_status",
            worker_id="worker_123",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            file_path="file.py",
            diff_content="+line",
        )
        db_session.add(record)
        db_session.commit()

        with pytest.raises(ValueError, match="Invalid status"):
            storage.update_record_status(db_session, record, "invalid_status")

    def test_storage_stats(self, storage: Storage, db_session: Session) -> None:
        """Test storage statistics.

        Args:
            storage: Storage fixture.
            db_session: Database session fixture.
        """
        # No events stored yet
        stats = storage.get_stats()
        assert stats["records_stored"] == 0
        assert stats["lines_stored"] == 0
        assert stats["errors"] == 0
        assert stats["duplicates_skipped"] == 0

    def test_storage_reset_stats(self, storage: Storage) -> None:
        """Test resetting storage statistics.

        Args:
            storage: Storage fixture.
        """
        # Manually increment some stats
        storage._records_stored = 5
        storage._lines_stored = 10
        storage._errors = 1
        storage._duplicates_skipped = 2

        storage.reset_stats()

        stats = storage.get_stats()
        assert stats["records_stored"] == 0
        assert stats["lines_stored"] == 0
        assert stats["errors"] == 0
        assert stats["duplicates_skipped"] == 0


# =============================================================================
# ConsumerStats Tests
# =============================================================================


class TestConsumerStats:
    """Test cases for ConsumerStats."""

    def test_initial_stats(self) -> None:
        """Test initial statistics values."""
        stats = ConsumerStats()

        assert stats.messages_received == 0
        assert stats.messages_processed == 0
        assert stats.messages_failed == 0
        assert stats.messages_stored == 0
        assert stats.errors == 0

    def test_increment_stats(self) -> None:
        """Test incrementing statistics."""
        stats = ConsumerStats()
        stats.messages_received = 10
        stats.messages_processed = 8
        stats.messages_failed = 2
        stats.messages_stored = 8
        stats.errors = 1

        assert stats.messages_received == 10
        assert stats.messages_processed == 8
        assert stats.messages_failed == 2

    def test_reset_stats(self) -> None:
        """Test resetting statistics."""
        stats = ConsumerStats()
        stats.messages_received = 100
        stats.messages_processed = 90
        stats.messages_failed = 10

        stats.reset()

        assert stats.messages_received == 0
        assert stats.messages_processed == 0
        assert stats.messages_failed == 0

    def test_summary(self) -> None:
        """Test statistics summary string."""
        stats = ConsumerStats()
        stats.messages_received = 100
        stats.messages_processed = 95
        stats.messages_stored = 95
        stats.messages_failed = 5
        stats.errors = 1

        summary = stats.summary()

        assert "100 received" in summary
        assert "95 processed" in summary
        assert "95 stored" in summary
        assert "5 failed" in summary
        assert "1 errors" in summary


# =============================================================================
# AICodeKafkaConsumer Tests
# =============================================================================


class TestAICodeKafkaConsumer:
    """Test cases for AICodeKafkaConsumer."""

    def test_consumer_initialization(
        self, consumer_config: AICodeConsumerConfig
    ) -> None:
        """Test consumer initialization.

        Args:
            consumer_config: Consumer config fixture.
        """
        parser = MessageParser()
        matcher = CodeMatcher()
        storage = Storage()
        session_factory = lambda: None  # type: ignore[assignment]

        consumer = AICodeKafkaConsumer(
            config=consumer_config,
            parser=parser,
            matcher=matcher,
            storage=storage,
            session_factory=session_factory,
        )

        assert consumer.config == consumer_config
        assert consumer.parser == parser
        assert consumer.matcher == matcher
        assert consumer.storage == storage
        assert consumer.consumer is None
        assert consumer._running is False

    def test_consumer_get_stats(
        self,
        consumer_config: AICodeConsumerConfig,
    ) -> None:
        """Test getting consumer statistics.

        Args:
            consumer_config: Consumer config fixture.
        """
        consumer = AICodeKafkaConsumer(
            config=consumer_config,
            parser=MessageParser(),
            matcher=CodeMatcher(),
            storage=Storage(),
            session_factory=lambda: None,  # type: ignore[assignment]
        )

        stats = consumer.get_stats()

        assert stats["messages_received"] == 0
        assert stats["messages_processed"] == 0
        assert stats["messages_failed"] == 0
        assert stats["messages_stored"] == 0
        assert stats["errors"] == 0
        assert stats["running"] is False

    @pytest.mark.asyncio
    async def test_process_single_message_success(
        self,
        consumer_config: AICodeConsumerConfig,
        db_session: Session,
        sample_repo: Repo,
        sample_user: User,
    ) -> None:
        """Test successful processing of a single message.

        Args:
            consumer_config: Consumer config fixture.
            db_session: Database session fixture.
            sample_repo: Sample repo fixture.
            sample_user: Sample user fixture.
        """
        parser = MessageParser()
        matcher = CodeMatcher()
        storage = Storage()

        def session_factory():
            return db_session

        consumer = AICodeKafkaConsumer(
            config=consumer_config,
            parser=parser,
            matcher=matcher,
            storage=storage,
            session_factory=session_factory,
        )

        message_data = {
            "event_id": "evt_single_success",
            "worker_id": "worker_abc123",
            "ai_tool": "claude-code",
            "timestamp": "2025-01-31T12:00:00Z",
            "repo_name": "test-group/test-project",
            "file_path": "src/module.py",
            "diff_content": "+new line",
        }

        message = _create_consumer_record(
            value=json.dumps(message_data).encode("utf-8")
        )

        await consumer._process_single_message(message)

        # Verify record was stored
        record = (
            db_session.query(AICodeRecord)
            .filter_by(event_id="evt_single_success")
            .first()
        )
        assert record is not None
        assert record.worker_id == "worker_abc123"

    @pytest.mark.asyncio
    async def test_process_single_message_invalid(
        self,
        consumer_config: AICodeConsumerConfig,
        db_session: Session,
    ) -> None:
        """Test processing invalid message.

        Args:
            consumer_config: Consumer config fixture.
            db_session: Database session fixture.
        """
        parser = MessageParser()
        matcher = CodeMatcher()
        storage = Storage()

        def session_factory():
            return db_session

        consumer = AICodeKafkaConsumer(
            config=consumer_config,
            parser=parser,
            matcher=matcher,
            storage=storage,
            session_factory=session_factory,
        )

        # Invalid message (missing required fields)
        message_data = {
            "event_id": "evt_invalid",
            "worker_id": "worker_123",
            "ai_tool": "claude-code",
        }

        message = _create_consumer_record(
            value=json.dumps(message_data).encode("utf-8")
        )

        # Should not raise exception, just return early
        await consumer._process_single_message(message)

        # No record should be stored
        count = (
            db_session.query(AICodeRecord)
            .filter_by(event_id="evt_invalid")
            .count()
        )
        assert count == 0

    @pytest.mark.asyncio
    async def test_handle_failed_message(
        self,
        consumer_config: AICodeConsumerConfig,
        tmp_path: Path,
    ) -> None:
        """Test handling failed message saves to file.

        Args:
            consumer_config: Consumer config fixture.
            tmp_path: Temporary path fixture.
        """
        parser = MessageParser()
        matcher = CodeMatcher()
        storage = Storage()

        consumer = AICodeKafkaConsumer(
            config=consumer_config,
            parser=parser,
            matcher=matcher,
            storage=storage,
            session_factory=lambda: None,  # type: ignore[assignment]
        )

        message = _create_consumer_record(
            topic="test-topic",
            partition=1,
            offset=100,
            key=b"test-key",
            value=b'{"data": "test"}',
        )

        error = Exception("Test error")

        await consumer._handle_failed_message(message, error)

        # Verify failed message file was created
        failed_dir = consumer.config.ensure_failed_messages_dir()
        failed_files = list(failed_dir.glob("failed_*.json"))
        assert len(failed_files) == 1

        with open(failed_files[0], "r", encoding="utf-8") as f:
            failed_data = json.load(f)

        assert failed_data["topic"] == "test-topic"
        assert failed_data["partition"] == 1
        assert failed_data["offset"] == 100
        assert failed_data["key"] == "test-key"
        assert failed_data["value"] == '{"data": "test"}'
        assert "Test error" in failed_data["error"]


# =============================================================================
# Integration Tests
# =============================================================================


class TestIntegration:
    """Integration tests for the complete AI Code Consumer flow."""

    def test_end_to_end_valid_message(
        self,
        db_session: Session,
        sample_repo: Repo,
        sample_user: User,
    ) -> None:
        """Test complete flow: Parse -> Match -> Store.

        Args:
            db_session: Database session fixture.
            sample_repo: Sample repo fixture.
            sample_user: Sample user fixture.
        """
        # Setup components
        parser = MessageParser()
        matcher = CodeMatcher()
        storage = Storage()

        # Step 1: Parse message
        message_data = {
            "event_id": "evt_e2e_test",
            "worker_id": "worker_abc123",
            "ai_tool": "claude-code",
            "timestamp": "2025-01-31T12:00:00Z",
            "repo_name": "test-group/test-project",
            "file_path": "src/calculator.py",
            # Define diff content using string concatenation
            "diff_content": (
                "@@ -0,0 +1,6 @@\n"
                "+def calculate_sum(numbers: list[int]) -> int:\n"
                '+    """Calculate sum of numbers."""\n'
                "+    total = 0\n"
                "+    for n in numbers:\n"
                "+        total += n\n"
                "+    return total\n"
            ),
            "lines_added": 6,
        }

        message = _create_consumer_record(
            value=json.dumps(message_data).encode("utf-8")
        )

        parsed = parser.parse(message)
        assert parsed.is_valid is True

        # Step 2: Verify matcher can find repo and user
        found_repo = matcher.find_repo_by_name(db_session, parsed.repo_name)
        assert found_repo is not None
        assert found_repo.id == sample_repo.id

        found_user = matcher.find_user_by_worker_id(db_session, parsed.worker_id)
        assert found_user is not None
        assert found_user.id == sample_user.id

        # Step 3: Store the event
        record = storage.store_ai_code_event(db_session, parsed)
        assert record is not None

        # Step 4: Verify database state
        retrieved_record = (
            db_session.query(AICodeRecord)
            .filter_by(event_id="evt_e2e_test")
            .first()
        )
        assert retrieved_record is not None
        assert retrieved_record.ai_tool == "claude-code"
        assert retrieved_record.status == "pending"
        assert retrieved_record.repo_id == sample_repo.id
        assert retrieved_record.user_id == sample_user.id

        # Step 5: Verify lines were extracted and stored
        lines = (
            db_session.query(AICodeLine)
            .filter_by(record_id=retrieved_record.id)
            .order_by(AICodeLine.line_number)
            .all()
        )
        assert len(lines) == 6
        assert lines[0].line_content == 'def calculate_sum(numbers: list[int]) -> int:'
        assert lines[1].line_content == '    """Calculate sum of numbers."""'

    def test_end_to_end_orphan_message(
        self,
        db_session: Session,
    ) -> None:
        """Test flow when repo and user are not found.

        Args:
            db_session: Database session fixture.
        """
        parser = MessageParser()
        storage = Storage()

        message_data = {
            "event_id": "evt_orphan",
            "worker_id": "unknown_worker",
            "ai_tool": "cursor",
            "timestamp": "2025-01-31T12:00:00Z",
            "repo_name": "unknown/repo",
            "file_path": "unknown/file.py",
            "diff_content": "+orphan code",
        }

        message = _create_consumer_record(
            value=json.dumps(message_data).encode("utf-8")
        )

        parsed = parser.parse(message)
        assert parsed.is_valid is True

        # Should still store record with NULL foreign keys
        record = storage.store_ai_code_event(db_session, parsed)
        assert record is not None
        assert record.repo_id is None
        assert record.user_id is None

    def test_duplicate_detection(
        self,
        db_session: Session,
        sample_repo: Repo,
        sample_user: User,
    ) -> None:
        """Test that duplicate events are detected.

        Args:
            db_session: Database session fixture.
            sample_repo: Sample repo fixture.
            sample_user: Sample user fixture.
        """
        parser = MessageParser()
        storage = Storage()

        message_data = {
            "event_id": "evt_duplicate_test",
            "worker_id": "worker_abc123",
            "ai_tool": "claude-code",
            "timestamp": "2025-01-31T12:00:00Z",
            "repo_name": "test-group/test-project",
            "file_path": "file.py",
            "diff_content": "+line 1",
        }

        message = _create_consumer_record(
            value=json.dumps(message_data).encode("utf-8")
        )

        parsed = parser.parse(message)

        # Store first time
        record1 = storage.store_ai_code_event(db_session, parsed)
        assert record1 is not None

        # Store second time
        record2 = storage.store_ai_code_event(db_session, parsed)
        assert record2 is None

        # Verify only one record in database
        count = (
            db_session.query(AICodeRecord)
            .filter_by(event_id="evt_duplicate_test")
            .count()
        )
        assert count == 1

        # Check stats
        stats = storage.get_stats()
        assert stats["duplicates_skipped"] == 1

    def test_complex_diff_parsing(
        self,
        db_session: Session,
        sample_repo: Repo,
        sample_user: User,
    ) -> None:
        """Test parsing complex diff with mixed additions/deletions.

        Args:
            db_session: Database session fixture.
            sample_repo: Sample repo fixture.
            sample_user: Sample user fixture.
        """
        parser = MessageParser()
        storage = Storage()

        # Complex diff with context
        message_data = {
            "event_id": "evt_complex_diff",
            "worker_id": "worker_abc123",
            "ai_tool": "claude-code",
            "timestamp": "2025-01-31T12:00:00Z",
            "repo_name": "test-group/test-project",
            "file_path": "src/processor.py",
            # Define diff content using string concatenation
            "diff_content": (
                "diff --git a/src/processor.py b/src/processor.py\n"
                "index abc123..def456 100644\n"
                "--- a/src/processor.py\n"
                "+++ b/src/processor.py\n"
                "@@ -10,7 +10,9 @@ class Processor:\n"
                "     def process(self, data: dict) -> dict:\n"
                '         """Process input data."""\n'
                "         result = {}\n"
                "-        old_key = data.get(\"key\")\n"
                "+        # Add new processing logic\n"
                "+        new_key = data.get(\"key\", \"default\")\n"
                "+        transformed = self._transform(new_key)\n"
                "         return result\n"
                "\n"
                "     def _transform(self, value: str) -> str:\n"
                '+        """Transform input value."""\n'
                "+        return value.upper()\n"
            ),
            "lines_added": 5,
        }

        message = _create_consumer_record(
            value=json.dumps(message_data).encode("utf-8")
        )

        parsed = parser.parse(message)
        record = storage.store_ai_code_event(db_session, parsed)

        assert record is not None

        # Verify lines were extracted correctly
        lines = (
            db_session.query(AICodeLine)
            .filter_by(record_id=record.id)
            .order_by(AICodeLine.line_number)
            .all()
        )

        # Should extract only added lines (not context or deleted lines)
        assert len(lines) > 0

        # Check that header lines are not included
        line_contents = [line.line_content for line in lines]
        assert not any("+++" in lc for lc in line_contents)
        assert not any("---" in lc for lc in line_contents)
        assert not any("@@" in lc for lc in line_contents)
