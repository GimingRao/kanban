from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import CommitStat, Repo, User

TEST_DATABASE_URL = "sqlite:///./test_commit_ingest_api.db"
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


@pytest.fixture
def auth_client(db_session: Session) -> TestClient:
    """创建启用登录态中间件的测试客户端，用于验证 gateway 接口匿名放行。"""
    from app.api.dependencies import get_db_session

    app = create_app(require_auth=True)
    app.dependency_overrides[get_db_session] = lambda: db_session
    return TestClient(app)


def _seed_commit(db_session: Session, commit_url: str) -> None:
    """写入一条 commit 记录，供 exists 接口测试使用。"""
    repo = Repo(repo_key="gateway-demo", name="Gateway Demo", web_url="https://gitlab.example.com/group/project")
    user = User(git_name="alice", name="Alice", email="alice@example.com", worker_id="worker-alice")
    db_session.add_all([repo, user])
    db_session.flush()
    db_session.add(
        CommitStat(
            repo_id=repo.id,
            user_id=user.id,
            commit_url=commit_url,
            patch_fingerprint="fp-1",
            committed_at=datetime(2026, 3, 16, 10, 0, 0),
            additions=10,
            files_changed=1,
            message="feat: seed commit",
        )
    )
    db_session.commit()


def test_check_commits_exist_returns_existing_commit_urls(client: TestClient, db_session: Session) -> None:
    """验证 exists 接口只返回数据库中已存在的 commit_url。"""
    existing_url = "https://gitlab.example.com/group/project/-/commit/abc123"
    missing_url = "https://gitlab.example.com/group/project/-/commit/def456"
    _seed_commit(db_session, existing_url)

    response = client.post(
        "/api/v1/commits/exists",
        json={"commit_urls": [existing_url, missing_url]},
    )

    assert response.status_code == 200
    assert response.json() == {"existing_commit_urls": [existing_url]}


def test_check_commits_exist_rejects_empty_commit_urls(client: TestClient) -> None:
    """验证 exists 接口会拒绝空的 commit_url 列表。"""
    response = client.post("/api/v1/commits/exists", json={"commit_urls": ["", "   "]})

    assert response.status_code == 422


def test_gateway_exists_endpoint_is_public_when_auth_enabled(auth_client: TestClient, db_session: Session) -> None:
    """验证启用鉴权后，供 gateway 查重调用的 exists 接口仍允许匿名访问。"""
    existing_url = "https://gitlab.example.com/group/project/-/commit/public-abc123"
    _seed_commit(db_session, existing_url)

    response = auth_client.post("/api/v1/commits/exists", json={"commit_urls": [existing_url]})

    assert response.status_code == 200
    assert response.json() == {"existing_commit_urls": [existing_url]}


def test_ingest_commits_persists_diff_content(client: TestClient, db_session: Session) -> None:
    """验证 commit 入库时会持久化规范化 diff_content。"""
    response = client.post(
        "/api/v1/commits/ingest",
        json={
            "events": [
                {
                    "event_id": "evt-commit-diff-1",
                    "repo": {
                        "key": "group/project",
                        "url": "https://gitlab.example.com/group/project",
                    },
                    "commit": {
                        "url": "https://gitlab.example.com/group/project/-/commit/abc123",
                        "message": "feat: add print",
                        "committed_at": "2026-03-18T10:00:00",
                    },
                    "author": {
                        "name": "alice",
                        "email": "alice@example.com",
                    },
                    "diffs": [
                        {
                            "file_path": "app/main.py",
                            "old_path": "app/main.py",
                            "new_path": "app/main.py",
                            "diff": "@@ -0,0 +1 @@\n+print('hello')",
                        }
                    ],
                }
            ]
        },
    )

    assert response.status_code == 202

    stored_commit = db_session.execute(select(CommitStat)).scalar_one()
    assert stored_commit.diff_content == "--- a/app/main.py\n+++ b/app/main.py\n+print('hello')"


