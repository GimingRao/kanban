"""Tests for project list and project profile APIs."""

from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import AICodeRecord, CommitStat, Repo, User
from app.domain.projects.service import build_project_id

TEST_DATABASE_URL = "sqlite:///./test_projects_api.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture
def db_session() -> Session:
    """创建测试数据库会话。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(db_session: Session) -> TestClient:
    """创建使用测试数据库的 FastAPI 客户端。"""
    from app.api.dependencies import get_db_session

    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    return TestClient(app)


def _seed_project_data(db_session: Session) -> dict[str, int]:
    """准备项目接口测试所需的数据。"""
    repo_1 = Repo(
        repo_key="group/repo-a",
        name="Repo A",
        project_name="Platform/Kanban",
        web_url="https://example.com/group/repo-a",
    )
    repo_2 = Repo(
        repo_key="group/repo-b",
        name="Repo B",
        project_name="Platform/Kanban",
        web_url="https://example.com/group/repo-b",
    )
    repo_3 = Repo(
        repo_key="group/repo-c",
        name="Repo C",
        project_name="Other/Project",
        web_url="https://example.com/group/repo-c",
    )
    repo_ignored = Repo(
        repo_key="group/repo-d",
        name="Repo D",
        project_name="   ",
        web_url="https://example.com/group/repo-d",
    )
    db_session.add_all([repo_1, repo_2, repo_3, repo_ignored])
    db_session.flush()

    alice = User(git_name="alice", name="Alice")
    bob = User(git_name="bob", name="Bob")
    db_session.add_all([alice, bob])
    db_session.flush()

    db_session.add_all(
        [
            CommitStat(
                repo_id=repo_1.id,
                user_id=alice.id,
                commit_url="https://example.com/group/repo-a/-/commit/abc123",
                patch_fingerprint="fp-1",
                committed_at=datetime(2026, 3, 30, 10, 0, 0),
                additions=120,
                files_changed=6,
                message="feat: add project profile view",
                ai_generated_lines=80,
            ),
            CommitStat(
                repo_id=repo_2.id,
                user_id=bob.id,
                commit_url="https://example.com/group/repo-b/-/commit/def456",
                patch_fingerprint="fp-2",
                committed_at=datetime(2026, 3, 29, 9, 0, 0),
                additions=30,
                files_changed=2,
                message="fix: adjust project filters",
                ai_generated_lines=6,
            ),
            CommitStat(
                repo_id=repo_3.id,
                user_id=bob.id,
                commit_url="https://example.com/group/repo-c/-/commit/ghi789",
                patch_fingerprint="fp-3",
                committed_at=datetime(2026, 3, 28, 8, 0, 0),
                additions=50,
                files_changed=1,
                message="chore: unrelated project",
                ai_generated_lines=10,
            ),
        ]
    )

    long_diff = "".join(["+line\n" for _ in range(120)])
    db_session.add_all(
        [
            AICodeRecord(
                event_id="evt-1",
                ai_tool="cursor",
                timestamp=datetime(2026, 3, 30, 9, 58, 0),
                repo_id=repo_1.id,
                user_id=alice.id,
                file_path="src/app.ts",
                diff_content=long_diff,
                lines_added_total=25,
                status="fully_matched",
            ),
            AICodeRecord(
                event_id="evt-2",
                ai_tool="claude-code",
                timestamp=datetime(2026, 3, 29, 8, 30, 0),
                repo_id=repo_2.id,
                user_id=bob.id,
                file_path="src/project.ts",
                diff_content="+short line",
                lines_added_total=1,
                status="pending",
            ),
            AICodeRecord(
                event_id="evt-3",
                ai_tool="cursor",
                timestamp=datetime(2026, 3, 28, 7, 0, 0),
                repo_id=repo_3.id,
                user_id=bob.id,
                file_path="src/other.ts",
                diff_content="+other line",
                lines_added_total=1,
                status="fully_matched",
            ),
        ]
    )
    db_session.commit()
    return {"project_id": build_project_id("Platform/Kanban")}


def test_list_projects_returns_only_non_empty_projects(client: TestClient, db_session: Session) -> None:
    """验证项目列表接口会过滤空项目名并聚合仓库数量。"""
    seeded = _seed_project_data(db_session)

    response = client.get("/projects")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": build_project_id("Other/Project"),
            "name": "Other/Project",
            "repo_count": 1,
        },
        {
            "id": seeded["project_id"],
            "name": "Platform/Kanban",
            "repo_count": 2,
        },
    ]


def test_project_profile_returns_summary_commits_and_ai_records(client: TestClient, db_session: Session) -> None:
    """验证项目详情接口按项目聚合摘要、提交和 AI 明细。"""
    seeded = _seed_project_data(db_session)

    response = client.get(
        f"/projects/{seeded['project_id']}/profile",
        params={
            "start_date": "2026-03-01",
            "end_date": "2026-03-31",
            "commit_page": 1,
            "commit_page_size": 10,
            "ai_page": 1,
            "ai_page_size": 10,
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["project"]["id"] == seeded["project_id"]
    assert data["project"]["name"] == "Platform/Kanban"
    assert data["project"]["repo_count"] == 2
    assert len(data["project"]["repos"]) == 2
    assert data["period"] == {"start_date": "2026-03-01", "end_date": "2026-03-31"}
    assert data["summary"] == {
        "commits": 2,
        "total_lines": 150,
        "ai_lines": 86,
        "human_lines": 64,
        "ai_ratio": pytest.approx(0.5733, 0.0001),
        "active_users": 2,
    }
    assert data["pagination"] == {"total": 2, "page": 1, "page_size": 10, "total_pages": 1}
    assert data["recent_commits"][0]["commit_sha"] == "abc123"
    assert data["recent_commits"][0]["repo_name"] == "Repo A"
    assert data["recent_commits"][0]["author"]["name"] == "Alice"
    assert data["recent_commits"][0]["ai_ratio"] == pytest.approx(0.6667, 0.0001)
    assert data["recent_ai_records"][0]["event_id"] == "evt-1"
    assert data["recent_ai_records"][0]["commit_sha"] == "abc123"
    assert data["recent_ai_records"][0]["repo_name"] == "Repo A"
    assert data["recent_ai_records"][0]["diff_truncated"] is True


def test_project_profile_supports_independent_pagination(client: TestClient, db_session: Session) -> None:
    """验证项目详情接口支持提交和 AI 明细独立分页。"""
    seeded = _seed_project_data(db_session)

    response = client.get(
        f"/projects/{seeded['project_id']}/profile",
        params={
            "start_date": "2026-03-01",
            "end_date": "2026-03-31",
            "commit_page": 2,
            "commit_page_size": 1,
            "ai_page": 1,
            "ai_page_size": 1,
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["pagination"] == {"total": 2, "page": 2, "page_size": 1, "total_pages": 2}
    assert len(data["recent_commits"]) == 1
    assert data["recent_commits"][0]["commit_sha"] == "def456"
    assert data["ai_records_pagination"] == {"total": 2, "page": 1, "page_size": 1, "total_pages": 2}
    assert len(data["recent_ai_records"]) == 1


def test_project_profile_returns_404_for_unknown_project(client: TestClient) -> None:
    """验证不存在的项目会返回 404。"""
    response = client.get(
        "/projects/999999/profile",
        params={"start_date": "2026-03-01", "end_date": "2026-03-31"},
    )

    assert response.status_code == 404
