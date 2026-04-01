"""认证用户信息与个人主页接口测试。"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.domain.auth import service as auth_service

from tests.auth_test_support import auth_client, create_user, db_session, login, seed_profile_data, worker_directory


def test_me_returns_current_user(auth_client, db_session: Session) -> None:
    """登录后访问 me 接口应返回当前用户基础信息。"""
    create_user(db_session, email="alice@example.com", git_name="alice", worker_id="002001")

    login(auth_client, worker_id="002001")
    response = auth_client.get("/api/v1/auth/me")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["email"] == "alice@example.com"
    assert data["worker_id"] == "002001"
    assert data["has_bound_worker_profile"] is True


def test_me_requires_login(auth_client) -> None:
    """未登录访问 me 接口应返回未授权。"""
    response = auth_client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_me_profile_returns_personal_homepage_payload(auth_client, db_session: Session) -> None:
    """个人主页接口应返回邮箱、工号、部门、提交和 AI 记录摘要。"""
    seed_profile_data(db_session, email="raoyu@example.com")

    login(auth_client, worker_id="001508")
    response = auth_client.get(
        "/api/v1/auth/me/profile",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["email"] == "raoyu@example.com"
    assert data["worker_id"] == "001508"
    assert data["git_name"] == "raoyu"
    assert data["department"] == "平台开发部"
    assert data["period"] == {"start_date": "2026-02-01", "end_date": "2026-02-28"}
    assert data["summary"]["commits"] == 3
    assert len(data["recent_commits"]) == 3
    assert len(data["recent_ai_records"]) == 2
