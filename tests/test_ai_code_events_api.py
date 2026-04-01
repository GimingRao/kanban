from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import AICodeRecord, User
from app.domain.ai_code_events.kafka_runtime import KafkaRuntimeError

TEST_DATABASE_URL = "sqlite:///./test_ai_code_events.db"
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
    """创建启用鉴权的测试客户端，用于校验公开接口。"""
    from app.api.dependencies import get_db_session

    app = create_app(require_auth=True)
    app.dependency_overrides[get_db_session] = lambda: db_session
    return TestClient(app)


def _seed_users(db_session: Session) -> None:
    """插入用于解析用户的测试数据。"""
    db_session.add_all(
        [
            User(git_name="raoyu", name="RaoYu", email="2425198313@qq.com", worker_id="9001508"),
            User(git_name="worker-owner", name="Worker Owner", email="worker@example.com", worker_id="001508"),
        ]
    )
    db_session.commit()


def _build_payload() -> dict[str, object]:
    """构造一条标准 AI 代码事件请求体。"""
    return {
        "event_id": "fb5c46f5-f687-4d2f-86c9-3e1603319c7a",
        "timestamp": "2026-03-12T07:21:53.950Z",
        "source": "claude",
        "worker_id": "001508",
        "git": {
            "repo_name": "ronds.supercare.backend",
            "remote_url": "http://172.16.0.9:30000/taurus/ronds.supercare.backend.git",
            "user.name": "RaoYu",
            "user.email": "2425198313@qq.com",
        },
        "file": {
            "path": "01.src/supercarecore/Ronds.SuperCare.Diagnosis/Data/DataAppService.cs",
            "operation": "edit",
        },
        "changes": {
            "added_content": 'Logger.LogInformation("done");',
            "added": 1,
            "removed": 1,
        },
    }


class FakeProducer:
    """用于接口测试的 Kafka 生产者替身。"""

    def __init__(self) -> None:
        """记录被投递的消息。"""
        self.published: list[dict[str, object]] = []

    def publish_event(self, *, event: str, body: dict[str, object], key: str | None = None) -> None:
        """模拟成功写入 Kafka。"""
        self.published.append({"event": event, "body": body, "key": key})


