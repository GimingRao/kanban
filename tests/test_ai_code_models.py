"""Unit tests for AI Code Tracking System models.

This module tests the following models:
- AICodeRecord: AI-generated code event records
- AICodeLine: Individual code lines from AI-generated diffs
- User.worker_id: Worker ID field for identifying AI tool users
- CommitStat.ai_generated_lines: AI-generated line count field
"""

from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import Base
from app.core.models import (
    AICodeLine,
    AICodeRecord,
    CommitStat,
    Department,
    Repo,
    User,
)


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
        repo_key="test/repo",
        name="Test Repository",
        web_url="https://example.com/test/repo",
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


class TestAICodeRecord:
    """Test cases for AICodeRecord model."""

    def test_create_ai_code_record(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test creating an AICodeRecord instance.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        record = AICodeRecord(
            event_id="evt_claude_20250130_123456",
            worker_id="worker_abc123",
            ai_tool="claude-code",
            timestamp=datetime(2025, 1, 30, 12, 34, 56),
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            file_path="src/module.py",
            diff_content="@@ -1,1 +1,2 @@\n+def new_function():\n+    pass",
            lines_added_total=2,
            status="pending",
        )
        db_session.add(record)
        db_session.commit()

        retrieved = db_session.query(AICodeRecord).filter_by(event_id="evt_claude_20250130_123456").first()

        assert retrieved is not None
        assert retrieved.event_id == "evt_claude_20250130_123456"
        assert retrieved.worker_id == "worker_abc123"
        assert retrieved.ai_tool == "claude-code"
        assert retrieved.timestamp == datetime(2025, 1, 30, 12, 34, 56)
        assert retrieved.repo_id == sample_repo.id
        assert retrieved.user_id == sample_user.id
        assert retrieved.file_path == "src/module.py"
        assert retrieved.diff_content.startswith("@@ -1,1")
        assert retrieved.lines_added_total == 2
        assert retrieved.status == "pending"

    def test_ai_code_record_default_status(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test that status defaults to 'pending' when not specified.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        record = AICodeRecord(
            event_id="evt_default_status",
            worker_id="worker_xyz",
            ai_tool="cursor",
            timestamp=datetime.utcnow(),
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            file_path="src/file.py",
            diff_content="+new line",
            lines_added_total=1,
        )
        db_session.add(record)
        db_session.commit()

        retrieved = db_session.query(AICodeRecord).filter_by(event_id="evt_default_status").first()
        assert retrieved is not None
        assert retrieved.status == "pending"

    def test_ai_code_record_event_id_unique_constraint(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test that event_id unique constraint is enforced.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        record1 = AICodeRecord(
            event_id="evt_duplicate",
            worker_id="worker_1",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            file_path="file1.py",
            diff_content="+line 1",
            lines_added_total=1,
        )
        db_session.add(record1)
        db_session.commit()

        record2 = AICodeRecord(
            event_id="evt_duplicate",  # Same event_id
            worker_id="worker_2",
            ai_tool="cursor",
            timestamp=datetime.utcnow(),
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            file_path="file2.py",
            diff_content="+line 2",
            lines_added_total=1,
        )
        db_session.add(record2)

        with pytest.raises(IntegrityError):
            db_session.commit()

    def test_ai_code_record_relationship_to_repo(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test AICodeRecord relationship to Repo.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        record = AICodeRecord(
            event_id="evt_repo_rel",
            worker_id="worker_test",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            file_path="src/test.py",
            diff_content="+test code",
            lines_added_total=1,
        )
        db_session.add(record)
        db_session.commit()

        retrieved = db_session.query(AICodeRecord).filter_by(event_id="evt_repo_rel").first()
        assert retrieved is not None
        assert retrieved.repo is not None
        assert retrieved.repo.id == sample_repo.id
        assert retrieved.repo.name == "Test Repository"

    def test_ai_code_record_relationship_to_user(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test AICodeRecord relationship to User.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        record = AICodeRecord(
            event_id="evt_user_rel",
            worker_id="worker_test",
            ai_tool="cursor",
            timestamp=datetime.utcnow(),
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            file_path="src/user.py",
            diff_content="+user code",
            lines_added_total=1,
        )
        db_session.add(record)
        db_session.commit()

        retrieved = db_session.query(AICodeRecord).filter_by(event_id="evt_user_rel").first()
        assert retrieved is not None
        assert retrieved.user is not None
        assert retrieved.user.id == sample_user.id
        assert retrieved.user.username == "testuser"

    def test_ai_code_record_one_to_many_lines(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test AICodeRecord one-to-many relationship to AICodeLine.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        record = AICodeRecord(
            event_id="evt_lines_test",
            worker_id="worker_lines",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            file_path="src/lines.py",
            diff_content="+line 1\n+line 2\n+line 3",
            lines_added_total=3,
        )
        db_session.add(record)
        db_session.commit()

        line1 = AICodeLine(
            record_id=record.id,
            line_number=1,
            line_content="def new_function():",
            line_content_normalized="def new_function():",
        )
        line2 = AICodeLine(
            record_id=record.id,
            line_number=2,
            line_content="    pass",
            line_content_normalized="pass",
        )
        line3 = AICodeLine(
            record_id=record.id,
            line_number=3,
            line_content="    return",
            line_content_normalized="return",
        )
        db_session.add_all([line1, line2, line3])
        db_session.commit()

        retrieved = db_session.query(AICodeRecord).filter_by(event_id="evt_lines_test").first()
        assert retrieved is not None
        assert len(retrieved.lines) == 3
        assert retrieved.lines[0].line_content == "def new_function():"
        assert retrieved.lines[1].line_content == "    pass"
        assert retrieved.lines[2].line_content == "    return"

    def test_ai_code_record_nullable_fields(
        self, db_session: Session
    ) -> None:
        """Test that repo_id and user_id can be NULL.

        Args:
            db_session: Test database session.
        """
        record = AICodeRecord(
            event_id="evt_nullable",
            worker_id="worker_null",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            repo_id=None,
            user_id=None,
            file_path="unknown/repo.py",
            diff_content="+orphan code",
            lines_added_total=1,
        )
        db_session.add(record)
        db_session.commit()

        retrieved = db_session.query(AICodeRecord).filter_by(event_id="evt_nullable").first()
        assert retrieved is not None
        assert retrieved.repo_id is None
        assert retrieved.user_id is None


class TestAICodeLine:
    """Test cases for AICodeLine model."""

    def test_create_ai_code_line(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test creating an AICodeLine instance.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        record = AICodeRecord(
            event_id="evt_line_parent",
            worker_id="worker_parent",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            file_path="src/line_test.py",
            diff_content="+test line",
            lines_added_total=1,
        )
        db_session.add(record)
        db_session.commit()

        line = AICodeLine(
            record_id=record.id,
            line_number=1,
            line_content="    def example():",
            line_content_normalized="def example():",
        )
        db_session.add(line)
        db_session.commit()

        retrieved = db_session.query(AICodeLine).filter_by(record_id=record.id).first()
        assert retrieved is not None
        assert retrieved.record_id == record.id
        assert retrieved.line_number == 1
        assert retrieved.line_content == "    def example():"
        assert retrieved.line_content_normalized == "def example():"

    def test_ai_code_line_relationship_to_record(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test AICodeLine relationship to AICodeRecord.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        record = AICodeRecord(
            event_id="evt_line_rel",
            worker_id="worker_rel",
            ai_tool="cursor",
            timestamp=datetime.utcnow(),
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            file_path="src/relationship.py",
            diff_content="+relationship test",
            lines_added_total=1,
        )
        db_session.add(record)
        db_session.commit()

        line = AICodeLine(
            record_id=record.id,
            line_number=1,
            line_content="const x = 1;",
            line_content_normalized="const x = 1;",
        )
        db_session.add(line)
        db_session.commit()

        retrieved = db_session.query(AICodeLine).first()
        assert retrieved is not None
        assert retrieved.record is not None
        assert retrieved.record.event_id == "evt_line_rel"
        assert retrieved.record.ai_tool == "cursor"

    def test_ai_code_line_cascade_delete(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test that deleting AICodeRecord cascades to AICodeLine.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        record = AICodeRecord(
            event_id="evt_cascade",
            worker_id="worker_cascade",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            file_path="src/cascade.py",
            diff_content="+cascade test",
            lines_added_total=1,
        )
        db_session.add(record)
        db_session.commit()

        line = AICodeLine(
            record_id=record.id,
            line_number=1,
            line_content="line to delete",
            line_content_normalized="line to delete",
        )
        db_session.add(line)
        db_session.commit()

        line_id = line.id
        db_session.delete(record)
        db_session.commit()

        retrieved = db_session.query(AICodeLine).filter_by(id=line_id).first()
        assert retrieved is None

    def test_ai_code_line_multiple_lines_per_record(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test that multiple lines can be added to a single record.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        record = AICodeRecord(
            event_id="evt_multi_lines",
            worker_id="worker_multi",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            file_path="src/multi.py",
            diff_content="+multi\n+line\n+test",
            lines_added_total=3,
        )
        db_session.add(record)
        db_session.commit()

        lines = [
            AICodeLine(
                record_id=record.id,
                line_number=i,
                line_content=f"line {i}",
                line_content_normalized=f"line {i}",
            )
            for i in range(1, 4)
        ]
        db_session.add_all(lines)
        db_session.commit()

        retrieved_lines = (
            db_session.query(AICodeLine)
            .filter_by(record_id=record.id)
            .order_by(AICodeLine.line_number)
            .all()
        )
        assert len(retrieved_lines) == 3
        assert [line.line_number for line in retrieved_lines] == [1, 2, 3]


class TestUserWorkerId:
    """Test cases for User.worker_id field."""

    def test_user_worker_id_can_be_null(self, db_session: Session) -> None:
        """Test that worker_id can be NULL.

        Args:
            db_session: Test database session.
        """
        user = User(
            gitlab_user_id=10001,
            username="noworker",
            name="No Worker User",
            email="noworker@example.com",
            worker_id=None,
        )
        db_session.add(user)
        db_session.commit()

        retrieved = db_session.query(User).filter_by(username="noworker").first()
        assert retrieved is not None
        assert retrieved.worker_id is None  # type: ignore[comparison-overlap]

    def test_user_worker_id_unique_constraint(self, db_session: Session) -> None:
        """Test that worker_id unique constraint is enforced.

        Args:
            db_session: Test database session.
        """
        user1 = User(
            gitlab_user_id=20001,
            username="user1",
            name="User One",
            email="user1@example.com",
            worker_id="worker_shared",
        )
        db_session.add(user1)
        db_session.commit()

        user2 = User(
            gitlab_user_id=20002,
            username="user2",
            name="User Two",
            email="user2@example.com",
            worker_id="worker_shared",  # Same worker_id
        )
        db_session.add(user2)

        with pytest.raises(IntegrityError):
            db_session.commit()

    def test_user_create_with_worker_id(self, db_session: Session) -> None:
        """Test creating a user with worker_id set.

        Args:
            db_session: Test database session.
        """
        user = User(
            gitlab_user_id=30001,
            username="withworker",
            name="With Worker User",
            email="withworker@example.com",
            worker_id="worker_abc123",
        )
        db_session.add(user)
        db_session.commit()

        retrieved = db_session.query(User).filter_by(username="withworker").first()
        assert retrieved is not None
        assert retrieved.worker_id == "worker_abc123"

    def test_user_update_worker_id(self, db_session: Session) -> None:
        """Test updating a user's worker_id.

        Args:
            db_session: Test database session.
        """
        user = User(
            gitlab_user_id=40001,
            username="updatable",
            name="Updatable User",
            email="updatable@example.com",
            worker_id="worker_old",
        )
        db_session.add(user)
        db_session.commit()

        retrieved = db_session.query(User).filter_by(username="updatable").first()
        assert retrieved is not None
        retrieved.worker_id = "worker_new"  # type: ignore[assignment]
        db_session.commit()

        updated = db_session.query(User).filter_by(username="updatable").first()
        assert updated is not None
        assert updated.worker_id == "worker_new"  # type: ignore[comparison-overlap]

    def test_user_worker_id_multiple_nulls_allowed(self, db_session: Session) -> None:
        """Test that multiple users can have NULL worker_id.

        Args:
            db_session: Test database session.
        """
        user1 = User(
            gitlab_user_id=50001,
            username="null1",
            name="Null User 1",
            email="null1@example.com",
            worker_id=None,
        )
        user2 = User(
            gitlab_user_id=50002,
            username="null2",
            name="Null User 2",
            email="null2@example.com",
            worker_id=None,
        )
        db_session.add_all([user1, user2])
        db_session.commit()

        assert db_session.query(User).filter_by(worker_id=None).count() == 2

    def test_user_ai_code_records_relationship(
        self, db_session: Session, sample_repo: Repo
    ) -> None:
        """Test User relationship to AICodeRecord through worker_id.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
        """
        user = User(
            gitlab_user_id=60001,
            username="airecuser",
            name="AI Record User",
            email="airec@example.com",
            worker_id="worker_ai_rec",
        )
        db_session.add(user)
        db_session.commit()

        record = AICodeRecord(
            event_id="evt_user_ai_rec",
            worker_id="worker_ai_rec",
            ai_tool="claude-code",
            timestamp=datetime.utcnow(),
            repo_id=sample_repo.id,
            user_id=user.id,
            file_path="src/ai_rec.py",
            diff_content="+ai rec test",
            lines_added_total=1,
        )
        db_session.add(record)
        db_session.commit()

        retrieved = db_session.query(User).filter_by(username="airecuser").first()
        assert retrieved is not None
        assert len(retrieved.ai_code_records) == 1
        assert retrieved.ai_code_records[0].event_id == "evt_user_ai_rec"


class TestCommitStatAIGeneratedLines:
    """Test cases for CommitStat.ai_generated_lines field."""

    def test_commit_stat_ai_generated_lines_default(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test that ai_generated_lines defaults to 0.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        commit_stat = CommitStat(
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            commit_sha="abc123def456",
            committed_at=datetime.utcnow(),
            additions=10,
            deletions=5,
            files_changed=2,
        )
        db_session.add(commit_stat)
        db_session.commit()

        retrieved = db_session.query(CommitStat).filter_by(commit_sha="abc123def456").first()
        assert retrieved is not None
        assert retrieved.ai_generated_lines == 0  # type: ignore[comparison-overlap]

    def test_commit_stat_create_with_ai_generated_lines(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test creating CommitStat with ai_generated_lines set.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        commit_stat = CommitStat(
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            commit_sha="def789ghi012",
            committed_at=datetime.utcnow(),
            additions=20,
            deletions=10,
            files_changed=3,
            ai_generated_lines=15,
        )
        db_session.add(commit_stat)
        db_session.commit()

        retrieved = db_session.query(CommitStat).filter_by(commit_sha="def789ghi012").first()
        assert retrieved is not None
        assert retrieved.ai_generated_lines == 15  # type: ignore[comparison-overlap]

    def test_commit_stat_update_ai_generated_lines(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test updating ai_generated_lines field.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        commit_stat = CommitStat(
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            commit_sha="ghi345jkl678",
            committed_at=datetime.utcnow(),
            additions=5,
            deletions=2,
            files_changed=1,
            ai_generated_lines=0,
        )
        db_session.add(commit_stat)
        db_session.commit()

        retrieved = db_session.query(CommitStat).filter_by(commit_sha="ghi345jkl678").first()
        assert retrieved is not None
        retrieved.ai_generated_lines = 7  # type: ignore[assignment]
        db_session.commit()

        updated = db_session.query(CommitStat).filter_by(commit_sha="ghi345jkl678").first()
        assert updated is not None
        assert updated.ai_generated_lines == 7  # type: ignore[comparison-overlap]

    def test_commit_stat_ai_lines_less_than_additions(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test scenario where AI lines are less than total additions.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        commit_stat = CommitStat(
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            commit_sha="mno901pqr234",
            committed_at=datetime.utcnow(),
            additions=100,
            deletions=50,
            files_changed=5,
            ai_generated_lines=35,
        )
        db_session.add(commit_stat)
        db_session.commit()

        retrieved = db_session.query(CommitStat).filter_by(commit_sha="mno901pqr234").first()
        assert retrieved is not None
        assert retrieved.additions == 100
        assert retrieved.ai_generated_lines == 35  # type: ignore[comparison-overlap]
        assert retrieved.ai_generated_lines < retrieved.additions  # type: ignore[operator]

    def test_commit_stat_ai_lines_equal_additions(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test scenario where all additions are AI-generated.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        commit_stat = CommitStat(
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            commit_sha="stu567vwx890",
            committed_at=datetime.utcnow(),
            additions=25,
            deletions=0,
            files_changed=1,
            ai_generated_lines=25,
        )
        db_session.add(commit_stat)
        db_session.commit()

        retrieved = db_session.query(CommitStat).filter_by(commit_sha="stu567vwx890").first()
        assert retrieved is not None
        assert retrieved.additions == 25
        assert retrieved.ai_generated_lines == 25  # type: ignore[comparison-overlap]

    def test_commit_stat_relationship_to_repo_and_user(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test CommitStat relationships with ai_generated_lines.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        commit_stat = CommitStat(
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            commit_sha="yzab123cd456",
            committed_at=datetime.utcnow(),
            additions=10,
            deletions=5,
            files_changed=2,
            ai_generated_lines=8,
        )
        db_session.add(commit_stat)
        db_session.commit()

        retrieved = db_session.query(CommitStat).filter_by(commit_sha="yzab123cd456").first()
        assert retrieved is not None
        assert retrieved.repo is not None
        assert retrieved.repo.id == sample_repo.id
        assert retrieved.user is not None
        assert retrieved.user.id == sample_user.id
        assert retrieved.ai_generated_lines == 8  # type: ignore[comparison-overlap]


class TestIntegratedScenarios:
    """Integration test scenarios for AI Code Tracking System."""

    def test_full_ai_code_workflow(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test complete workflow: User -> AI Event -> Lines -> Commit Stat update.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        # User with worker_id creates AI code event
        sample_user.worker_id = "claudeworker123"  # type: ignore[assignment]
        db_session.commit()

        # AI code event is recorded
        ai_record = AICodeRecord(
            event_id="evt_workflow_test",
            worker_id="claudeworker123",
            ai_tool="claude-code",
            timestamp=datetime(2025, 1, 30, 14, 30, 0),
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            file_path="src/workflow.py",
            diff_content="@@ -0,0 +1,5 @@\n+class Workflow:\n+    def run(self):\n+        pass\n+    def stop(self):\n+        pass",
            lines_added_total=5,
            status="pending",
        )
        db_session.add(ai_record)
        db_session.commit()

        # Individual lines are stored
        lines = [
            AICodeLine(
                record_id=ai_record.id,
                line_number=1,
                line_content="class Workflow:",
                line_content_normalized="class Workflow:",
            ),
            AICodeLine(
                record_id=ai_record.id,
                line_number=2,
                line_content="    def run(self):",
                line_content_normalized="def run(self):",
            ),
            AICodeLine(
                record_id=ai_record.id,
                line_number=3,
                line_content="        pass",
                line_content_normalized="pass",
            ),
            AICodeLine(
                record_id=ai_record.id,
                line_number=4,
                line_content="    def stop(self):",
                line_content_normalized="def stop(self):",
            ),
            AICodeLine(
                record_id=ai_record.id,
                line_number=5,
                line_content="        pass",
                line_content_normalized="pass",
            ),
        ]
        db_session.add_all(lines)
        db_session.commit()

        # Commit stat is created/updated with AI line count
        commit_stat = CommitStat(
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            commit_sha="workflowcommit123",
            committed_at=datetime(2025, 1, 30, 14, 35, 0),
            additions=5,
            deletions=0,
            files_changed=1,
            ai_generated_lines=5,
        )
        db_session.add(commit_stat)
        db_session.commit()

        # Verify the complete workflow
        user = db_session.query(User).filter_by(username="testuser").first()
        assert user is not None
        assert user.worker_id == "claudeworker123"  # type: ignore[comparison-overlap]
        assert len(user.ai_code_records) == 1
        assert user.ai_code_records[0].event_id == "evt_workflow_test"
        assert user.ai_code_records[0].ai_tool == "claude-code"
        assert len(user.ai_code_records[0].lines) == 5

        repo_retrieved = db_session.query(Repo).filter_by(repo_key="test/repo").first()
        assert repo_retrieved is not None
        assert len(repo_retrieved.ai_code_records) == 1
        assert len(repo_retrieved.commit_stats) == 1
        assert repo_retrieved.commit_stats[0].ai_generated_lines == 5  # type: ignore[comparison-overlap]

    def test_multiple_ai_events_same_worker(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test multiple AI events from the same worker.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        sample_user.worker_id = "prolific_worker"  # type: ignore[assignment]
        db_session.commit()

        events = []
        for i in range(3):
            event = AICodeRecord(
                event_id=f"evt_multi_{i}",
                worker_id="prolific_worker",
                ai_tool="claude-code",
                timestamp=datetime(2025, 1, 30, 10 + i, 0, 0),
                repo_id=sample_repo.id,
                user_id=sample_user.id,
                file_path=f"src/file{i}.py",
                diff_content=f"+line {i}",
                lines_added_total=1,
                status="pending",
            )
            events.append(event)

        db_session.add_all(events)
        db_session.commit()

        retrieved = (
            db_session.query(AICodeRecord)
            .filter_by(worker_id="prolific_worker")
            .order_by(AICodeRecord.timestamp)
            .all()
        )
        assert len(retrieved) == 3
        assert [evt.event_id for evt in retrieved] == ["evt_multi_0", "evt_multi_1", "evt_multi_2"]

    def test_ai_code_status_transitions(
        self, db_session: Session, sample_repo: Repo, sample_user: User
    ) -> None:
        """Test AI code record status transitions.

        Args:
            db_session: Test database session.
            sample_repo: Sample repository fixture.
            sample_user: Sample user fixture.
        """
        record = AICodeRecord(
            event_id="evt_status_trans",
            worker_id="status_worker",
            ai_tool="cursor",
            timestamp=datetime.utcnow(),
            repo_id=sample_repo.id,
            user_id=sample_user.id,
            file_path="src/status.py",
            diff_content="+status test",
            lines_added_total=1,
            status="pending",
        )
        db_session.add(record)
        db_session.commit()

        # Transition to partially_matched
        retrieved = db_session.query(AICodeRecord).filter_by(event_id="evt_status_trans").first()
        assert retrieved is not None
        retrieved.status = "partially_matched"  # type: ignore[assignment]
        db_session.commit()

        assert retrieved.status == "partially_matched"

        # Transition to fully_matched
        retrieved.status = "fully_matched"  # type: ignore[assignment]
        db_session.commit()

        assert retrieved.status == "fully_matched"
