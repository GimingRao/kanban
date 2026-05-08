from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.models import AuthSession, CommitStat, User
from app.domain.auth.security import (
    generate_session_token,
    hash_password,
    hash_session_token,
    verify_password,
)
from app.domain.users.service import (
    bind_user_worker_id,
    bind_user_worker_profile,
    normalize_worker_id,
    update_user_from_worker_profile,
)
from app.utils import Normalizer, to_app_timezone


DEFAULT_PASSWORD = "123456"
ACTIVE_USER_STATUS = "active"
SESSION_COOKIE_NAME = "kanban_session"
SESSION_TTL_DAYS = 7
LOGIN_CANDIDATE_LIMIT = 100


@dataclass(slots=True)
class LoginResult:
    """封装登录结果，便于接口层设置 cookie。"""

    user: User
    session_token: str
    created: bool


@dataclass(slots=True)
class LoginResolution:
    """封装登录分流结果。"""

    worker_id: str


@dataclass(slots=True)
class SessionUserResult:
    """封装 session 解析结果。"""

    user: User | None
    auth_session: AuthSession | None


@dataclass(slots=True)
class SessionAuthContext:
    """封装请求鉴权阶段需要的轻量用户上下文。"""

    user_id: int | None
    status: str | None
    worker_id: str | None


def normalize_login_email(email: str | None) -> str | None:
    """统一邮箱标准化逻辑。"""
    return Normalizer.email(email)


def login_with_worker_id(
    session: Session,
    *,
    worker_id: str,
    password: str,
) -> LoginResult | LoginResolution:
    """按工号登录，未绑定工号时返回分流结果。"""
    normalized_worker_id = normalize_worker_id(worker_id)
    if not normalized_worker_id:
        raise ValueError("invalid_worker_id")

    user = session.execute(select(User).where(User.worker_id == normalized_worker_id)).scalars().first()
    if user is None:
        return LoginResolution(worker_id=normalized_worker_id)

    if user.status != ACTIVE_USER_STATUS:
        raise ValueError("unauthorized")

    if not user.password_hash:
        if password != DEFAULT_PASSWORD:
            raise ValueError("invalid_credentials")
    elif not verify_password(password, user.password_hash):
        raise ValueError("invalid_credentials")

    user.last_login_at = datetime.utcnow()
    session_token = create_session(session, user)
    session.flush()
    return LoginResult(user=user, session_token=session_token, created=False)


def search_login_candidates(
    session: Session,
    *,
    query: str | None,
    limit: int = 20,
) -> list[dict[str, object]]:
    """搜索尚未绑定工号的历史账号，并附带提交统计。"""
    normalized_query = Normalizer.optional_string(query)
    normalized_limit = max(1, min(limit, LOGIN_CANDIDATE_LIMIT))
    if not normalized_query:
        return []

    lowered_query = normalized_query.lower()
    email_expr = func.lower(func.coalesce(User.email, ""))
    git_name_expr = func.lower(func.coalesce(User.git_name, ""))
    name_expr = func.lower(func.coalesce(User.name, ""))

    commit_stats_subquery = (
        select(
            CommitStat.user_id.label("user_id"),
            func.count(CommitStat.id).label("commit_count"),
            func.max(CommitStat.committed_at).label("last_commit_at"),
        )
        .where(CommitStat.is_deleted == False)
        .group_by(CommitStat.user_id)
        .subquery()
    )
    commit_count_expr = func.coalesce(commit_stats_subquery.c.commit_count, 0)

    ranking = case(
        (email_expr.startswith(lowered_query), 0),
        (git_name_expr.startswith(lowered_query), 1),
        (name_expr.startswith(lowered_query), 2),
        (email_expr.contains(lowered_query), 3),
        (git_name_expr.contains(lowered_query), 4),
        (name_expr.contains(lowered_query), 5),
        else_=6,
    )

    stmt = (
        select(
            User.id,
            User.name,
            User.email,
            User.git_name,
            commit_count_expr.label("commit_count"),
            commit_stats_subquery.c.last_commit_at.label("last_commit_at"),
            ranking.label("search_rank"),
        )
        .outerjoin(commit_stats_subquery, commit_stats_subquery.c.user_id == User.id)
        .where(User.worker_id.is_(None))
        .where(
            or_(
                email_expr.contains(lowered_query),
                git_name_expr.contains(lowered_query),
                name_expr.contains(lowered_query),
            )
        )
        .order_by(ranking.asc(), commit_count_expr.desc(), User.id.asc())
        .limit(normalized_limit)
    )
    rows = session.execute(stmt).all()

    return [
        {
            "id": int(row.id),
            "name": row.name,
            "email": row.email,
            "git_name": row.git_name,
            "has_commits": int(row.commit_count or 0) > 0,
            "commit_count": int(row.commit_count or 0),
            "last_commit_at": _serialize_optional_datetime(row.last_commit_at),
        }
        for row in rows
    ]


def resolve_login(
    session: Session,
    *,
    worker_id: str,
    password: str,
    action: str,
    candidate_user_id: int | None = None,
) -> LoginResult:
    """处理工号登录的认领或新建分流。"""
    normalized_worker_id = normalize_worker_id(worker_id)
    if not normalized_worker_id:
        raise ValueError("invalid_worker_id")

    if action == "claim_existing":
        return _claim_login_candidate(
            session,
            worker_id=normalized_worker_id,
            password=password,
            candidate_user_id=candidate_user_id,
        )
    if action == "create_new":
        return _create_login_user(session, worker_id=normalized_worker_id, password=password)
    raise ValueError("invalid_action")


