from __future__ import annotations

import logging
import re

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.models import Department, Repo, User
from app.domain.users.worker_directory import WorkerProfile, get_worker_directory
from app.utils import Normalizer

logger = logging.getLogger(__name__)
_WORKER_ID_PATTERN = re.compile(r"^(?:\d{6}|9\d+)$")
_MAX_WORKER_PROFILE_SEARCH_LIMIT = 100
_REPO_URL_TO_ID_CACHE: dict[str, int] = {}


def resolve_repo(
    session: Session,
    *,
    repo_key: str | None,
    repo_url: str | None = None,
    project_name: str | None = None,
) -> Repo | None:
    """优先按 URL 缓存解析仓库实体，未命中时再按数据库 URL、repo_key 复用。"""
    normalized_key = Normalizer.optional_string(repo_key)
    normalized_url = Normalizer.repo_url(repo_url)
    normalized_project_name = Normalizer.optional_string(project_name)

    repo = _resolve_repo_from_url_cache(session, normalized_url)
    if repo is not None:
        _sync_repo_key(repo, normalized_key)
        _sync_repo_url(repo, normalized_url)
        _sync_project_name(repo, normalized_project_name)
        return repo

    if normalized_url:
        stmt = select(Repo).where(func.lower(Repo.web_url) == normalized_url.lower())
        repo = session.execute(stmt).scalars().first()
        if repo is not None:
            _sync_repo_key(repo, normalized_key)
            _sync_repo_url(repo, normalized_url)
            _sync_project_name(repo, normalized_project_name)
            _refresh_repo_resolution_cache(session)
            return repo

    if normalized_key:
        stmt = select(Repo).where(func.lower(Repo.repo_key) == normalized_key.lower())
        repo = session.execute(stmt).scalars().first()
        if repo is not None:
            _sync_repo_key(repo, normalized_key)
            _sync_repo_url(repo, normalized_url)
            _sync_project_name(repo, normalized_project_name)
            _refresh_repo_resolution_cache(session)
            return repo

    if not normalized_key:
        return None

    repo = Repo(
        repo_key=normalized_key,
        name=normalized_key,
        web_url=normalized_url,
        project_name=normalized_project_name,
    )
    try:
        with session.begin_nested():
            session.add(repo)
            session.flush()
    except IntegrityError:
        stmt = select(Repo).where(func.lower(Repo.repo_key) == normalized_key.lower())
        repo = session.execute(stmt).scalars().first()
        if repo is None:
            raise
        _sync_repo_key(repo, normalized_key)
        _sync_repo_url(repo, normalized_url)
        _sync_project_name(repo, normalized_project_name)

    _refresh_repo_resolution_cache(session)
    return repo


def refresh_repo_resolution_cache(session: Session) -> None:
    """显式刷新仓库 URL 到 repo_id 的解析缓存。"""
    _refresh_repo_resolution_cache(session)


def _resolve_repo_from_url_cache(session: Session, normalized_url: str | None) -> Repo | None:
    """优先通过 URL 缓存解析仓库。"""
    if not normalized_url:
        return None

    if not _REPO_URL_TO_ID_CACHE:
        _refresh_repo_resolution_cache(session)

    repo_id = _REPO_URL_TO_ID_CACHE.get(normalized_url)
    if repo_id is None:
        return None

    stmt = select(Repo).where(Repo.id == repo_id)
    repo = session.execute(stmt).scalars().first()
    if repo is not None:
        return repo

    _refresh_repo_resolution_cache(session)
    repo_id = _REPO_URL_TO_ID_CACHE.get(normalized_url)
    if repo_id is None:
        return None

    stmt = select(Repo).where(Repo.id == repo_id)
    return session.execute(stmt).scalars().first()


def _refresh_repo_resolution_cache(session: Session) -> None:
    """重建并原子替换仓库 URL 解析缓存。"""
    global _REPO_URL_TO_ID_CACHE

    stmt = select(Repo)
    repo_url_to_id: dict[str, int] = {}
    for repo in session.execute(stmt).scalars().all():
        _cache_repo_url(repo_url_to_id, repo.normalized_web_url, repo.id)
        for alias in repo.aliases:
            _cache_repo_url(repo_url_to_id, alias, repo.id)

    _REPO_URL_TO_ID_CACHE = repo_url_to_id


