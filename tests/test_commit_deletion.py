"""Tests for commit deletion API."""

from __future__ import annotations

import json
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import CommitDeletionLog, CommitStat, DailyStat, Repo, User

TEST_DATABASE_URL = "sqlite:///./test_commit_deletion.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture
def db_session() -> Session:
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(db_session: Session) -> TestClient:
    from app.api.dependencies import get_db_session

    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    return TestClient(app)


def _seed_admin(db_session: Session) -> User:
    user = User(
        git_name="admin",
        name="Admin User",
        email="admin@test.com",
        worker_id="001",
        is_admin=True,
        status="active",
    )
    db_session.add(user)
    db_session.commit()
    return user


def _seed_regular_user(db_session: Session) -> User:
    user = User(
        git_name="regular",
        name="Regular User",
        email="regular@test.com",
        worker_id="002",
        is_admin=False,
        status="active",
    )
    db_session.add(user)
    db_session.commit()
    return user


def _seed_repo(db_session: Session) -> Repo:
    repo = Repo(
        repo_key="test-repo",
        name="Test Repo",
        web_url="https://example.com/repo",
        project_name="test-project",
    )
    db_session.add(repo)
    db_session.commit()
    return repo


def _seed_commits(
    db_session: Session,
    repo: Repo,
    user: User,
    count: int = 5,
    prefix: str = "commit",
) -> list[CommitStat]:
    commits = []
    for i in range(count):
        c = CommitStat(
            repo_id=repo.id,
            user_id=user.id,
            commit_url=f"https://example.com/commit/{prefix}-{i}",
            patch_fingerprint=f"fp-{prefix}-{i}",
            committed_at=datetime(2026, 1, i + 1, 10, 0, 0),
            additions=10 + i,
            files_changed=1,
            message=f"commit {prefix}-{i}",
            ai_generated_lines=2 + i,
        )
        db_session.add(c)
        commits.append(c)
    db_session.commit()
    return commits


def _login_as(client: TestClient, user: User) -> None:
    """Simulate login by overriding the current_user dependency."""
    from app.api.dependencies import get_current_user

    client.app.dependency_overrides[get_current_user] = lambda: user


# ── Permission tests ──────────────────────────────────────────


def test_delete_requires_admin(client: TestClient, db_session: Session):
    regular = _seed_regular_user(db_session)
    _login_as(client, regular)

    resp = client.post(
        "/commits/delete",
        json={"commit_ids": [1], "reason": "test"},
    )
    assert resp.status_code == 403


def test_deletion_logs_require_admin(client: TestClient, db_session: Session):
    regular = _seed_regular_user(db_session)
    _login_as(client, regular)

    resp = client.get("/commits/deletion-logs")
    assert resp.status_code == 403


# ── Batch delete tests ────────────────────────────────────────


