from __future__ import annotations

import asyncio
from types import SimpleNamespace

from fastapi import FastAPI
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import KafkaSettings
from app.core.db import Base
from app.core.models import AICodeLine, AICodeRecord, User
from app.domain.ai_code_events.kafka_runtime import AICodeEventKafkaConsumerRunner
from app.lifecycle import lifespan

TEST_DATABASE_URL = "sqlite:///./test_ai_code_events_kafka_runtime.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _build_payload() -> dict[str, object]:
    """构造一条标准 AI 代码事件消息。"""
    return {
        "event_id": "evt-kafka-runtime-1",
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


def _seed_user(session: Session) -> None:
    """插入用于匹配 AI 事件的用户。"""
    session.add(
        User(
            git_name="raoyu",
            name="RaoYu",
            email="2425198313@qq.com",
            worker_id="001508",
        )
    )
    session.commit()


def test_kafka_consumer_process_message_persists_record() -> None:
    """验证消费者处理成功后会写入 AI 记录与代码行。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        _seed_user(session)
        runner = AICodeEventKafkaConsumerRunner(
            KafkaSettings(
                enabled=True,
                bootstrap_servers=["127.0.0.1:9092"],
                topic_ai_code_events="ai_code_events",
                consumer_group="kanban-ai-code-events",
            ),
            session_factory=TestingSessionLocal,
        )
        message = SimpleNamespace(
            topic="ai_code_events",
            partition=0,
            offset=12,
            value={
                "event_id": "evt-kafka-runtime-1",
                "payload": _build_payload(),
            },
        )

        assert runner.process_message(message) is True

        stored_record = session.execute(
            select(AICodeRecord).where(AICodeRecord.event_id == "evt-kafka-runtime-1")
        ).scalars().one()
        stored_lines = session.execute(
            select(AICodeLine).where(AICodeLine.record_id == stored_record.id)
        ).scalars().all()
        assert stored_record.lines_added_total == 1
        assert len(stored_lines) == 1
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_kafka_consumer_process_message_treats_duplicate_as_success() -> None:
    """验证重复 event_id 会被当作幂等成功处理。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        _seed_user(session)
        runner = AICodeEventKafkaConsumerRunner(
            KafkaSettings(
                enabled=True,
                bootstrap_servers=["127.0.0.1:9092"],
                topic_ai_code_events="ai_code_events",
                consumer_group="kanban-ai-code-events",
            ),
            session_factory=TestingSessionLocal,
        )
        message = SimpleNamespace(
            topic="ai_code_events",
            partition=0,
            offset=13,
            value={
                "event_id": "evt-kafka-runtime-1",
                "payload": _build_payload(),
            },
        )

        assert runner.process_message(message) is True
        assert runner.process_message(message) is True

        records = session.execute(
            select(AICodeRecord).where(AICodeRecord.event_id == "evt-kafka-runtime-1")
        ).scalars().all()
        assert len(records) == 1
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_lifespan_starts_and_stops_ai_code_event_consumer(monkeypatch) -> None:
    """验证应用生命周期会启动并关闭 AI 事件消费者。"""

    class FakeRunner:
        """记录生命周期调用顺序。"""

        def __init__(self) -> None:
            """初始化调用计数。"""
            self.started = 0
            self.stopped = 0

        def start(self) -> None:
            """记录启动。"""
            self.started += 1

        def stop(self) -> None:
            """记录停止。"""
            self.stopped += 1

    class FakeScheduler:
        """避免测试中启动真实调度器。"""

        def start(self) -> None:
            """模拟调度器启动。"""

        def shutdown(self, wait: bool = True) -> None:
            """模拟调度器关闭。"""
            del wait

    runner = FakeRunner()
    monkeypatch.setattr("app.lifecycle.build_scheduler", lambda: FakeScheduler())
    monkeypatch.setattr("app.lifecycle.build_ai_code_event_consumer_runner", lambda: runner)
    monkeypatch.setattr("app.lifecycle.close_ai_code_event_producer", lambda: None)

    async def _exercise() -> None:
        """执行一次 lifespan 上下文。"""
        async with lifespan(FastAPI()):
            assert runner.started == 1
            assert runner.stopped == 0
        assert runner.stopped == 1

    asyncio.run(_exercise())


def test_commit_message_supports_legacy_offset_and_metadata_signature() -> None:
    """验证提交 offset 时兼容旧版两参数 OffsetAndMetadata 签名。"""

    class FakeConsumer:
        """记录 commit 调用参数。"""

        def __init__(self) -> None:
            """初始化提交记录。"""
            self.committed: dict[object, object] | None = None

        def commit(self, payload: dict[object, object]) -> None:
            """保存提交参数供断言。"""
            self.committed = payload

    class LegacyOffsetAndMetadata:
        """模拟旧版两参数 OffsetAndMetadata。"""

        def __init__(self, offset: int, metadata: object) -> None:
            """记录 offset 与 metadata。"""
            self.offset = offset
            self.metadata = metadata

    runner = AICodeEventKafkaConsumerRunner(
        KafkaSettings(
            enabled=True,
            bootstrap_servers=["127.0.0.1:9092"],
            topic_ai_code_events="ai_code_events",
            consumer_group="kanban-ai-code-events",
        ),
        session_factory=TestingSessionLocal,
    )
    consumer = FakeConsumer()
    message = SimpleNamespace(topic="ai_code_events", partition=0, offset=12)

    runner._commit_message(
        consumer,
        topic_partition_cls=lambda topic, partition: (topic, partition),
        offset_and_metadata_cls=LegacyOffsetAndMetadata,
        message=message,
    )

    assert consumer.committed is not None
    metadata = consumer.committed[("ai_code_events", 0)]
    assert metadata.offset == 13
    assert metadata.metadata is None


def test_commit_message_supports_leader_epoch_offset_and_metadata_signature() -> None:
    """验证提交 offset 时兼容新版三参数 OffsetAndMetadata 签名。"""

    class FakeConsumer:
        """记录 commit 调用参数。"""

        def __init__(self) -> None:
            """初始化提交记录。"""
            self.committed: dict[object, object] | None = None

        def commit(self, payload: dict[object, object]) -> None:
            """保存提交参数供断言。"""
            self.committed = payload

    class ModernOffsetAndMetadata:
        """模拟新版三参数 OffsetAndMetadata。"""

        def __init__(self, offset: int, metadata: object, leader_epoch: int) -> None:
            """记录 offset、metadata 与 leader_epoch。"""
            self.offset = offset
            self.metadata = metadata
            self.leader_epoch = leader_epoch

    runner = AICodeEventKafkaConsumerRunner(
        KafkaSettings(
            enabled=True,
            bootstrap_servers=["127.0.0.1:9092"],
            topic_ai_code_events="ai_code_events",
            consumer_group="kanban-ai-code-events",
        ),
        session_factory=TestingSessionLocal,
    )
    consumer = FakeConsumer()
    message = SimpleNamespace(topic="ai_code_events", partition=0, offset=8)

    runner._commit_message(
        consumer,
        topic_partition_cls=lambda topic, partition: (topic, partition),
        offset_and_metadata_cls=ModernOffsetAndMetadata,
        message=message,
    )

    assert consumer.committed is not None
    metadata = consumer.committed[("ai_code_events", 0)]
    assert metadata.offset == 9
    assert metadata.metadata is None
    assert metadata.leader_epoch == -1
