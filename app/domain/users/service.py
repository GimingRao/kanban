from __future__ import annotations

import logging
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.models import Department, Repo, User
from app.domain.users.worker_directory import WorkerProfile, get_worker_directory
from app.utils import Normalizer

logger = logging.getLogger(__name__)
_WORKER_ID_PATTERN = re.compile(r"^(?:\d{6}|9\d+)$")
_MAX_WORKER_PROFILE_SEARCH_LIMIT = 100


def resolve_repo(
    session: Session,
    *,
    repo_key: str | None,
    repo_url: str | None = None,
) -> Repo | None:
    """按仓库 URL 优先解析仓库实体，未命中时再创建。"""
    normalized_key = Normalizer.optional_string(repo_key)
    normalized_url = Normalizer.repo_url(repo_url)

    if normalized_url:
        stmt = select(Repo).where(func.lower(Repo.web_url) == normalized_url.lower())
        repo = session.execute(stmt).scalars().first()
        if repo is not None:
            _sync_repo_key(repo, normalized_key)
            return repo

    if not normalized_key:
        return None

    repo = Repo(repo_key=normalized_key, name=normalized_key, web_url=normalized_url)
    session.add(repo)
    session.flush()
    return repo


def resolve_user(
    session: Session,
    *,
    git_name: str | None,
    email: str | None,
    worker_id: str | None = None,
) -> User:
    """统一用户识别入口，优先 email，其次 git_name，最后创建。"""
    normalized_email = Normalizer.email(email)
    normalized_git_name = Normalizer.optional_string(git_name)
    resolved_worker_id = _resolve_worker_id(worker_id, normalized_email)
    worker_profile = get_worker_directory().get(resolved_worker_id) if resolved_worker_id else None

    user = None
    if normalized_email:
        stmt = select(User).where(func.lower(User.email) == normalized_email)
        user = session.execute(stmt).scalars().first()

    if user is None and normalized_git_name:
        stmt = select(User).where(func.lower(User.git_name) == normalized_git_name.lower())
        user = session.execute(stmt).scalars().first()

    # 当 AI 事件缺少可用邮箱和 git 名称时，优先按合法工号复用已存在用户。
    if user is None and resolved_worker_id:
        stmt = select(User).where(User.worker_id == resolved_worker_id)
        user = session.execute(stmt).scalars().first()

    # 工号命中飞书目录但事件未携带邮箱时，回填飞书邮箱继续匹配并用于后续创建。
    if user is None and not normalized_email and worker_profile and worker_profile.email:
        normalized_email = worker_profile.email
        stmt = select(User).where(func.lower(User.email) == normalized_email)
        user = session.execute(stmt).scalars().first()

    if user is None:
        user = User(git_name=normalized_git_name, email=normalized_email)
        session.add(user)
        session.flush()

    if normalized_email and not user.email:
        user.email = normalized_email
    if normalized_git_name and not user.git_name:
        user.git_name = normalized_git_name
    if resolved_worker_id:
        _bind_worker_id(session, user, resolved_worker_id)
        update_user_from_worker_profile(session, user, resolved_worker_id)

    return user


def update_user_from_worker_profile(
    session: Session,
    user: User,
    worker_id: str | None,
) -> User:
    """根据 worker_id 映射补全姓名和部门树。"""
    normalized_worker_id = _normalize_worker_id(worker_id)
    if not normalized_worker_id:
        return user

    profile = get_worker_directory().get(normalized_worker_id)
    if profile is None:
        return user

    if profile.name:
        user.name = profile.name
    if profile.email:
        user.email = profile.email
    if profile.department_path:
        department = _get_or_create_department_tree(session, profile.department_path)
        user.department_id = department.id
    return user


def search_worker_profiles(*, query: str | None, limit: int = 20) -> list[dict[str, Any]]:
    """搜索飞书人员目录并返回前端所需的候选工号资料。"""
    normalized_query = Normalizer.optional_string(query)
    normalized_limit = max(1, min(limit, _MAX_WORKER_PROFILE_SEARCH_LIMIT))
    directory = get_worker_directory()

    if normalized_query is None:
        profiles = list(directory.list_profiles())
        profiles.sort(key=lambda item: item.worker_id)
        return [_serialize_worker_profile(profile) for profile in profiles[:normalized_limit]]

    lowered_query = normalized_query.lower()
    ranked_profiles: list[tuple[int, str, dict[str, Any]]] = []
    for profile in directory.list_profiles():
        search_rank = _get_worker_profile_search_rank(profile, lowered_query)
        if search_rank is None:
            continue
        ranked_profiles.append((search_rank, profile.worker_id, _serialize_worker_profile(profile)))

    ranked_profiles.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in ranked_profiles[:normalized_limit]]


