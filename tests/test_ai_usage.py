"""Tests for employee AI usage aggregation and session detail features."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import Department, User
from app.domain.ai_usage import service as ai_usage_service
from app.domain.ai_usage.client import LangfuseClient, LangfuseUnavailableError


@pytest.fixture
def db_session(tmp_path: Path) -> Session:
    """创建隔离的测试数据库会话。"""
    db_path = tmp_path / "test_ai_usage.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    testing_session_local = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    session = testing_session_local()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _make_trace(
    timestamp: str,
    session_id: str,
    input_content: str,
    *,
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
    output_content: str | None = None,
) -> dict[str, Any]:
    """构造一条 langfuse trace 的简化结构。"""
    return {
        "timestamp": timestamp,
        "sessionId": session_id,
        "tags": tags or [],
        "input": {"role": "user", "content": input_content},
        "output": {"role": "assistant", "content": output_content or "ok"},
        "metadata": metadata or {},
    }


def _build_sample_traces() -> list[dict[str, Any]]:
    """构造 19 条 traces：3 个会话、4 个 skill tag。"""
    traces: list[dict[str, Any]] = []

    # 会话 A：8 条，最早的会话，其中 3 条带 skill:code-review。
    for index in range(8):
        traces.append(
            _make_trace(
                f"2026-08-01T01:{index:02d}:00.000Z",
                "sess-a",
                f"A message {index}",
                tags=["skill:code-review"] if index < 3 else [],
                metadata={"turn_number": str(index + 1), "git_branch": "main"} if index % 2 == 0 else {"turn_number": str(index + 1)},
            )
        )

    # 会话 B：6 条，其中 1 条带 skill:refactor。
    for index in range(6):
        traces.append(
            _make_trace(
                f"2026-08-02T02:{index:02d}:00.000Z",
                "sess-b",
                f"B message {index}",
                tags=["skill:refactor"] if index == 1 else [],
                metadata={"turn_number": str(index + 1), "git_branch": "feature/x"} if index == 0 else {"turn_number": str(index + 1)},
            )
        )

    # 会话 C：5 条，最新的会话，无 skill。
    for index in range(5):
        traces.append(
            _make_trace(
                f"2026-08-03T03:{index:02d}:00.000Z",
                "sess-c",
                f"C message {index}",
            )
        )

    return traces


def _seed_user(db_session: Session, *, worker_id: str | None = "001508") -> tuple[int, int]:
    department = Department(name="研发中心", parent_id=None, path="1/")
    db_session.add(department)
    db_session.flush()
    user = User(name="Alice", worker_id=worker_id, password_hash="hashed", status="active", department_id=department.id)
    db_session.add(user)
    db_session.commit()
    return user.id, department.id


def test_get_user_ai_usage_aggregation(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """验证聚合统计、覆盖率、会话排序与 input 预览。"""
    user_id, department_id = _seed_user(db_session)
    monkeypatch.setattr(LangfuseClient, "fetch_user_traces", lambda self, **kwargs: _build_sample_traces())

    result = ai_usage_service.get_user_ai_usage(
        db_session,
        user_id=user_id,
        start_date=date(2026, 8, 1),
        end_date=date(2026, 8, 4),
        is_admin=True,
    )

    assert result["has_data"] is True
    assert result["user"] == {
        "id": user_id,
        "name": "Alice",
        "worker_id": "001508",
        "department": {"id": department_id, "name": "研发中心"},
    }
    assert result["period"] == {"start_date": "2026-08-01", "end_date": "2026-08-04"}
    assert result["summary"] == {"conversation_count": 19, "session_count": 3, "skill_call_count": 4}

    coverage = result["skill_coverage"]
    assert coverage["sessions_with_skill"] == 2
    assert coverage["total_sessions"] == 3
    assert coverage["session_coverage"] == pytest.approx(0.6667, abs=0.0001)
    assert coverage["turns_with_skill"] == 4
    assert coverage["total_turns"] == 19
    assert coverage["turn_coverage"] == pytest.approx(0.2105, abs=0.0001)
    assert coverage["skills_used"] == [
        {"name": "code-review", "count": 3},
        {"name": "refactor", "count": 1},
    ]

    sessions = result["sessions"]
    assert [item["session_id"] for item in sessions] == ["sess-c", "sess-b", "sess-a"]
    assert sessions[0]["turn_count"] == 5
    assert sessions[0]["git_branch"] == ""
    assert sessions[0]["skills"] == []
    assert sessions[0]["started_at"] == "2026-08-03T03:00:00.000Z"
    assert sessions[0]["first_input_preview"] == "C message 0"
    assert sessions[1]["turn_count"] == 6
    assert sessions[1]["git_branch"] == "feature/x"
    assert sessions[1]["skills"] == ["refactor"]
    assert sessions[2]["turn_count"] == 8
    assert sessions[2]["git_branch"] == "main"
    assert sessions[2]["skills"] == ["code-review"]
    assert sessions[2]["first_input_preview"] == "A message 0"


def test_get_user_ai_usage_hides_input_preview_for_non_admin(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """验证非管理员调用时 input 预览为空字符串。"""
    user_id, _ = _seed_user(db_session)
    monkeypatch.setattr(LangfuseClient, "fetch_user_traces", lambda self, **kwargs: _build_sample_traces())

    result = ai_usage_service.get_user_ai_usage(
        db_session,
        user_id=user_id,
        start_date=date(2026, 8, 1),
        end_date=date(2026, 8, 4),
        is_admin=False,
    )

    assert result["has_data"] is True
    assert all(item["first_input_preview"] == "" for item in result["sessions"])


def test_get_user_ai_usage_worker_id_missing_returns_empty(db_session: Session) -> None:
    """验证未绑定工号的用户返回空结构。"""
    user_id, department_id = _seed_user(db_session, worker_id=None)

    result = ai_usage_service.get_user_ai_usage(
        db_session,
        user_id=user_id,
        start_date=date(2026, 8, 1),
        end_date=date(2026, 8, 4),
        is_admin=True,
    )

    assert result["has_data"] is False
    assert result["summary"] == {"conversation_count": 0, "session_count": 0, "skill_call_count": 0}
    assert result["skill_coverage"]["skills_used"] == []
    assert result["skill_coverage"]["session_coverage"] == 0
    assert result["sessions"] == []
    assert result["user"]["department"]["id"] == department_id
    assert result["period"] == {"start_date": "2026-08-01", "end_date": "2026-08-04"}


def test_get_user_ai_usage_invalid_worker_id_returns_empty(db_session: Session) -> None:
    """验证不合法工号同样返回空结构。"""
    user_id, _ = _seed_user(db_session, worker_id="abc")

    result = ai_usage_service.get_user_ai_usage(
        db_session,
        user_id=user_id,
        start_date=date(2026, 8, 1),
        end_date=date(2026, 8, 4),
        is_admin=True,
    )

    assert result["has_data"] is False
    assert result["sessions"] == []


def test_get_user_ai_usage_langfuse_unavailable_returns_empty(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """验证 Langfuse 服务不可用时返回空结构而不抛异常。"""

    def _raise_unavailable(self: LangfuseClient, **kwargs: Any) -> list[dict[str, Any]]:
        raise LangfuseUnavailableError("connection refused")

    user_id, _ = _seed_user(db_session)
    monkeypatch.setattr(LangfuseClient, "fetch_user_traces", _raise_unavailable)

    result = ai_usage_service.get_user_ai_usage(
        db_session,
        user_id=user_id,
        start_date=date(2026, 8, 1),
        end_date=date(2026, 8, 4),
        is_admin=True,
    )

    assert result["has_data"] is False
    assert result["sessions"] == []
    assert result["summary"]["conversation_count"] == 0


def test_get_user_ai_usage_user_not_found_raises(db_session: Session) -> None:
    """验证不存在的用户抛出 ValueError。"""
    with pytest.raises(ValueError, match="user_not_found"):
        ai_usage_service.get_user_ai_usage(
            db_session,
            user_id=999999,
            start_date=date(2026, 8, 1),
            end_date=date(2026, 8, 4),
            is_admin=True,
        )


def _build_client(db_session: Session, *, is_admin: bool) -> TestClient:
    from app.api.dependencies import get_current_user, get_db_session

    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: User(
        id=1 if is_admin else 2,
        status="active",
        is_admin=is_admin,
        password_hash="hashed",
    )
    return TestClient(app)


def test_ai_usage_routes(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """验证聚合接口返回结构与详情接口的管理员权限。"""
    user_id, _ = _seed_user(db_session)
    monkeypatch.setattr(LangfuseClient, "fetch_user_traces", lambda self, **kwargs: _build_sample_traces())
    today = date.today()
    start_date = (today - timedelta(days=3)).isoformat()
    end_date = today.isoformat()

    admin_client = _build_client(db_session, is_admin=True)
    response = admin_client.get(f"/users/{user_id}/ai-usage", params={"start_date": start_date, "end_date": end_date})
    assert response.status_code == 200
    payload = response.json()
    assert payload["has_data"] is True
    assert payload["summary"]["conversation_count"] == 19
    assert payload["summary"]["session_count"] == 3
    assert [item["session_id"] for item in payload["sessions"]] == ["sess-c", "sess-b", "sess-a"]

    # 会话详情接口：非管理员返回 403。
    non_admin_client = _build_client(db_session, is_admin=False)
    detail_response = non_admin_client.get(
        f"/users/{user_id}/ai-usage/sessions/sess-a",
        params={"start_date": start_date, "end_date": end_date},
    )
    assert detail_response.status_code == 403

    # 会话详情接口：管理员可访问。
    admin_detail_response = admin_client.get(
        f"/users/{user_id}/ai-usage/sessions/sess-a",
        params={"start_date": start_date, "end_date": end_date},
    )
    assert admin_detail_response.status_code == 200
    detail_data = admin_detail_response.json()
    assert detail_data["session_id"] == "sess-a"
    assert detail_data["git_branch"] == "main"
    assert detail_data["started_at"] == "2026-08-01T01:00:00.000Z"
    assert len(detail_data["turns"]) == 8


def test_ai_usage_route_user_not_found(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """验证查询不存在的用户返回 404。"""
    monkeypatch.setattr(LangfuseClient, "fetch_user_traces", lambda self, **kwargs: [])
    today = date.today()
    start_date = (today - timedelta(days=3)).isoformat()
    end_date = today.isoformat()

    admin_client = _build_client(db_session, is_admin=True)
    response = admin_client.get("/users/999999/ai-usage", params={"start_date": start_date, "end_date": end_date})
    assert response.status_code == 404


def test_get_user_ai_session_detail(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    """验证会话详情：turns 顺序、turn_number 解析与两种 input 形态提取。"""
    user_id, _ = _seed_user(db_session)
    traces = [
        _make_trace(
            "2026-08-03T06:50:00.000Z",
            "sess-1",
            "hello one",
            tags=["skill:code-review"],
            metadata={"turn_number": "1", "git_branch": "main"},
        ),
        {
            "timestamp": "2026-08-03T06:51:00.000Z",
            "sessionId": "sess-1",
            "tags": [],
            "input": '{"role": "user", "content": "hello two"}',
            "output": "raw output text",
            "metadata": {"turn_number": "2"},
        },
        _make_trace(
            "2026-08-03T06:52:00.000Z",
            "sess-1",
            "hello three",
            tags=["skill:code-review", "skill:refactor"],
            metadata={"turn_number": "not-a-number"},
        ),
        _make_trace(
            "2026-08-03T06:53:00.000Z",
            "sess-1",
            "hello four",
            metadata={"turn_number": "4"},
        ),
        # 其他会话的 trace 不应出现在结果中。
        _make_trace(
            "2026-08-03T06:54:00.000Z",
            "other-session",
            "ignored",
        ),
    ]
    monkeypatch.setattr(LangfuseClient, "fetch_user_traces", lambda self, **kwargs: traces)

    result = ai_usage_service.get_user_ai_session_detail(
        db_session,
        user_id=user_id,
        session_id="sess-1",
        start_date=date(2026, 8, 1),
        end_date=date(2026, 8, 4),
    )

    assert result["session_id"] == "sess-1"
    assert result["started_at"] == "2026-08-03T06:50:00.000Z"
    assert result["git_branch"] == "main"
    assert result["skills"] == ["code-review", "refactor"]
    assert len(result["turns"]) == 4
    assert [turn["turn_number"] for turn in result["turns"]] == [1, 2, 3, 4]
    assert [turn["timestamp"] for turn in result["turns"]] == [
        "2026-08-03T06:50:00.000Z",
        "2026-08-03T06:51:00.000Z",
        "2026-08-03T06:52:00.000Z",
        "2026-08-03T06:53:00.000Z",
    ]
    # dict 形态 input 提取 content。
    assert result["turns"][0]["input"] == "hello one"
    assert result["turns"][0]["skills"] == ["code-review"]
    # JSON 字符串形态 input 提取 content；无法解析的字符串原样返回。
    assert result["turns"][1]["input"] == "hello two"
    assert result["turns"][1]["output"] == "raw output text"
    # turn_number 解析失败时回退为序号。
    assert result["turns"][2]["turn_number"] == 3
    assert result["turns"][2]["skills"] == ["code-review", "refactor"]


def test_get_user_ai_session_detail_empty_worker_id(db_session: Session) -> None:
    """验证未绑定工号时返回空的 turns 结构。"""
    user_id, _ = _seed_user(db_session, worker_id=None)

    result = ai_usage_service.get_user_ai_session_detail(
        db_session,
        user_id=user_id,
        session_id="sess-1",
        start_date=date(2026, 8, 1),
        end_date=date(2026, 8, 4),
    )

    assert result == {
        "session_id": "sess-1",
        "started_at": "",
        "git_branch": "",
        "skills": [],
        "turns": [],
    }