def test_gateway_ingest_endpoint_is_public_when_auth_enabled(auth_client: TestClient, db_session: Session) -> None:
    """验证启用鉴权后，供 gateway 入库调用的 ingest 接口仍允许匿名访问。"""
    response = auth_client.post(
        "/api/v1/commits/ingest",
        json={
            "events": [
                {
                    "event_id": "evt-public-ingest-1",
                    "repo": {
                        "key": "group/project",
                        "url": "https://gitlab.example.com/group/project",
                    },
                    "commit": {
                        "url": "https://gitlab.example.com/group/project/-/commit/public-def456",
                        "message": "feat: public ingest",
                        "committed_at": "2026-03-18T12:00:00",
                    },
                    "author": {
                        "name": "alice",
                        "email": "alice@example.com",
                    },
                    "diffs": [
                        {
                            "file_path": "app/main.py",
                            "old_path": "app/main.py",
                            "new_path": "app/main.py",
                            "diff": "@@ -0,0 +1 @@\n+print('public')",
                        }
                    ],
                }
            ]
        },
    )

    assert response.status_code == 202
    stored_commit = db_session.execute(
        select(CommitStat).where(CommitStat.commit_url.like("%public-def456"))
    ).scalar_one()
    assert stored_commit.message == "feat: public ingest"


def test_ingest_commits_uses_effective_added_lines_for_ai_matching(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 AI 匹配输入与 additions 统一使用抵消后的有效新增行。"""
    captured_diffs: list[str] = []

    def fake_batch_match_and_mark_ai_lines(
        session: Session,
        commits_with_diffs: list[tuple[CommitStat, str]],
        days_window: int,
    ) -> dict[int, int]:
        """记录传给 AI 匹配的 diff 内容，便于校验统计口径。"""
        del session, days_window
        captured_diffs.extend(diff for _, diff in commits_with_diffs)
        return {}

    monkeypatch.setattr(
        "app.domain.processor.service.batch_match_and_mark_ai_lines",
        fake_batch_match_and_mark_ai_lines,
    )

    response = client.post(
        "/api/v1/commits/ingest",
        json={
            "events": [
                {
                    "event_id": "evt-commit-diff-2",
                    "repo": {
                        "key": "group/project",
                        "url": "https://gitlab.example.com/group/project",
                    },
                    "commit": {
                        "url": "https://gitlab.example.com/group/project/-/commit/def456",
                        "message": "refactor: normalize diff",
                        "committed_at": "2026-03-18T11:00:00",
                    },
                    "author": {
                        "name": "alice",
                        "email": "alice@example.com",
                    },
                    "diffs": [
                        {
                            "file_path": "app/main.py",
                            "old_path": "app/main.py",
                            "new_path": "app/main.py",
                            "diff": "@@ -1,2 +1,2 @@\n-print('hello')\n+print( 'hello' )\n+print('world')",
                        }
                    ],
                }
            ]
        },
    )

    assert response.status_code == 202
    stored_commit = db_session.execute(select(CommitStat)).scalar_one()
    assert stored_commit.additions == 1
    assert stored_commit.diff_content == "--- a/app/main.py\n+++ b/app/main.py\n+print('world')"
    assert captured_diffs == ["--- a/app/main.py\n+++ b/app/main.py\n+print('world')"]


def test_ingest_commits_normalizes_aware_datetime_to_naive_utc(
    client: TestClient,
    db_session: Session,
) -> None:
    """验证带时区的 commit 时间会统一转换为无时区 UTC 时间后再入库。"""
    response = client.post(
        "/api/v1/commits/ingest",
        json={
            "events": [
                {
                    "event_id": "evt-aware-commit-time-1",
                    "repo": {
                        "key": "group/project",
                        "url": "https://gitlab.example.com/group/project",
                    },
                    "commit": {
                        "url": "https://gitlab.example.com/group/project/-/commit/tz123",
                        "message": "feat: timezone",
                        "committed_at": "2026-03-18T10:00:00+08:00",
                    },
                    "author": {
                        "name": "alice",
                        "email": "alice@example.com",
                    },
                    "diffs": [
                        {
                            "file_path": "app/main.py",
                            "old_path": "app/main.py",
                            "new_path": "app/main.py",
                            "diff": "@@ -0,0 +1 @@\n+print('tz')",
                        }
                    ],
                }
            ]
        },
    )

    assert response.status_code == 202
    stored_commit = db_session.execute(select(CommitStat)).scalar_one()
    assert stored_commit.committed_at == datetime(2026, 3, 18, 2, 0, 0)
    assert stored_commit.committed_at.tzinfo is None