def test_ingest_ai_code_event_queues_valid_event(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证有效 AI 事件会被投递到共享 Kafka Topic。"""
    _seed_users(db_session)
    fake_producer = FakeProducer()
    monkeypatch.setattr("app.api.ai_code_events.get_ai_code_event_producer", lambda: fake_producer)

    response = client.post("/api/v1/ai-code-events", json=_build_payload())

    assert response.status_code == 202
    assert response.json() == {
        "status": "queued",
        "event_id": "fb5c46f5-f687-4d2f-86c9-3e1603319c7a",
    }
    assert len(fake_producer.published) == 1
    assert fake_producer.published[0]["event"] == "ai.code"
    assert fake_producer.published[0]["key"] == "2425198313@qq.com"
    assert fake_producer.published[0]["body"]["event_id"] == "fb5c46f5-f687-4d2f-86c9-3e1603319c7a"
    assert db_session.execute(select(AICodeRecord)).scalars().all() == []


def test_ingest_ai_code_event_returns_503_when_kafka_is_unavailable(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 Kafka 不可用时接口返回明确错误。"""
    monkeypatch.setattr(
        "app.api.ai_code_events.get_ai_code_event_producer",
        lambda: (_ for _ in ()).throw(KafkaRuntimeError("kafka is disabled")),
    )

    response = client.post("/api/v1/ai-code-events", json=_build_payload())

    assert response.status_code == 503
    assert response.json()["detail"]["status"] == "unavailable"


def test_ingest_ai_code_event_returns_500_when_enqueue_fails(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 Kafka 写入失败时接口返回 500。"""

    class BrokenProducer:
        """模拟发送失败的生产者。"""

        def publish_event(self, *, event: str, body: dict[str, object], key: str | None = None) -> None:
            """始终抛出异常，模拟 Broker 不可用。"""
            del event, body, key
            raise RuntimeError("broker unavailable")

    monkeypatch.setattr("app.api.ai_code_events.get_ai_code_event_producer", lambda: BrokenProducer())

    response = client.post("/api/v1/ai-code-events", json=_build_payload())

    assert response.status_code == 500
    assert response.json()["detail"] == "ai code event enqueue failed"


def test_ingest_ai_code_event_rejects_structurally_invalid_payload(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证结构不合法的请求会在入站阶段返回 422。"""
    fake_producer = FakeProducer()
    monkeypatch.setattr("app.api.ai_code_events.get_ai_code_event_producer", lambda: fake_producer)
    payload = _build_payload()
    del payload["changes"]["added_content"]

    response = client.post("/api/v1/ai-code-events", json=payload)

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert fake_producer.published == []


def test_ingest_ai_code_event_returns_discarded_for_missing_remote_url(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证缺少 remote_url 的事件会在入站阶段被丢弃。"""
    fake_producer = FakeProducer()
    monkeypatch.setattr("app.api.ai_code_events.get_ai_code_event_producer", lambda: fake_producer)
    payload = _build_payload()
    payload["git"]["remote_url"] = None

    response = client.post("/api/v1/ai-code-events", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"]["status"] == "discarded"
    assert fake_producer.published == []


def test_ingest_ai_code_event_queues_payload_with_excluded_file_extension(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证命中文档扩展名的事件仍会先进入 Kafka。"""
    fake_producer = FakeProducer()
    monkeypatch.setattr("app.api.ai_code_events.get_ai_code_event_producer", lambda: fake_producer)
    payload = _build_payload()
    payload["file"]["path"] = "docs/ai-change.md"

    response = client.post("/api/v1/ai-code-events", json=payload)

    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert len(fake_producer.published) == 1


def test_ingest_ai_code_event_queues_payload_when_added_content_only_has_comments(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证只包含注释的新内容仍会先进入 Kafka，由消费端完成过滤。"""
    fake_producer = FakeProducer()
    monkeypatch.setattr("app.api.ai_code_events.get_ai_code_event_producer", lambda: fake_producer)
    payload = _build_payload()
    payload["file"]["path"] = "app/main.py"
    payload["changes"]["added_content"] = "# comment only\n\n    # another comment"
    payload["changes"]["added"] = 2

    response = client.post("/api/v1/ai-code-events", json=payload)

    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert len(fake_producer.published) == 1


def test_ingest_ai_code_event_returns_discarded_for_empty_git_info(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 git 信息为空时事件会在入站阶段被丢弃。"""
    fake_producer = FakeProducer()
    monkeypatch.setattr("app.api.ai_code_events.get_ai_code_event_producer", lambda: fake_producer)
    payload = _build_payload()
    payload["git"] = {}

    response = client.post("/api/v1/ai-code-events", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"]["status"] == "discarded"
    assert fake_producer.published == []


def test_ingest_ai_code_event_archives_failed_request_body(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """验证 422 失败请求会落盘原始请求体。"""
    fake_producer = FakeProducer()
    monkeypatch.setattr("app.api.ai_code_events.get_ai_code_event_producer", lambda: fake_producer)
    monkeypatch.setattr("app.api.auth_runtime.FAILED_REQUESTS_DIR", tmp_path)
    payload = _build_payload()
    payload["git"]["remote_url"] = None

    response = client.post("/api/v1/ai-code-events", json=payload)

    assert response.status_code == 422
    archived_files = list(tmp_path.glob("*.jsonl"))
    assert len(archived_files) == 1
    archived_lines = archived_files[0].read_text(encoding="utf-8").splitlines()
    assert len(archived_lines) == 1
    archived = json.loads(archived_lines[0])
    assert archived["path"] == "/api/v1/ai-code-events"
    assert archived["body"]["event_id"] == payload["event_id"]
    assert archived["detail"]["status"] == "discarded"
    assert fake_producer.published == []


def test_ai_code_event_endpoint_is_public_when_auth_enabled(
    auth_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证启用鉴权后，AI 事件入口仍允许匿名访问。"""
    _seed_users(db_session)
    payload = _build_payload()
    payload["event_id"] = "evt-auth-public-ai-code"
    fake_producer = FakeProducer()
    monkeypatch.setattr("app.api.ai_code_events.get_ai_code_event_producer", lambda: fake_producer)

    response = auth_client.post("/api/v1/ai-code-events", json=payload)

    assert response.status_code == 202
    assert response.json() == {"status": "queued", "event_id": "evt-auth-public-ai-code"}
    assert len(fake_producer.published) == 1