def _cache_repo_url(cache: dict[str, int], repo_url: str | None, repo_id: int) -> None:
    """向 URL 缓存写入标准化后的仓库地址。"""
    if repo_url:
        cache[repo_url] = repo_id


def _clear_repo_resolution_cache() -> None:
    """测试辅助：清空仓库 URL 解析缓存。"""
    _REPO_URL_TO_ID_CACHE.clear()


def _get_repo_resolution_cache_snapshot() -> dict[str, int]:
    """测试辅助：返回当前仓库 URL 解析缓存快照。"""
    return dict(_REPO_URL_TO_ID_CACHE)


# 保持对旧调用方的兼容别名。
refresh_repo_url_cache = refresh_repo_resolution_cache


def resolve_user(
    session: Session,
    *,
    git_name: str | None,
    email: str | None,
    worker_id: str | None = None,
) -> User:
    """统一用户识别入口，优先 email，其次 git_name，最后创建。"""
    normalized_git_name = Normalizer.optional_string(git_name)
    normalized_email = Normalizer.email(email)
    resolved_worker_id = _resolve_worker_id(worker_id, normalized_email)
    worker_profile = _get_worker_profile_by_worker_id(resolved_worker_id)
    if normalized_email is None and worker_profile and worker_profile.email:
        normalized_email = Normalizer.email(worker_profile.email)

    user = None
    if normalized_email:
        stmt = select(User).where(func.lower(User.email) == normalized_email)
        user = session.execute(stmt).scalars().first()

    if user is None and resolved_worker_id:
        stmt = select(User).where(User.worker_id == resolved_worker_id)
        user = session.execute(stmt).scalars().first()

    if user is None and normalized_git_name:
        stmt = select(User).where(func.lower(User.git_name) == normalized_git_name.lower())
        user = session.execute(stmt).scalars().first()

    if user is None:
        user = User(git_name=normalized_git_name, email=normalized_email)
        session.add(user)
        session.flush()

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
    normalized_worker_id = normalize_worker_id(worker_id)
    if normalized_worker_id is None:
        raise ValueError("invalid_worker_id")

    profile = get_worker_directory().get(normalized_worker_id)
    if profile is None:
        raise ValueError("worker_id_not_found")

    bind_user_worker_id(session, user=user, worker_id=normalized_worker_id)
    update_user_from_worker_profile(session, user, normalized_worker_id)
    session.flush()
    return user


def bind_user_worker_id(session: Session, *, user: User, worker_id: str) -> User:
    """为用户绑定工号，只校验工号格式与唯一性。"""
    normalized_worker_id = normalize_worker_id(worker_id)
    if normalized_worker_id is None:
        raise ValueError("invalid_worker_id")

    stmt = select(User).where(User.worker_id == normalized_worker_id, User.id != user.id)
    existing = session.execute(stmt).scalars().first()
    if existing is not None:
        raise ValueError("worker_id_already_exists")

    user.worker_id = normalized_worker_id
    session.flush()
    return user


def normalize_worker_id(worker_id: str | None) -> str | None:
    """标准化并校验工号，只接受 6 位数字或 9 开头的纯数字。"""
    return _normalize_worker_id(worker_id)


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


def _get_worker_profile_by_worker_id(worker_id: str | None) -> WorkerProfile | None:
    """按合法工号查询人员目录，用于补齐邮箱并复用已有用户。"""
    normalized_worker_id = _normalize_worker_id(worker_id)
    if normalized_worker_id is None:
        return None
    return get_worker_directory().get(normalized_worker_id)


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


def _sync_project_name(repo: Repo, project_name: str | None) -> None:
    """仅在仓库尚未设置项目名时回填 project_name。"""
    if project_name and not repo.project_name:
        repo.project_name = project_name


def _normalize_worker_id(worker_id: str | None) -> str | None:
    """标准化并校验 worker_id，只接受 6 位数字或 9 开头的纯数字。"""
    normalized = Normalizer.optional_string(worker_id)
    if normalized in {None, "unknown"}:
        return None
    if not _WORKER_ID_PATTERN.fullmatch(normalized):
        return None
    return normalized
