from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.models import User
from app.domain.ai_usage.client import LangfuseClient, LangfuseUnavailableError
from app.domain.users import service as users_service

logger = logging.getLogger(__name__)

UNASSIGNED_DEPARTMENT_NAME = "未分配部门"
FIRST_INPUT_PREVIEW_MAX_CHARS = 50
SKILL_TAG_PREFIX = "skill:"


def get_user_ai_usage(
    session: Session,
    *,
    user_id: int,
    start_date: date,
    end_date: date,
    is_admin: bool,
) -> dict[str, Any]:
    """按日期范围聚合用户在 Langfuse 上的 AI 使用情况。"""
    user = session.get(User, user_id)
    if user is None:
        raise ValueError("user_not_found")

    user_payload = _build_user_payload(user)
    period_payload = {"start_date": start_date.isoformat(), "end_date": end_date.isoformat()}

    normalized_worker_id = users_service.normalize_worker_id(user.worker_id)
    if normalized_worker_id is None:
        return _build_empty_result(user_payload, period_payload)

    traces = _fetch_user_traces(normalized_worker_id, start_date=start_date, end_date=end_date)
    if traces is None:
        return _build_empty_result(user_payload, period_payload)

    summary = _build_summary(traces)
    skill_coverage = _build_skill_coverage(traces, summary)
    sessions = _build_sessions(traces, is_admin=is_admin)
    return {
        "user": user_payload,
        "period": period_payload,
        "summary": summary,
        "skill_coverage": skill_coverage,
        "sessions": sessions,
        "has_data": True,
    }


def get_user_ai_session_detail(
    session: Session,
    *,
    user_id: int,
    session_id: str,
    start_date: date,
    end_date: date,
) -> dict[str, Any]:
    """返回指定用户在某个会话内的逐轮对话详情。"""
    user = session.get(User, user_id)
    if user is None:
        raise ValueError("user_not_found")

    if not user.worker_id:
        return _build_empty_session_detail(session_id)

    traces = _fetch_user_traces(user.worker_id, start_date=start_date, end_date=end_date)
    if traces is None:
        return _build_empty_session_detail(session_id)

    session_traces = [trace for trace in traces if (trace.get("sessionId") or "") == session_id]
    session_traces.sort(key=lambda trace: trace.get("timestamp") or "")

    turns = []
    for index, trace in enumerate(session_traces, start=1):
        metadata = trace.get("metadata") or {}
        raw_turn_number = metadata.get("turn_number")
        turn_number = index
        if raw_turn_number is not None:
            try:
                turn_number = int(raw_turn_number)
            except (TypeError, ValueError):
                pass
        turns.append(
            {
                "turn_number": turn_number,
                "timestamp": trace.get("timestamp"),
                "input": _extract_content(trace.get("input")),
                "output": _extract_content(trace.get("output")),
                "skills": _dedupe(_extract_skill_names(trace.get("tags"))),
            }
        )

    return {
        "session_id": session_id,
        "started_at": session_traces[0].get("timestamp") if session_traces else "",
        "git_branch": _first_non_empty(
            (trace.get("metadata") or {}).get("git_branch") or "" for trace in session_traces
        ),
        "skills": _dedupe(
            name for trace in session_traces for name in _extract_skill_names(trace.get("tags"))
        ),
        "turns": turns,
    }


def _fetch_user_traces(worker_id: str, *, start_date: date, end_date: date) -> list[dict[str, Any]] | None:
    """拉取 Langfuse traces，服务不可用时记录日志并返回 None。"""
    langfuse_config = get_settings().langfuse
    base_url = langfuse_config.base_url if langfuse_config else ""
    api_key = langfuse_config.api_key if langfuse_config else ""

    client = None
    try:
        client = LangfuseClient(base_url=base_url, api_key=api_key)
        return client.fetch_user_traces(user_id=worker_id, start_date=start_date, end_date=end_date)
    except LangfuseUnavailableError as exc:
        logger.warning("Langfuse 不可用，返回空数据 worker_id=%s: %s", worker_id, exc)
        return None
    finally:
        if client is not None:
            client.close()


def _build_user_payload(user: User) -> dict[str, Any]:
    """构造用户信息输出结构。"""
    department = user.department
    return {
        "id": int(user.id),
        "name": user.name or user.git_name,
        "worker_id": user.worker_id,
        "department": {
            "id": int(department.id) if department is not None else None,
            "name": department.name if department is not None else UNASSIGNED_DEPARTMENT_NAME,
        },
    }


