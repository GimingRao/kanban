from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import CommitStat, Repo, User
from app.domain.commit_ingest.service import CommitDiffPayload, CommitEventPayload, ingest_commit_events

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
    """创建启用鉴权的测试客户端，用于校验 exists 公开访问。"""
    from app.api.dependencies import get_db_session

    app = create_app(require_auth=True)
    app.dependency_overrides[get_db_session] = lambda: db_session
    return TestClient(app)


def _seed_commit(db_session: Session, commit_url: str) -> None:
    """写入一条 commit 记录，供 exists 接口测试使用。"""
    repo = Repo(repo_key="gateway-demo", name="Gateway Demo", web_url="https://gitlab.example.com/group/project")
    user = User(git_name="alice", name="Alice", email="alice@example.com", worker_id="9000001")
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


def _build_event(
    *,
    event_id: str,
    commit_url: str,
    committed_at: datetime,
    diff: str,
    project_name: str | None = "group/project",
) -> CommitEventPayload:
    """构造领域层 commit 事件。"""
    return CommitEventPayload(
        event_id=event_id,
        repo_key="group/project",
        repo_url="https://gitlab.example.com/group/project",
        project_name=project_name,
        commit_url=commit_url,
        message="feat: add print",
        committed_at=committed_at,
        author_name="alice",
        author_email="alice@example.com",
        diffs=[
            CommitDiffPayload(
                file_path="app/main.py",
                old_path="app/main.py",
                new_path="app/main.py",
                diff=diff,
            )
        ],
    )


def test_check_commits_exist_returns_existing_commit_urls(client: TestClient, db_session: Session) -> None:
    """验证 exists 接口只返回数据库中已存在的 commit_url。"""
    existing_url = "https://gitlab.example.com/group/project/-/commit/abc123"
    missing_url = "https://gitlab.example.com/group/project/-/commit/def456"
    _seed_commit(db_session, existing_url)

    response = client.post("/api/v1/commits/exists", json={"commit_urls": [existing_url, missing_url]})

    assert response.status_code == 200
    assert response.json() == {"existing_commit_urls": [existing_url]}


def test_check_commits_exist_rejects_empty_commit_urls(client: TestClient) -> None:
    """验证 exists 接口会拒绝空 commit_url 列表。"""
    response = client.post("/api/v1/commits/exists", json={"commit_urls": ["", "   "]})

    assert response.status_code == 422


