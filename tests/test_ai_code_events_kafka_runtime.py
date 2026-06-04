from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import KafkaSettings
from app.core.db import Base
from app.core.models import AICodeLine, AICodeRecord, CommitStat, User
from app.domain.ai_code_events.kafka_runtime import (
    AICodeEventKafkaConsumerRunner,
    _SimpleTopicPartition,
)
from app.lifecycle import lifespan

TEST_DATABASE_URL = "sqlite:///./test_ai_code_events_kafka_runtime.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _build_ai_payload() -> dict[str, object]:
    """构造标准 AI 代码事件消息体。"""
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


def _build_git_payload() -> dict[str, object]:
    """构造标准 Git commit 事件消息体。"""
    return {
        "event_id": "evt-git-kafka-runtime-1",
        "repo": {
            "key": "group/project",
            "url": "https://gitlab.example.com/group/project",
        },
        "commit": {
            "url": "https://gitlab.example.com/group/project/-/commit/abc123",
            "message": "feat: add print",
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
                "diff": "@@ -0,0 +1 @@\n+print('hello')",
            }
        ],
    }


def _seed_user(session: Session) -> None:
    """插入用于匹配 AI 事件的用户。"""
    session.add(
        User(
            git_name="raoyu",
            name="RaoYu",
            email="2425198313@qq.com",
            worker_id="9001508",
        )
    )
    session.commit()


def _build_runner(**kwargs: object) -> AICodeEventKafkaConsumerRunner:
    """构造共享 Topic 消费运行器。"""
    settings = KafkaSettings(
        enabled=True,
        bootstrap_servers=["127.0.0.1:9092"],
        topic_code_events="code-events",
        consumer_group="kanban-code-events",
        **kwargs,
    )
    return AICodeEventKafkaConsumerRunner(settings, session_factory=TestingSessionLocal)