def test_delete_single_commit(client: TestClient, db_session: Session):
    admin = _seed_admin(db_session)
    repo = _seed_repo(db_session)
    commits = _seed_commits(db_session, repo, admin, count=3)
    _login_as(client, admin)

    resp = client.post(
        "/commits/delete",
        json={"commit_ids": [commits[0].id], "reason": "test single delete"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["deleted_count"] == 1
    assert data["already_deleted"] == 0
    assert data["not_found"] == 0

    # Verify soft-delete in DB
    db_session.expire_all()
    c = db_session.get(CommitStat, commits[0].id)
    assert c.is_deleted is True
    assert c.deleted_at is not None

    # Others not affected
    c2 = db_session.get(CommitStat, commits[1].id)
    assert c2.is_deleted is False


def test_delete_multiple_commits(client: TestClient, db_session: Session):
    admin = _seed_admin(db_session)
    repo = _seed_repo(db_session)
    commits = _seed_commits(db_session, repo, admin, count=5)
    _login_as(client, admin)

    resp = client.post(
        "/commits/delete",
        json={
            "commit_ids": [c.id for c in commits[:3]],
            "reason": "batch delete",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["deleted_count"] == 3

    # Verify deletion log created
    log = db_session.execute(
        select(CommitDeletionLog).where(
            CommitDeletionLog.submission_id == data["submission_id"]
        )
    ).scalar_one_or_none()
    assert log is not None
    assert log.admin_user_id == admin.id
    assert log.reason == "batch delete"
    assert json.loads(log.commit_ids_json) == [c.id for c in commits[:3]]


def test_delete_partial_failure(client: TestClient, db_session: Session):
    admin = _seed_admin(db_session)
    repo = _seed_repo(db_session)
    commits = _seed_commits(db_session, repo, admin, count=3)
    _login_as(client, admin)

    # Delete commit[0] first
    client.post(
        "/commits/delete",
        json={"commit_ids": [commits[0].id], "reason": "first"},
    )

    # Now batch: already_deleted + not_found + valid
    resp = client.post(
        "/commits/delete",
        json={
            "commit_ids": [commits[0].id, 99999, commits[1].id],
            "reason": "partial",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["deleted_count"] == 1  # commits[1]
    assert data["already_deleted"] == 1  # commits[0]
    assert data["not_found"] == 1  # 99999
    assert data["failed_count"] == 1  # the not_found error


def test_delete_duplicate_ids(client: TestClient, db_session: Session):
    admin = _seed_admin(db_session)
    repo = _seed_repo(db_session)
    commits = _seed_commits(db_session, repo, admin, count=3)
    _login_as(client, admin)

    resp = client.post(
        "/commits/delete",
        json={
            "commit_ids": [commits[0].id, commits[0].id],
            "reason": "duplicate ids",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["deleted_count"] == 1  # deduped


# ── Reason validation tests ───────────────────────────────────


def test_delete_reason_required(client: TestClient, db_session: Session):
    admin = _seed_admin(db_session)
    repo = _seed_repo(db_session)
    commits = _seed_commits(db_session, repo, admin, count=1)
    _login_as(client, admin)

    resp = client.post(
        "/commits/delete",
        json={"commit_ids": [commits[0].id], "reason": ""},
    )
    assert resp.status_code == 400

    resp = client.post(
        "/commits/delete",
        json={"commit_ids": [commits[0].id], "reason": "   "},
    )
    assert resp.status_code == 400


def test_delete_reason_too_long(client: TestClient, db_session: Session):
    admin = _seed_admin(db_session)
    repo = _seed_repo(db_session)
    commits = _seed_commits(db_session, repo, admin, count=1)
    _login_as(client, admin)

    resp = client.post(
        "/commits/delete",
        json={"commit_ids": [commits[0].id], "reason": "x" * 1001},
    )
    assert resp.status_code == 400


def test_delete_empty_ids(client: TestClient, db_session: Session):
    admin = _seed_admin(db_session)
    _login_as(client, admin)

    resp = client.post(
        "/commits/delete",
        json={"commit_ids": [], "reason": "empty"},
    )
    assert resp.status_code == 400


def test_delete_batch_size_limit(client: TestClient, db_session: Session):
    admin = _seed_admin(db_session)
    _login_as(client, admin)

    resp = client.post(
        "/commits/delete",
        json={"commit_ids": list(range(101)), "reason": "too many"},
    )
    assert resp.status_code == 400


def test_delete_deduplicates_before_batch_size_check(
    client: TestClient, db_session: Session
):
    admin = _seed_admin(db_session)
    repo = _seed_repo(db_session)
    commits = _seed_commits(db_session, repo, admin, count=1)
    _login_as(client, admin)

    resp = client.post(
        "/commits/delete",
        json={"commit_ids": [commits[0].id] * 101, "reason": "dedupe first"},
    )
    assert resp.status_code == 200
    assert resp.json()["deleted_count"] == 1


# ── Deletion logs query tests ──────────────────────────────────


def test_daily_stat_rebuild_failure_rolls_back_deletion(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    from app.domain.commits import deletion_service

    admin = _seed_admin(db_session)
    repo = _seed_repo(db_session)
    commits = _seed_commits(db_session, repo, admin, count=1)
    _login_as(client, admin)

    def fail_rebuild(*args, **kwargs):
        raise RuntimeError("rebuild failed")

    monkeypatch.setattr(
        deletion_service, "rebuild_daily_stats_from_commit_stats", fail_rebuild
    )

    with pytest.raises(RuntimeError, match="rebuild failed"):
        client.post(
            "/commits/delete",
            json={"commit_ids": [commits[0].id], "reason": "rollback"},
        )

    db_session.expire_all()
    commit = db_session.get(CommitStat, commits[0].id)
    logs = db_session.execute(select(CommitDeletionLog)).scalars().all()
    assert commit.is_deleted is False
    assert commit.deleted_at is None
    assert logs == []


def test_deletion_logs_list(client: TestClient, db_session: Session):
    admin = _seed_admin(db_session)
    repo = _seed_repo(db_session)
    _login_as(client, admin)

    # Create 3 deletion log entries via API
    for i in range(3):
        commits = _seed_commits(db_session, repo, admin, count=1, prefix=f"log-{i}")
        client.post(
            "/commits/delete",
            json={"commit_ids": [commits[0].id], "reason": f"reason {i}"},
        )

    resp = client.get("/commits/deletion-logs?page=1&page_size=10")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["items"]) == 3
    assert data["pagination"]["total"] == 3


def test_deletion_logs_filter_by_keyword(client: TestClient, db_session: Session):
    admin = _seed_admin(db_session)
    repo = _seed_repo(db_session)
    _login_as(client, admin)

    commits_a = _seed_commits(db_session, repo, admin, count=1, prefix="keyword-a")
    commits_b = _seed_commits(db_session, repo, admin, count=1, prefix="keyword-b")
    client.post(
        "/commits/delete",
        json={"commit_ids": [commits_a[0].id], "reason": "spam commit"},
    )
    client.post(
        "/commits/delete",
        json={"commit_ids": [commits_b[0].id], "reason": "incorrect data"},
    )

    resp = client.get("/commits/deletion-logs?keyword=spam")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["items"]) == 1
    assert data["items"][0]["reason"] == "spam commit"


def test_deletion_log_detail(client: TestClient, db_session: Session):
    admin = _seed_admin(db_session)
    repo = _seed_repo(db_session)
    commits = _seed_commits(db_session, repo, admin, count=2)
    _login_as(client, admin)

    resp = client.post(
        "/commits/delete",
        json={"commit_ids": [c.id for c in commits], "reason": "detail test"},
    )
    submission_id = resp.json()["submission_id"]

    detail_resp = client.get(f"/commits/deletion-logs/{submission_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["reason"] == "detail test"
    assert detail["commit_count"] == 2
    assert set(detail["commit_ids"]) == {c.id for c in commits}


def test_deletion_log_detail_not_found(client: TestClient, db_session: Session):
    admin = _seed_admin(db_session)
    _login_as(client, admin)

    resp = client.get("/commits/deletion-logs/nonexistent")
    assert resp.status_code == 404


# ── Data visibility tests ──────────────────────────────────────


def test_deleted_commits_hidden_from_commits_api(client: TestClient, db_session: Session):
    admin = _seed_admin(db_session)
    repo = _seed_repo(db_session)
    commits = _seed_commits(db_session, repo, admin, count=3)
    _login_as(client, admin)

    # Delete one commit
    client.post(
        "/commits/delete",
        json={"commit_ids": [commits[0].id], "reason": "hide test"},
    )

    # Query commits — deleted commit should not appear
    resp = client.get(
        "/commits/by-repo",
        params={
            "repo_id": repo.id,
            "start_date": "2025-12-01",
            "end_date": "2026-06-01",
        },
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    commit_ids = [item["commit"]["id"] for item in items]
    assert commits[0].id not in commit_ids
    assert commits[1].id in commit_ids
    assert commits[2].id in commit_ids


def test_deleted_commits_hidden_from_project_profile(client: TestClient, db_session: Session):
    import zlib
    from app.domain.projects.service import build_project_id

    admin = _seed_admin(db_session)
    repo = _seed_repo(db_session)
    commits = _seed_commits(db_session, repo, admin, count=3)
    _login_as(client, admin)

    project_id = build_project_id("test-project")

    # Delete one commit
    client.post(
        "/commits/delete",
        json={"commit_ids": [commits[0].id], "reason": "profile test"},
    )

    resp = client.get(
        f"/projects/{project_id}/profile",
        params={
            "start_date": "2025-12-01",
            "end_date": "2026-06-01",
            "commit_page": 1,
            "commit_page_size": 10,
            "ai_page": 1,
            "ai_page_size": 10,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    ids = [c["id"] for c in data["recent_commits"]]
    assert commits[0].id not in ids
    assert commits[1].id in ids


def test_daily_stat_recalculated_after_deletion(client: TestClient, db_session: Session):
    admin = _seed_admin(db_session)
    repo = _seed_repo(db_session)
    _login_as(client, admin)

    commits = _seed_commits(db_session, repo, admin, count=2)

    # Manually insert a DailyStat (simulating normal ingestion)
    stat = DailyStat(
        repo_id=repo.id,
        user_id=admin.id,
        day=date(2026, 1, 1),
        added=commits[0].additions + commits[1].additions,
        commits_count=2,
    )
    db_session.add(stat)
    db_session.commit()

    # Delete one commit
    client.post(
        "/commits/delete",
        json={"commit_ids": [commits[0].id], "reason": "recalc"},
    )

    # DailyStat should be rebuilt — only remaining commit counted
    db_session.expire_all()
    remaining = db_session.execute(
        select(DailyStat).where(
            DailyStat.repo_id == repo.id,
            DailyStat.user_id == admin.id,
        )
    ).scalars().all()

    # Should have 1 row with commits[1]'s additions
    assert len(remaining) == 1
    assert remaining[0].added == commits[1].additions
    assert remaining[0].commits_count == 1