def test_check_commits_exist_archives_failed_request_body(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """验证请求体验证失败时会落盘原始请求体。"""
    monkeypatch.setattr("app.api.auth_runtime.FAILED_REQUESTS_DIR", tmp_path)

    response = client.post("/api/v1/commits/exists", json={"commit_urls": ["", "   "]})

    assert response.status_code == 422
    archived_files = list(tmp_path.glob("*.jsonl"))
    assert len(archived_files) == 1
    archived_lines = archived_files[0].read_text(encoding="utf-8").splitlines()
    assert len(archived_lines) == 1
    archived = json.loads(archived_lines[0])
    assert archived["path"] == "/api/v1/commits/exists"
    assert archived["body"]["commit_urls"] == ["", "   "]
    assert archived["reason"] == "request_validation_error"


def test_gateway_exists_endpoint_is_public_when_auth_enabled(auth_client: TestClient, db_session: Session) -> None:
    """验证启用鉴权后，gateway 查询用的 exists 接口仍允许匿名访问。"""
    existing_url = "https://gitlab.example.com/group/project/-/commit/public-abc123"
    _seed_commit(db_session, existing_url)

    response = auth_client.post("/api/v1/commits/exists", json={"commit_urls": [existing_url]})

    assert response.status_code == 200
    assert response.json() == {"existing_commit_urls": [existing_url]}


def test_ingest_commit_events_persists_diff_content(db_session: Session) -> None:
    """验证 commit 入库时会持久化规范化 diff_content。"""
    result = ingest_commit_events(
        db_session,
        [
            _build_event(
                event_id="evt-commit-diff-1",
                commit_url="https://gitlab.example.com/group/project/-/commit/abc123",
                committed_at=datetime(2026, 3, 18, 10, 0, 0),
                diff="@@ -0,0 +1 @@\n+print('hello')",
            )
        ],
    )
    db_session.commit()

    assert result.received == 1
    assert result.processed == 1
    stored_commit = db_session.execute(select(CommitStat)).scalar_one()
    assert stored_commit.diff_content == "--- a/app/main.py\n+++ b/app/main.py\n+print('hello')"


def test_ingest_commit_events_uses_effective_added_lines_for_ai_matching(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 AI 匹配输入中的 additions 使用抵消后的有效新增行。"""
    captured_diffs: list[str] = []

    def fake_batch_match_and_mark_ai_lines(
        session: Session,
        commits_with_diffs: list[tuple[CommitStat, str]],
        days_window: int,
    ) -> dict[int, int]:
        """记录传给 AI 匹配的 diff 内容。"""
        del session, days_window
        captured_diffs.extend(diff for _, diff in commits_with_diffs)
        return {}

    monkeypatch.setattr(
        "app.domain.processor.service.batch_match_and_mark_ai_lines",
        fake_batch_match_and_mark_ai_lines,
    )

    result = ingest_commit_events(
        db_session,
        [
            _build_event(
                event_id="evt-commit-diff-2",
                commit_url="https://gitlab.example.com/group/project/-/commit/def456",
                committed_at=datetime(2026, 3, 18, 11, 0, 0),
                diff="@@ -1,2 +1,2 @@\n-print('hello')\n+print( 'hello' )\n+print('world')",
            )
        ],
    )
    db_session.commit()

    assert result.processed == 1
    stored_commit = db_session.execute(select(CommitStat)).scalar_one()
    assert stored_commit.additions == 1
    assert stored_commit.diff_content == "--- a/app/main.py\n+++ b/app/main.py\n+print('world')"
    assert captured_diffs == ["--- a/app/main.py\n+++ b/app/main.py\n+print('world')"]


def test_ingest_commit_events_normalizes_aware_datetime_to_naive_utc(db_session: Session) -> None:
    """验证带时区的 commit 时间会统一转换为无时区 UTC 再入库。"""
    result = ingest_commit_events(
        db_session,
        [
            _build_event(
                event_id="evt-aware-commit-time-1",
                commit_url="https://gitlab.example.com/group/project/-/commit/tz123",
                committed_at=datetime.fromisoformat("2026-03-18T10:00:00+08:00"),
                diff="@@ -0,0 +1 @@\n+print('tz')",
            )
        ],
    )
    db_session.commit()

    assert result.processed == 1
    stored_commit = db_session.execute(select(CommitStat)).scalar_one()
    assert stored_commit.committed_at == datetime(2026, 3, 18, 2, 0, 0)
    assert stored_commit.committed_at.tzinfo is None


def test_ingest_commit_events_backfills_repo_project_name_when_missing(db_session: Session) -> None:
    """验证主服务只会为缺少项目名的仓库回填 project_name。"""
    repo = Repo(
        repo_key="group/project",
        name="group/project",
        web_url="https://gitlab.example.com/group/project",
        project_name=None,
    )
    db_session.add(repo)
    db_session.commit()

    result = ingest_commit_events(
        db_session,
        [
            _build_event(
                event_id="evt-project-name-backfill-1",
                commit_url="https://gitlab.example.com/group/project/-/commit/backfill123",
                committed_at=datetime(2026, 3, 19, 10, 0, 0),
                diff="@@ -0,0 +1 @@\n+print('project')",
                project_name="upstream/project",
            )
        ],
    )
    db_session.commit()

    refreshed_repo = db_session.execute(select(Repo).where(Repo.id == repo.id)).scalar_one()
    assert result.processed == 1
    assert refreshed_repo.project_name == "upstream/project"


def test_ingest_commit_events_keeps_existing_repo_project_name(db_session: Session) -> None:
    """验证主服务遇到已有项目名的仓库时保持原值不变。"""
    repo = Repo(
        repo_key="group/project",
        name="group/project",
        web_url="https://gitlab.example.com/group/project",
        project_name="existing/project",
    )
    db_session.add(repo)
    db_session.commit()

    result = ingest_commit_events(
        db_session,
        [
            _build_event(
                event_id="evt-project-name-keep-1",
                commit_url="https://gitlab.example.com/group/project/-/commit/keep123",
                committed_at=datetime(2026, 3, 19, 11, 0, 0),
                diff="@@ -0,0 +1 @@\n+print('keep')",
                project_name="upstream/project",
            )
        ],
    )
    db_session.commit()

    refreshed_repo = db_session.execute(select(Repo).where(Repo.id == repo.id)).scalar_one()
    assert result.processed == 1
    assert refreshed_repo.project_name == "existing/project"
