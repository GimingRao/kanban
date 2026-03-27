"""Tests for department snapshot reporting."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.reports import get_department_snapshot_endpoint
from app.core.db import Base
from app.core.models import CommitStat, DailyStat, Department, Repo, User
from app.domain.reports.service import get_department_snapshot

@pytest.fixture
def db_session(tmp_path: Path) -> Session:
    db_path = tmp_path / "test_reports.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    testing_session_local = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    session = testing_session_local()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_department_snapshot_returns_summary_direct_children_and_descendant_users(db_session: Session) -> None:
    repo = Repo(repo_key="repo-report", name="Repo Report", web_url="https://example.com/repo-report")
    db_session.add(repo)
    db_session.flush()

    root = Department(name="Platform", parent_id=None, path="100/")
    db_session.add(root)
    db_session.flush()

    backend = Department(name="Backend", parent_id=root.id, path=f"{root.path}101/")
    frontend = Department(name="Frontend", parent_id=root.id, path=f"{root.path}102/")
    qa = Department(name="QA", parent_id=root.id, path=f"{root.path}103/")
    backend_child = Department(name="Backend Core", parent_id=backend.id, path=f"{backend.path}201/")
    outside = Department(name="Outside", parent_id=None, path="200/")
    db_session.add_all([backend, frontend, qa, backend_child, outside])
    db_session.flush()

    root_user = User(git_name="platform-owner", name="Platform Owner", department_id=root.id)
    backend_user = User(git_name="backend-1", name="Backend One", department_id=backend.id)
    backend_child_user = User(git_name="backend-2", name="Backend Two", department_id=backend_child.id)
    frontend_user = User(git_name="frontend-1", name="Frontend One", department_id=frontend.id)
    qa_user = User(git_name="qa-1", name="QA One", department_id=qa.id)
    outside_user = User(git_name="outside-1", name="Outside One", department_id=outside.id)
    db_session.add_all([root_user, backend_user, backend_child_user, frontend_user, qa_user, outside_user])
    db_session.flush()

    target_day = date(2026, 3, 20)
    db_session.add_all(
        [
            DailyStat(repo_id=repo.id, user_id=root_user.id, day=target_day, added=50, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=backend_user.id, day=target_day, added=100, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=backend_child_user.id, day=target_day, added=20, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=frontend_user.id, day=target_day, added=70, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=qa_user.id, day=target_day, added=0, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=outside_user.id, day=target_day, added=60, commits_count=1),
        ]
    )
    db_session.add_all(
        [
            CommitStat(repo_id=repo.id, user_id=root_user.id, commit_url="report-1", patch_fingerprint="report-fp-1", committed_at=datetime(2026, 3, 20, 9, 0, 0), additions=50, files_changed=1, message="root", ai_generated_lines=10),
            CommitStat(repo_id=repo.id, user_id=backend_user.id, commit_url="report-2", patch_fingerprint="report-fp-2", committed_at=datetime(2026, 3, 20, 10, 0, 0), additions=100, files_changed=1, message="backend", ai_generated_lines=60),
            CommitStat(repo_id=repo.id, user_id=backend_child_user.id, commit_url="report-3", patch_fingerprint="report-fp-3", committed_at=datetime(2026, 3, 20, 11, 0, 0), additions=20, files_changed=1, message="backend-child", ai_generated_lines=5),
            CommitStat(repo_id=repo.id, user_id=frontend_user.id, commit_url="report-4", patch_fingerprint="report-fp-4", committed_at=datetime(2026, 3, 20, 12, 0, 0), additions=70, files_changed=1, message="frontend", ai_generated_lines=35),
            CommitStat(repo_id=repo.id, user_id=qa_user.id, commit_url="report-5", patch_fingerprint="report-fp-5", committed_at=datetime(2026, 3, 20, 13, 0, 0), additions=0, files_changed=1, message="qa", ai_generated_lines=0),
            CommitStat(repo_id=repo.id, user_id=outside_user.id, commit_url="report-6", patch_fingerprint="report-fp-6", committed_at=datetime(2026, 3, 20, 14, 0, 0), additions=60, files_changed=1, message="outside", ai_generated_lines=40),
        ]
    )
    db_session.commit()

    payload = get_department_snapshot(
        session=db_session,
        department_id=root.id,
        start_date=date(2026, 3, 1),
        end_date=date(2026, 3, 31),
        sort="ai_ratio",
        limit_users=None,
        limit_departments=None,
    )

    assert payload["department"]["id"] == root.id
    assert payload["summary"] == {
        "total_lines": 240,
        "ai_lines": 110,
        "human_lines": 130,
        "ai_ratio": 110 / 240,
        "active_users": 4,
        "active_departments": 2,
    }

    department_names = [item["department"]["name"] for item in payload["departments"]]
    assert department_names == ["Backend", "Frontend"]
    assert payload["departments"][0]["metrics"] == {
        "total_lines": 120,
        "ai_lines": 65,
        "human_lines": 55,
        "ai_ratio": 65 / 120,
    }

    user_names = [item["user"]["name"] for item in payload["users"]]
    assert user_names == ["Backend One", "Frontend One", "Backend Two", "Platform Owner"]
    assert "QA One" not in user_names
    assert "Outside One" not in user_names


def test_department_snapshot_respects_limits_and_sort(db_session: Session) -> None:
    repo = Repo(repo_key="repo-report-limit", name="Repo Report Limit", web_url="https://example.com/repo-report-limit")
    db_session.add(repo)
    db_session.flush()

    root = Department(name="Root", parent_id=None, path="300/")
    db_session.add(root)
    db_session.flush()

    a = Department(name="Dept A", parent_id=root.id, path=f"{root.path}301/")
    b = Department(name="Dept B", parent_id=root.id, path=f"{root.path}302/")
    db_session.add_all([a, b])
    db_session.flush()

    user_a = User(git_name="user-a", name="User A", department_id=a.id)
    user_b = User(git_name="user-b", name="User B", department_id=b.id)
    db_session.add_all([user_a, user_b])
    db_session.flush()

    target_day = date(2026, 3, 21)
    db_session.add_all(
        [
            DailyStat(repo_id=repo.id, user_id=user_a.id, day=target_day, added=200, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=user_b.id, day=target_day, added=50, commits_count=1),
        ]
    )
    db_session.add_all(
        [
            CommitStat(repo_id=repo.id, user_id=user_a.id, commit_url="limit-1", patch_fingerprint="limit-fp-1", committed_at=datetime(2026, 3, 21, 9, 0, 0), additions=200, files_changed=1, message="a", ai_generated_lines=20),
            CommitStat(repo_id=repo.id, user_id=user_b.id, commit_url="limit-2", patch_fingerprint="limit-fp-2", committed_at=datetime(2026, 3, 21, 10, 0, 0), additions=50, files_changed=1, message="b", ai_generated_lines=40),
        ]
    )
    db_session.commit()

    payload = get_department_snapshot(
        session=db_session,
        department_id=root.id,
        start_date=date(2026, 3, 1),
        end_date=date(2026, 3, 31),
        sort="ai_lines",
        limit_users=1,
        limit_departments=1,
    )

    assert len(payload["departments"]) == 1
    assert payload["departments"][0]["department"]["name"] == "Dept B"
    assert len(payload["users"]) == 1
    assert payload["users"][0]["user"]["name"] == "User B"


def test_department_snapshot_endpoint_returns_404_for_unknown_department(db_session: Session) -> None:
    with pytest.raises(HTTPException) as exc_info:
        get_department_snapshot_endpoint(
            department_id=999,
            start_date=date(2026, 3, 1),
            end_date=date(2026, 3, 27),
            sort="ai_ratio",
            limit_users=None,
            limit_departments=None,
            repo_id=-1,
            session=db_session,
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Department not found"