def _build_empty_result(user_payload: dict[str, Any], period_payload: dict[str, Any]) -> dict[str, Any]:
    """构造无数据时的空结构。"""
    return {
        "user": user_payload,
        "period": period_payload,
        "summary": {
            "conversation_count": 0,
            "session_count": 0,
            "skill_call_count": 0,
        },
        "skill_coverage": {
            "sessions_with_skill": 0,
            "total_sessions": 0,
            "session_coverage": 0.0,
            "turns_with_skill": 0,
            "total_turns": 0,
            "turn_coverage": 0.0,
            "skills_used": [],
        },
        "sessions": [],
        "has_data": False,
    }


def _build_empty_session_detail(session_id: str) -> dict[str, Any]:
    """构造无数据时的会话空结构。"""
    return {
        "session_id": session_id,
        "started_at": "",
        "git_branch": "",
        "skills": [],
        "turns": [],
    }


def _build_summary(traces: list[dict[str, Any]]) -> dict[str, Any]:
    """聚合总体使用量。"""
    return {
        "conversation_count": len(traces),
        "session_count": len({(trace.get("sessionId") or "") for trace in traces}),
        "skill_call_count": sum(
            1
            for trace in traces
            for _tag in _extract_skill_names(trace.get("tags"))
        ),
    }


def _build_skill_coverage(traces: list[dict[str, Any]], summary: dict[str, Any]) -> dict[str, Any]:
    """聚合 skill 覆盖情况。"""
    traces_by_session: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for trace in traces:
        traces_by_session[trace.get("sessionId") or ""].append(trace)

    sessions_with_skill = sum(
        1
        for session_traces in traces_by_session.values()
        if any(_extract_skill_names(trace.get("tags")) for trace in session_traces)
    )
    total_sessions = summary["session_count"]
    turns_with_skill = sum(
        1 for trace in traces if _extract_skill_names(trace.get("tags"))
    )
    total_turns = summary["conversation_count"]

    skill_counts: dict[str, int] = defaultdict(int)
    for trace in traces:
        for name in _extract_skill_names(trace.get("tags")):
            skill_counts[name] += 1

    skills_used = [{"name": name, "count": count} for name, count in skill_counts.items()]
    skills_used.sort(key=lambda item: (-item["count"], item["name"]))

    return {
        "sessions_with_skill": sessions_with_skill,
        "total_sessions": total_sessions,
        "session_coverage": round(sessions_with_skill / total_sessions, 4) if total_sessions > 0 else 0.0,
        "turns_with_skill": turns_with_skill,
        "total_turns": total_turns,
        "turn_coverage": round(turns_with_skill / total_turns, 4) if total_turns > 0 else 0.0,
        "skills_used": skills_used,
    }


def _build_sessions(traces: list[dict[str, Any]], *, is_admin: bool) -> list[dict[str, Any]]:
    """按会话分组聚合，并按开始时间倒序排列。"""
    traces_by_session: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for trace in traces:
        traces_by_session[trace.get("sessionId") or ""].append(trace)

    sessions = []
    for session_id, session_traces in traces_by_session.items():
        session_traces.sort(key=lambda trace: trace.get("timestamp") or "")
        first_trace = session_traces[0]
        input_content = _extract_content(first_trace.get("input"))
        sessions.append(
            {
                "session_id": session_id,
                "started_at": first_trace.get("timestamp") or "",
                "turn_count": len(session_traces),
                "git_branch": _first_non_empty(
                    (trace.get("metadata") or {}).get("git_branch") or "" for trace in session_traces
                ),
                "skills": _dedupe(
                    name for trace in session_traces for name in _extract_skill_names(trace.get("tags"))
                ),
                "first_input_preview": input_content[:FIRST_INPUT_PREVIEW_MAX_CHARS] if is_admin else "",
            }
        )
    sessions.sort(key=lambda item: item["started_at"], reverse=True)
    return sessions


def _extract_content(value: Any) -> str:
    """提取 trace 的 input/output 文本，兼容 dict 与 JSON 字符串两种形态。"""
    if isinstance(value, dict):
        content = value.get("content")
        return content if isinstance(content, str) else ""
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return value
        if isinstance(parsed, dict):
            content = parsed.get("content")
            return content if isinstance(content, str) else ""
        return value
    return ""


def _extract_skill_names(tags: Any) -> list[str]:
    """从 tags 中提取去掉 skill: 前缀的技能名。"""
    names = []
    for tag in tags or []:
        if isinstance(tag, str) and tag.startswith(SKILL_TAG_PREFIX):
            names.append(tag[len(SKILL_TAG_PREFIX) :])
    return names


def _dedupe(values: Any) -> list[str]:
    """按首次出现顺序去重。"""
    return list(dict.fromkeys(values))


def _first_non_empty(values: Any) -> str:
    """返回序列中第一个非空值，否则返回空字符串。"""
    for value in values:
        if value:
            return value
    return ""
