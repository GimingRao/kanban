"""认证登录接口测试。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import AuthSession, CommitStat, Repo, User
from app.domain.auth import service as auth_service
from app.domain.auth.security import verify_password

from tests.auth_test_support import auth_client, create_user, db_session, worker_directory


def test_login_with_bound_worker_id_success(auth_client, db_session: Session) -> None:
    """已绑定工号的用户使用正确密码应可直接登录。"""
    create_user(db_session, email="alice@example.com", git_name="alice", worker_id="002001")

    response = auth_client.post(
        "/api/v1/auth/login",
        json={"worker_id": "002001", "password": auth_service.DEFAULT_PASSWORD},
    )
    assert response.status_code == 200
    payload = response.json()["data"]

    user = db_session.execute(select(User).where(User.worker_id == "002001")).scalars().one()
    sessions = db_session.execute(select(AuthSession).where(AuthSession.user_id == user.id)).scalars().all()

    assert payload["worker_id"] == "002001"
    assert payload["email"] == "alice@example.com"
    assert payload["created"] is False
    assert payload["has_bound_worker_profile"] is True
    assert response.cookies.get(auth_service.SESSION_COOKIE_NAME)
    assert len(sessions) == 1


def test_login_rejects_wrong_password(auth_client, db_session: Session) -> None:
    """密码错误时应返回统一认证错误码。"""
    create_user(db_session, email="alice@example.com", worker_id="002001", password="654321")

    response = auth_client.post(
        "/api/v1/auth/login",
        json={"worker_id": "002001", "password": auth_service.DEFAULT_PASSWORD},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "INVALID_CREDENTIALS"


def test_login_rejects_invalid_worker_id(auth_client) -> None:
    """非法工号格式应返回统一错误码。"""
    response = auth_client.post(
        "/api/v1/auth/login",
        json={"worker_id": "abc123", "password": auth_service.DEFAULT_PASSWORD},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_WORKER_ID"


def test_login_returns_resolution_when_worker_id_unbound(auth_client) -> None:
    """未绑定任何账号的工号登录时应进入认领或新建分流。"""
    response = auth_client.post(
        "/api/v1/auth/login",
        json={"worker_id": "001508", "password": auth_service.DEFAULT_PASSWORD},
    )
    assert response.status_code == 409
    payload = response.json()

    assert payload["code"] == "LOGIN_RESOLUTION_REQUIRED"
    assert payload["data"]["worker_id"] == "001508"


def test_search_login_candidates_only_returns_unbound_users_with_commit_stats(
    auth_client,
    db_session: Session,
) -> None:
    """候选搜索只应返回未绑定工号账号，并附带提交统计。"""
    candidate = create_user(db_session, email="alice@example.com", git_name="alice", name="Alice")
    create_user(db_session, email="alice.bound@example.com", git_name="alice-bound", name="Alice Bound", worker_id="002001")
    repo = Repo(repo_key="candidate-repo", name="Candidate Repo", web_url="https://example.com/candidate")
    db_session.add(repo)
    db_session.flush()

    db_session.add(
        CommitStat(
            repo_id=repo.id,
            user_id=candidate.id,
            commit_url="candidate-sha-1",
            patch_fingerprint="candidate-fp-1",
            committed_at=datetime(2026, 3, 23, 9, 12, 0),
            additions=10,
            files_changed=1,
            message="feat: candidate",
            diff_content="",
            ai_generated_lines=0,
        )
    )
    db_session.commit()

    response = auth_client.get("/api/v1/auth/login/candidates", params={"query": "alice", "limit": 20})
    assert response.status_code == 200
    items = response.json()["data"]["items"]

    assert len(items) == 1
    assert items[0]["id"] == candidate.id
    assert items[0]["has_commits"] is True
    assert items[0]["commit_count"] == 1
    assert items[0]["last_commit_at"] == "2026-03-23T17:12:00+08:00"


def test_resolve_login_claim_existing_success(auth_client, db_session: Session) -> None:
    """认领历史账号后应写入工号、更新密码并直接登录。"""
    candidate = create_user(
        db_session,
        email="legacy@example.com",
        git_name="legacy-user",
        name="Legacy User",
        password="old-pass",
    )

    response = auth_client.post(
        "/api/v1/auth/login/resolve",
        json={
            "worker_id": "001508",
            "password": "654321",
            "action": "claim_existing",
            "candidate_user_id": candidate.id,
        },
    )
    assert response.status_code == 200
    payload = response.json()["data"]

    db_session.refresh(candidate)
    assert candidate.worker_id == "001508"
    assert candidate.name == "饶宇"
    assert candidate.department is not None
    assert candidate.department.name == "平台开发部"
    assert verify_password("654321", candidate.password_hash)
    assert payload["name"] == "饶宇"
    assert payload["department"] == "平台开发部"
    assert payload["created"] is False
    assert response.cookies.get(auth_service.SESSION_COOKIE_NAME)


def test_resolve_login_create_new_success(auth_client, db_session: Session) -> None:
    """直接新建账号后应写入工号并直接登录。"""
    response = auth_client.post(
        "/api/v1/auth/login/resolve",
        json={
            "worker_id": "900000123",
            "password": "654321",
            "action": "create_new",
        },
    )
    assert response.status_code == 200
    payload = response.json()["data"]

    user = db_session.execute(select(User).where(User.worker_id == "900000123")).scalars().one()
    assert payload["id"] == user.id
    assert payload["created"] is True
    assert payload["status"] == auth_service.ACTIVE_USER_STATUS
    assert payload["name"] == "长工号用户"
    assert payload["department"] == "后端组"
    assert user.name == "长工号用户"
    assert user.department is not None
    assert user.department.name == "后端组"
    assert verify_password("654321", user.password_hash)


def test_resolve_login_rejects_missing_candidate(auth_client) -> None:
    """认领不存在的历史账号时应返回 404。"""
    response = auth_client.post(
        "/api/v1/auth/login/resolve",
        json={
            "worker_id": "001508",
            "password": "654321",
            "action": "claim_existing",
            "candidate_user_id": 999,
        },
    )
    assert response.status_code == 404
    assert response.json()["code"] == "CANDIDATE_NOT_FOUND"


def test_resolve_login_rejects_already_bound_worker_id(auth_client, db_session: Session) -> None:
    """分流确认时如果工号已被占用，应返回统一错误码。"""
    create_user(db_session, email="owner@example.com", worker_id="001508")

    response = auth_client.post(
        "/api/v1/auth/login/resolve",
        json={
            "worker_id": "001508",
            "password": "654321",
            "action": "create_new",
        },
    )
    assert response.status_code == 400
    assert response.json()["code"] == "WORKER_ID_ALREADY_BOUND"