def test_kafka_consumer_process_ai_message_persists_record() -> None:
    """验证 AI 消息消费后会写入 AI 记录和代码行。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        _seed_user(session)
        runner = _build_runner()
        message = SimpleNamespace(
            topic="code-events",
            partition=0,
            offset=12,
            value={"event": "ai.code", "body": _build_ai_payload()},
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


def test_kafka_consumer_process_ai_message_filters_comments_before_persisting() -> None:
    """验证 AI 新增内容会先过滤注释和空白，再写入记录与代码行。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        _seed_user(session)
        runner = _build_runner()
        payload = _build_ai_payload()
        payload["file"]["path"] = "app/main.py"
        payload["changes"]["added_content"] = "# heading comment\n\nprint('hello')\n    # another comment"
        payload["changes"]["added"] = 3
        message = SimpleNamespace(
            topic="code-events",
            partition=0,
            offset=14,
            value={"event": "ai.code", "body": payload},
        )

        assert runner.process_message(message) is True

        stored_record = session.execute(
            select(AICodeRecord).where(AICodeRecord.event_id == "evt-kafka-runtime-1")
        ).scalars().one()
        stored_lines = session.execute(
            select(AICodeLine).where(AICodeLine.record_id == stored_record.id)
        ).scalars().all()
        assert stored_record.diff_content == "print('hello')"
        assert stored_record.lines_added_total == 1
        assert [line.line_content for line in stored_lines] == ["print('hello')"]
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_kafka_consumer_discards_comments_only_payload_after_consumption() -> None:
    """验证只包含注释的事件会在消费阶段被丢弃，不写入数据库。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        _seed_user(session)
        runner = _build_runner()
        payload = _build_ai_payload()
        payload["file"]["path"] = "app/main.py"
        payload["changes"]["added_content"] = "# comment only\n\n    # another comment"
        payload["changes"]["added"] = 2
        message = SimpleNamespace(
            topic="code-events",
            partition=0,
            offset=15,
            value={"event": "ai.code", "body": payload},
        )

        assert runner.process_message(message) is True

        records = session.execute(
            select(AICodeRecord).where(AICodeRecord.event_id == "evt-kafka-runtime-1")
        ).scalars().all()
        assert records == []
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_kafka_consumer_discards_excluded_file_after_consumption() -> None:
    """验证命中文档扩展名的事件会在消费阶段被丢弃。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        _seed_user(session)
        runner = _build_runner()
        payload = _build_ai_payload()
        payload["file"]["path"] = "docs/ai-change.md"
        message = SimpleNamespace(
            topic="code-events",
            partition=0,
            offset=16,
            value={"event": "ai.code", "body": payload},
        )

        assert runner.process_message(message) is True

        records = session.execute(
            select(AICodeRecord).where(AICodeRecord.event_id == "evt-kafka-runtime-1")
        ).scalars().all()
        assert records == []
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_kafka_consumer_process_git_message_persists_commit() -> None:
    """验证 Git commit 消息消费后会写入提交统计。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        runner = _build_runner()
        message = SimpleNamespace(
            topic="code-events",
            partition=1,
            offset=20,
            value={"event": "git.commit", "body": _build_git_payload()},
        )

        assert runner.process_message(message) is True

        stored_commit = session.execute(
            select(CommitStat).where(CommitStat.commit_url.like("%abc123"))
        ).scalars().one()
        assert stored_commit.message == "feat: add print"
        assert stored_commit.additions == 1
        assert stored_commit.diff_content == "--- a/app/main.py\n+++ b/app/main.py\n+print('hello')"
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_kafka_consumer_process_message_treats_duplicate_as_success() -> None:
    """验证重复 AI 事件会被当作幂等成功处理。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        _seed_user(session)
        runner = _build_runner()
        message = SimpleNamespace(
            topic="code-events",
            partition=0,
            offset=13,
            value={"event": "ai.code", "body": _build_ai_payload()},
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


def test_kafka_consumer_deduplicates_same_content_with_different_event_id_in_window() -> None:
    """验证 5 分钟内内容相同但 event_id 不同的 AI 事件只入库一次。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        _seed_user(session)
        runner = _build_runner()
        first_payload = _build_ai_payload()
        second_payload = _build_ai_payload()
        second_payload["event_id"] = "evt-kafka-runtime-duplicate-content"
        second_payload["timestamp"] = "2026-03-12T07:24:53.950Z"
        first_message = SimpleNamespace(
            topic="code-events",
            partition=0,
            offset=41,
            value={"event": "ai.code", "body": first_payload},
        )
        second_message = SimpleNamespace(
            topic="code-events",
            partition=0,
            offset=42,
            value={"event": "ai.code", "body": second_payload},
        )

        assert runner.process_message(first_message) is True
        assert runner.process_message(second_message) is True

        records = session.execute(select(AICodeRecord)).scalars().all()
        assert len(records) == 1
        assert records[0].event_id == "evt-kafka-runtime-1"
        assert records[0].dedup_fingerprint
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_kafka_consumer_keeps_same_content_outside_dedup_window() -> None:
    """验证超过 5 分钟窗口的相同内容 AI 事件会保留为独立记录。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        _seed_user(session)
        runner = _build_runner()
        first_payload = _build_ai_payload()
        second_payload = _build_ai_payload()
        second_payload["event_id"] = "evt-kafka-runtime-later-content"
        second_payload["timestamp"] = "2026-03-12T07:27:54.950Z"
        first_message = SimpleNamespace(
            topic="code-events",
            partition=0,
            offset=43,
            value={"event": "ai.code", "body": first_payload},
        )
        second_message = SimpleNamespace(
            topic="code-events",
            partition=0,
            offset=44,
            value={"event": "ai.code", "body": second_payload},
        )

        assert runner.process_message(first_message) is True
        assert runner.process_message(second_message) is True

        records = session.execute(
            select(AICodeRecord).order_by(AICodeRecord.timestamp)
        ).scalars().all()
        assert [record.event_id for record in records] == [
            "evt-kafka-runtime-1",
            "evt-kafka-runtime-later-content",
        ]
        assert records[0].dedup_fingerprint == records[1].dedup_fingerprint
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_kafka_consumer_process_message_archives_failed_message_without_blocking(
    tmp_path: Path,
) -> None:
    """验证失败消息会被归档，避免阻塞消费位点。"""
    runner = _build_runner(failed_messages_dir=str(tmp_path))
    message = SimpleNamespace(
        topic="code-events",
        partition=0,
        offset=21,
        key=b"evt-kafka-runtime-bad",
        value={"event": "git.commit", "body": "invalid-payload"},
    )

    assert runner.process_message(message) is True

    archived_files = list(tmp_path.glob("*.jsonl"))
    assert len(archived_files) == 1
    archived_lines = archived_files[0].read_text(encoding="utf-8").splitlines()
    assert len(archived_lines) == 1
    archived_payload = json.loads(archived_lines[0])
    assert archived_payload["message"]["offset"] == 21
    assert archived_payload["message"]["value"]["body"] == "invalid-payload"


def test_kafka_consumer_run_commits_failed_message_after_archiving(tmp_path: Path) -> None:
    """验证失败消息落盘后仍会提交 offset，而不是回退重试。"""

    class FakeConsumer:
        """用于校验消费循环提交行为的替身。"""

        def __init__(self, message: SimpleNamespace) -> None:
            """初始化轮询结果和提交记录。"""
            self._message = message
            self._poll_count = 0
            self.committed: dict[object, object] | None = None
            self.seek_calls: list[tuple[object, int]] = []
            self.closed = False

        def poll(self, timeout_ms: int, max_records: int) -> dict[tuple[str, int], list[SimpleNamespace]]:
            """首次返回一条消息，随后停止消费循环。"""
            del timeout_ms, max_records
            self._poll_count += 1
            if self._poll_count > 1:
                runner._stop_event.set()
                return {}
            if self._message is None:
                return {}
            message = self._message
            self._message = None
            return {("code-events", 0): [message]}

        def commit(self, payload: dict[object, object]) -> None:
            """记录提交的 offset。"""
            self.committed = payload

        def seek(self, topic_partition: object, offset: int) -> None:
            """记录是否发生回退。"""
            self.seek_calls.append((topic_partition, offset))

        def close(self) -> None:
            """模拟关闭消费者。"""
            self.closed = True

    runner = _build_runner(failed_messages_dir=str(tmp_path))
    message = SimpleNamespace(
        topic="code-events",
        partition=0,
        offset=34,
        value={"event": "git.commit", "body": "invalid-payload"},
    )
    consumer = FakeConsumer(message)
    runner._consumer_factory = lambda **kwargs: consumer

    runner._run()

    assert consumer.committed is not None
    metadata = consumer.committed[_SimpleTopicPartition("code-events", 0)]
    assert metadata.offset == 35
    assert consumer.seek_calls == []
    assert list(tmp_path.glob("*.jsonl"))


def test_kafka_consumer_run_continues_when_offset_commit_fails(tmp_path: Path) -> None:
    """验证 offset 提交失败不会导致消费线程退出。"""

    class FakeConsumer:
        """首次提交失败，随后继续返回下一条消息。"""

        def __init__(self, messages: list[SimpleNamespace]) -> None:
            """初始化待消费消息和提交记录。"""
            self._messages = list(messages)
            self.commit_calls = 0
            self.committed_offsets: list[int] = []

        def poll(self, timeout_ms: int, max_records: int) -> dict[tuple[str, int], list[SimpleNamespace]]:
            """逐条返回消息，消费完后停止循环。"""
            del timeout_ms, max_records
            if not self._messages:
                runner._stop_event.set()
                return {}
            return {("code-events", 0): [self._messages.pop(0)]}

        def commit(self, payload: dict[object, object]) -> None:
            """首次模拟 Kafka rebalance 导致提交失败。"""
            self.commit_calls += 1
            if self.commit_calls == 1:
                raise RuntimeError("consumer is not part of an active group")
            metadata = next(iter(payload.values()))
            self.committed_offsets.append(metadata.offset)

        def close(self) -> None:
            """模拟关闭消费者。"""

    runner = _build_runner(failed_messages_dir=str(tmp_path))
    messages = [
        SimpleNamespace(
            topic="code-events",
            partition=0,
            offset=10,
            value={"event": "git.commit", "body": "invalid-payload-1"},
        ),
        SimpleNamespace(
            topic="code-events",
            partition=0,
            offset=11,
            value={"event": "git.commit", "body": "invalid-payload-2"},
        ),
    ]
    consumer = FakeConsumer(messages)
    runner._consumer_factory = lambda **kwargs: consumer

    runner._run()

    assert consumer.commit_calls == 2
    assert consumer.committed_offsets == [12]
    archived_lines = [
        line
        for path in tmp_path.glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    assert len(archived_lines) == 2


def test_lifespan_starts_and_stops_ai_code_event_consumer(monkeypatch) -> None:
    """验证应用生命周期会启动并关闭共享 Topic 消费器。"""

    class FakeRunner:
        """记录生命周期调用顺序。"""

        def __init__(self) -> None:
            """初始化调用计数。"""
            self.started = 0
            self.stopped = 0

        def start(self) -> None:
            """记录启动次数。"""
            self.started += 1

        def stop(self) -> None:
            """记录停止次数。"""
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
    """验证提交 offset 时兼容旧版 OffsetAndMetadata 签名。"""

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
            """记录 offset 和 metadata。"""
            self.offset = offset
            self.metadata = metadata

    runner = _build_runner()
    consumer = FakeConsumer()
    message = SimpleNamespace(topic="code-events", partition=0, offset=12)

    runner._commit_message(
        consumer,
        topic_partition_cls=lambda topic, partition: (topic, partition),
        offset_and_metadata_cls=LegacyOffsetAndMetadata,
        message=message,
    )

    assert consumer.committed is not None
    metadata = consumer.committed[("code-events", 0)]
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
            """记录 offset、metadata 和 leader_epoch。"""
            self.offset = offset
            self.metadata = metadata
            self.leader_epoch = leader_epoch

    runner = _build_runner()
    consumer = FakeConsumer()
    message = SimpleNamespace(topic="code-events", partition=0, offset=8)

    runner._commit_message(
        consumer,
        topic_partition_cls=lambda topic, partition: (topic, partition),
        offset_and_metadata_cls=ModernOffsetAndMetadata,
        message=message,
    )

    assert consumer.committed is not None
    metadata = consumer.committed[("code-events", 0)]
    assert metadata.offset == 9
    assert metadata.metadata is None
    assert metadata.leader_epoch == -1
