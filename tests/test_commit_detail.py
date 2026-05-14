"""Tests for commit detail API endpoint."""

from __future__ import annotations

import json
from datetime import datetime

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.api.dependencies import get_current_active_user, get_db_session
from app.core.db import Base
from app.core.models import CommitFileDiff, CommitStat, Repo, User

TEST_DATABASE_URL = "sqlite:///./test_commit_detail.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _make_user(**kwargs) -> User:
    defaults = {
        "git_name": "testuser",
        "name": "Test User",
        "status": "active",
        "is_admin": False,
    }
    defaults.update(kwargs)
    return User(**defaults)


@pytest.fixture
def db_session() -> Session:
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def _build_client(db_session: Session, current_user: User) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_current_active_user] = lambda: current_user
    return TestClient(app)


def _seed_commit_detail_data(db_session: Session) -> dict:
    repo = Repo(
        repo_key="test/repo", name="test/repo",
        web_url="https://example.com/test/repo", project_name="Test Project",
    )
    owner = _make_user(git_name="owner", name="Owner", id=None)
    other = _make_user(git_name="other", name="Other", id=None)
    admin = _make_user(git_name="admin", name="Admin", is_admin=True, id=None)
    db_session.add_all([repo, owner, other, admin])
    db_session.flush()

    commit_with_diff = CommitStat(
        repo_id=repo.id, user_id=owner.id,
        commit_url="https://example.com/test/repo/-/commit/abc",
        patch_fingerprint="fp-with-diff",
        committed_at=datetime(2026, 5, 10, 10, 0, 0),
        additions=20, files_changed=2,
        message="feat: with diff", ai_generated_lines=8,
    )
    commit_without_diff = CommitStat(
        repo_id=repo.id, user_id=owner.id,
        commit_url="https://example.com/test/repo/-/commit/def",
        patch_fingerprint="fp-without-diff",
        committed_at=datetime(2026, 4, 1, 10, 0, 0),
        additions=10, files_changed=1,
        message="feat: without diff", ai_generated_lines=3,
    )
    commit_deleted = CommitStat(
        repo_id=repo.id, user_id=owner.id,
        commit_url="https://example.com/test/repo/-/commit/del",
        patch_fingerprint="fp-deleted",
        committed_at=datetime(2026, 5, 1, 10, 0, 0),
        additions=5, files_changed=1,
        message="deleted commit",
        is_deleted=True, deleted_at=datetime(2026, 5, 2, 10, 0, 0),
    )
    db_session.add_all([commit_with_diff, commit_without_diff, commit_deleted])
    db_session.flush()

    file_diff = CommitFileDiff(
        commit_id=commit_with_diff.id,
        file_path="app/main.py",
        added_lines_json=json.dumps([
            {"position": 1, "content": "def foo():"},
            {"position": 2, "content": "    return 1"},
        ], ensure_ascii=False),
        ai_line_positions_json=json.dumps([2], ensure_ascii=False),
        added_line_count=2,
        ai_line_count=1,
    )
    db_session.add(file_diff)
    db_session.commit()

    return {
        "repo_id": repo.id,
        "owner_id": owner.id,
        "other_id": other.id,
        "admin_id": admin.id,
        "commit_with_diff_id": commit_with_diff.id,
        "commit_without_diff_id": commit_without_diff.id,
        "commit_deleted_id": commit_deleted.id,
        "owner": owner,
        "other": other,
        "admin": admin,
    }


