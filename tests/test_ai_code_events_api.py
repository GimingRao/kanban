from __future__ import annotations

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
    """创建启用登录态中间件的测试客户端，用于验证 AI 接口匿名放行。"""
    from app.api.dependencies import get_db_session

    app = create_app(require_auth=True)
    app.dependency_overrides[get_db_session] = lambda: db_session
    return TestClient(app)


def _seed_users(db_session: Session) -> None:
    """插入用于解析用户的测试数据。"""
    email_user = User(
        git_name="raoyu",
        name="RaoYu",
        email="2425198313@qq.com",
        worker_id="email-owner",
    )
    worker_user = User(
        git_name="worker-owner",
        name="Worker Owner",
        email="worker@example.com",
        worker_id="001508",
    )
    db_session.add_all([email_user, worker_user])
    db_session.commit()


def _build_payload() -> dict[str, object]:
    """构造标准 AI 代码事件请求体。"""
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

    def publish_event(self, *, event_id: str, payload: dict[str, object]) -> None:
        """模拟成功写入 Kafka。"""
        self.published.append({"event_id": event_id, "payload": payload})


def test_ingest_ai_code_event_queues_valid_event(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证有效 AI 事件会被投递到 Kafka，而不是同步写库。"""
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
    assert fake_producer.published[0]["event_id"] == "fb5c46f5-f687-4d2f-86c9-3e1603319c7a"
    assert db_session.execute(select(AICodeRecord)).scalars().all() == []


def test_ingest_ai_code_event_returns_503_when_kafka_is_unavailable(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 Kafka 不可用时接口返回明确配置错误。"""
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

        def publish_event(self, *, event_id: str, payload: dict[str, object]) -> None:
            """始终抛出异常，模拟 Broker 写入失败。"""
            del event_id, payload
            raise RuntimeError("broker unavailable")

    monkeypatch.setattr("app.api.ai_code_events.get_ai_code_event_producer", lambda: BrokenProducer())

    response = client.post("/api/v1/ai-code-events", json=_build_payload())

    assert response.status_code == 500
    assert response.json()["detail"] == "ai code event enqueue failed"


def test_ingest_ai_code_event_rejects_invalid_payload(client: TestClient) -> None:
    """验证非法请求仍然返回 422。"""
    payload = _build_payload()
    payload["changes"]["added_content"] = ""

    response = client.post("/api/v1/ai-code-events", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"]["status"] == "invalid"


def test_ingest_ai_code_event_returns_discarded_for_missing_remote_url(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证被业务丢弃的事件仍返回 discarded。"""
    fake_producer = FakeProducer()
    monkeypatch.setattr("app.api.ai_code_events.get_ai_code_event_producer", lambda: fake_producer)
    payload = _build_payload()
    payload["git"]["remote_url"] = None

    response = client.post("/api/v1/ai-code-events", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"]["status"] == "discarded"
    assert fake_producer.published == []


def test_ingest_ai_code_event_returns_discarded_for_excluded_file_extension(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证命中过滤扩展名的文件不会进入 Kafka。"""
    fake_producer = FakeProducer()
    monkeypatch.setattr("app.api.ai_code_events.get_ai_code_event_producer", lambda: fake_producer)
    payload = _build_payload()
    payload["file"]["path"] = "docs/ai-change.md"

    response = client.post("/api/v1/ai-code-events", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"]["status"] == "discarded"
    assert fake_producer.published == []


def test_ingest_ai_code_event_returns_discarded_for_empty_git_info(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 git 信息为空时事件会被业务丢弃。"""
    fake_producer = FakeProducer()
    monkeypatch.setattr("app.api.ai_code_events.get_ai_code_event_producer", lambda: fake_producer)
    payload = _build_payload()
    payload["git"] = {}

    response = client.post("/api/v1/ai-code-events", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"]["status"] == "discarded"
    assert fake_producer.published == []


def test_ai_code_event_endpoint_is_public_when_auth_enabled(
    auth_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证启用鉴权后，供外部服务写入 AI 记录的接口仍允许匿名访问。"""
    _seed_users(db_session)
    payload = _build_payload()
    payload["event_id"] = "evt-auth-public-ai-code"
    fake_producer = FakeProducer()
    monkeypatch.setattr("app.api.ai_code_events.get_ai_code_event_producer", lambda: fake_producer)

    response = auth_client.post("/api/v1/ai-code-events", json=payload)

    assert response.status_code == 202
    assert response.json() == {"status": "queued", "event_id": "evt-auth-public-ai-code"}
    assert len(fake_producer.published) == 1