def create_session(session: Session, user: User) -> str:
    """创建新的服务端会话并返回原始 token。"""
    raw_token = generate_session_token()
    now = datetime.utcnow()
    auth_session = AuthSession(
        user_id=user.id,
        session_token_hash=hash_session_token(raw_token),
        expires_at=now + timedelta(days=SESSION_TTL_DAYS),
        created_at=now,
        last_accessed_at=now,
    )
    session.add(auth_session)
    return raw_token


def get_session_user(session: Session, raw_token: str | None) -> SessionUserResult:
    """根据 cookie 中的 token 查找当前会话用户。"""
    if not raw_token:
        return SessionUserResult(user=None, auth_session=None)

    now = datetime.utcnow()
    auth_session = session.execute(
        select(AuthSession)
        .where(AuthSession.session_token_hash == hash_session_token(raw_token))
        .where(AuthSession.expires_at > now)
    ).scalars().first()
    if auth_session is None:
        return SessionUserResult(user=None, auth_session=None)

    user = session.get(User, auth_session.user_id)
    if user is None:
        return SessionUserResult(user=None, auth_session=None)

    auth_session.last_accessed_at = now
    session.flush()
    return SessionUserResult(user=user, auth_session=auth_session)


def get_session_auth_context(session: Session, raw_token: str | None) -> SessionAuthContext:
    """获取请求鉴权阶段需要的轻量用户上下文。"""
    session_result = get_session_user(session, raw_token)
    user = session_result.user
    if user is None:
        return SessionAuthContext(user_id=None, status=None, worker_id=None)
    return SessionAuthContext(
        user_id=int(user.id),
        status=user.status,
        worker_id=user.worker_id,
    )


def invalidate_session(session: Session, raw_token: str | None) -> None:
    """让当前会话失效。"""
    if not raw_token:
        return
    session.execute(delete(AuthSession).where(AuthSession.session_token_hash == hash_session_token(raw_token)))
    session.flush()


def invalidate_user_sessions(session: Session, user_id: int) -> None:
    """在改密后清理该用户所有历史会话。"""
    session.execute(delete(AuthSession).where(AuthSession.user_id == user_id))
    session.flush()


def change_password(session: Session, *, user: User, old_password: str, new_password: str) -> User:
    """校验旧密码后修改用户密码，并使历史会话失效。"""
    if not verify_password(old_password, user.password_hash):
        raise ValueError("invalid_credentials")
    if old_password == new_password:
        raise ValueError("password_not_changed")

    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    invalidate_user_sessions(session, user.id)
    session.flush()
    return user


def bind_current_user_worker_profile(session: Session, *, user: User, worker_id: str) -> User:
    """为当前登录用户绑定工号，只校验格式与唯一性。"""
    return bind_user_worker_profile(session, user=user, worker_id=worker_id)


def _claim_login_candidate(
    session: Session,
    *,
    worker_id: str,
    password: str,
    candidate_user_id: int | None,
) -> LoginResult:
    """认领未绑定工号的历史账号并直接登录。"""
    if candidate_user_id is None:
        raise ValueError("candidate_not_found")

    _ensure_worker_id_available(session, worker_id)
    user = session.get(User, candidate_user_id)
    if user is None or user.worker_id is not None:
        raise ValueError("candidate_not_found")
    if user.status != ACTIVE_USER_STATUS:
        raise ValueError("unauthorized")

    bind_user_worker_id(session, user=user, worker_id=worker_id)
    update_user_from_worker_profile(session, user, worker_id)
    user.password_hash = hash_password(password)
    user.must_change_password = password == DEFAULT_PASSWORD
    user.last_login_at = datetime.utcnow()
    session_token = create_session(session, user)
    session.flush()
    return LoginResult(user=user, session_token=session_token, created=False)


def _create_login_user(session: Session, *, worker_id: str, password: str) -> LoginResult:
    """创建绑定指定工号的新账号并直接登录。"""
    _ensure_worker_id_available(session, worker_id)

    user = User(
        worker_id=worker_id,
        password_hash=hash_password(password),
        must_change_password=password == DEFAULT_PASSWORD,
        status=ACTIVE_USER_STATUS,
        last_login_at=datetime.utcnow(),
    )
    session.add(user)
    session.flush()
    update_user_from_worker_profile(session, user, worker_id)

    session_token = create_session(session, user)
    session.flush()
    return LoginResult(user=user, session_token=session_token, created=True)


def _ensure_worker_id_available(session: Session, worker_id: str) -> None:
    """确保工号尚未被其他账号占用。"""
    existing = session.execute(select(User.id).where(User.worker_id == worker_id)).scalars().first()
    if existing is not None:
        raise ValueError("worker_id_already_bound")


def _serialize_optional_datetime(value: datetime | None) -> str | None:
    """将可选时间字段转换为应用时区的 ISO 字符串。"""
    normalized_value = to_app_timezone(value)
    if normalized_value is None:
        return None
    return normalized_value.isoformat()