class TestCommitDetailPermissions:
    """Tests for commit detail access control."""

    def test_admin_can_view_any_commit(self, db_session: Session) -> None:
        seeded = _seed_commit_detail_data(db_session)
        client = _build_client(db_session, seeded["admin"])

        response = client.get(f"/api/v1/commits/{seeded['commit_with_diff_id']}/detail")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == seeded["commit_with_diff_id"]
        assert data["has_file_diff_detail"] is True

    def test_owner_can_view_own_commit(self, db_session: Session) -> None:
        seeded = _seed_commit_detail_data(db_session)
        client = _build_client(db_session, seeded["owner"])

        response = client.get(f"/api/v1/commits/{seeded['commit_with_diff_id']}/detail")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == seeded["commit_with_diff_id"]

    def test_non_owner_non_admin_gets_403(self, db_session: Session) -> None:
        seeded = _seed_commit_detail_data(db_session)
        client = _build_client(db_session, seeded["other"])

        response = client.get(f"/api/v1/commits/{seeded['commit_with_diff_id']}/detail")

        assert response.status_code == 403
        assert response.json()["detail"] == "Forbidden"

    def test_commit_not_found_returns_404(self, db_session: Session) -> None:
        seeded = _seed_commit_detail_data(db_session)
        client = _build_client(db_session, seeded["admin"])

        response = client.get("/api/v1/commits/99999/detail")

        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_deleted_commit_returns_404(self, db_session: Session) -> None:
        seeded = _seed_commit_detail_data(db_session)
        client = _build_client(db_session, seeded["admin"])

        response = client.get(f"/api/v1/commits/{seeded['commit_deleted_id']}/detail")

        assert response.status_code == 404


class TestCommitDetailData:
    """Tests for commit detail response data."""

    def test_commit_with_file_diffs_returns_files_and_ai_tags(self, db_session: Session) -> None:
        seeded = _seed_commit_detail_data(db_session)
        client = _build_client(db_session, seeded["owner"])

        response = client.get(f"/api/v1/commits/{seeded['commit_with_diff_id']}/detail")

        assert response.status_code == 200
        data = response.json()
        assert data["has_file_diff_detail"] is True
        assert len(data["files"]) == 1
        f = data["files"][0]
        assert f["file_path"] == "app/main.py"
        assert f["file_name"] == "main.py"
        assert f["added_line_count"] == 2
        assert f["ai_line_count"] == 1
        assert len(f["added_lines"]) == 2
        assert f["added_lines"][0]["is_ai_generated"] is False
        assert f["added_lines"][1]["is_ai_generated"] is True

    def test_commit_without_file_diffs_shows_unavailable(self, db_session: Session) -> None:
        seeded = _seed_commit_detail_data(db_session)
        client = _build_client(db_session, seeded["owner"])

        response = client.get(f"/api/v1/commits/{seeded['commit_without_diff_id']}/detail")

        assert response.status_code == 200
        data = response.json()
        assert data["has_file_diff_detail"] is False
        assert data["detail_unavailable_reason"] is not None
        assert len(data["files"]) == 0

    def test_commit_has_repo_and_basic_info(self, db_session: Session) -> None:
        seeded = _seed_commit_detail_data(db_session)
        client = _build_client(db_session, seeded["owner"])

        response = client.get(f"/api/v1/commits/{seeded['commit_with_diff_id']}/detail")

        assert response.status_code == 200
        data = response.json()
        assert data["repo"]["name"] == "test/repo"
        assert data["repo"]["project_name"] == "Test Project"
        assert data["additions"] == 20
        assert data["ai_generated_lines"] == 8
        assert data["human_lines"] == 12
        assert data["ai_ratio"] == 0.4


class TestCleanup:
    """Tests for CommitFileDiff cleanup."""

    def test_cleanup_only_deletes_expired_diffs(self, db_session: Session) -> None:
        from datetime import timedelta
        from app.domain.commit_file_diffs.service import cleanup_expired_commit_file_diffs

        seeded = _seed_commit_detail_data(db_session)

        # Verify the seeded diff exists
        count_before = db_session.query(CommitFileDiff).count()
        assert count_before >= 1

        # Cleanup with 30-day retention — should keep the recent diff
        deleted = cleanup_expired_commit_file_diffs(db_session, retention_days=30)
        assert deleted == 0

        # Cleanup with 0-day retention — should delete all
        deleted = cleanup_expired_commit_file_diffs(db_session, retention_days=0)
        assert deleted >= 1

        # CommitStat should still exist
        commit = db_session.get(CommitStat, seeded["commit_with_diff_id"])
        assert commit is not None
        assert commit.is_deleted is False