def bind_user_worker_profile(session: Session, *, user: User, worker_id: str) -> User:
    """为用户绑定有效工号，并按飞书目录回填用户资料。"""
    normalized_worker_id = _normalize_worker_id(worker_id)
    if normalized_worker_id is None:
        raise ValueError("invalid_worker_id")

    profile = get_worker_directory().get(normalized_worker_id)
    if profile is None:
        raise ValueError("worker_id_not_found")

    stmt = select(User).where(User.worker_id == normalized_worker_id, User.id != user.id)
    existing = session.execute(stmt).scalars().first()
    if existing is not None:
        raise ValueError("worker_id_already_exists")

    user.worker_id = normalized_worker_id
    update_user_from_worker_profile(session, user, normalized_worker_id)
    session.flush()
    return user


def _resolve_worker_id(worker_id: str | None, email: str | None) -> str | None:
    """解析可信的 worker_id，不合法时按 email 回查人员目录。"""
    normalized_worker_id = _normalize_worker_id(worker_id)
    if normalized_worker_id:
        return normalized_worker_id

    if not email:
        return None

    profile = get_worker_directory().get_by_email(email)
    if profile is None:
        return None
    return profile.worker_id


def _serialize_worker_profile(profile: WorkerProfile) -> dict[str, object]:
    """将目录中的人员资料裁剪为接口输出结构。"""
    return {
        "worker_id": profile.worker_id,
        "name": profile.name,
        "email": profile.email,
        "department_path": list(profile.department_path),
    }


def _get_worker_profile_search_rank(profile: WorkerProfile, lowered_query: str) -> int | None:
    """计算搜索匹配优先级，值越小表示排序越靠前。"""
    if profile.worker_id.lower().startswith(lowered_query):
        return 0
    if profile.name and profile.name.lower().startswith(lowered_query):
        return 1
    if lowered_query in profile.worker_id.lower():
        return 2
    if profile.name and lowered_query in profile.name.lower():
        return 3
    if profile.email and lowered_query in profile.email.lower():
        return 4
    return None


def _bind_worker_id(session: Session, user: User, worker_id: str) -> None:
    """维护 worker_id 的唯一绑定。"""
    if user.worker_id == worker_id:
        return

    stmt = select(User).where(User.worker_id == worker_id)
    existing = session.execute(stmt).scalars().first()
    if existing is not None and existing.id != user.id:
        logger.info(
            "worker_id already bound to another user, keep existing binding worker_id=%s user_id=%s",
            worker_id,
            existing.id,
        )
        return

    user.worker_id = worker_id


def _get_or_create_department_tree(session: Session, department_path: tuple[str, ...]) -> Department:
    """按照从根到叶子的路径逐级查找或创建部门。"""
    parent: Department | None = None
    current: Department | None = None

    for department_name in department_path:
        current = _get_or_create_department_node(session, department_name, parent)
        parent = current

    if current is None:
        raise ValueError("department_path_empty")
    return current


def _get_or_create_department_node(
    session: Session,
    department_name: str,
    parent: Department | None,
) -> Department:
    """在指定父部门下查找或创建当前节点。"""
    normalized_name = department_name.strip()
    stmt = select(Department).where(func.lower(Department.name) == normalized_name.lower())
    if parent is None:
        stmt = stmt.where(Department.parent_id.is_(None))
    else:
        stmt = stmt.where(Department.parent_id == parent.id)

    department = session.execute(stmt).scalars().first()
    if department is not None:
        return department

    department = Department(name=normalized_name, parent=parent, path="pending")
    session.add(department)
    session.flush()
    department.path = f"{department.id}/" if parent is None else f"{parent.path}{department.id}/"
    session.flush()
    return department


def _sync_repo_url(repo: Repo, repo_url: str | None) -> None:
    """在仓库 URL 变化时同步更新。"""
    if repo_url and repo.web_url != repo_url:
        repo.web_url = repo_url


def _sync_repo_key(repo: Repo, repo_key: str | None) -> None:
    """在兼容旧数据时尽量回填缺失的 repo_key。"""
    if repo_key and not repo.repo_key:
        repo.repo_key = repo_key
    if repo_key and not repo.name:
        repo.name = repo_key


def _normalize_worker_id(worker_id: str | None) -> str | None:
    """标准化并校验 worker_id，只接受 6 位数字或 9 开头的纯数字。"""
    normalized = Normalizer.optional_string(worker_id)
    if normalized in {None, "unknown"}:
        return None
    if not _WORKER_ID_PATTERN.fullmatch(normalized):
        return None
    return normalized
