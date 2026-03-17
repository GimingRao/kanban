from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.models import Department, Repo, User
from app.domain.users.worker_directory import get_worker_directory

logger = logging.getLogger(__name__)
_WORKER_ID_PATTERN = re.compile(r"^\d{6}$")


def resolve_repo(
    session: Session,
    *,
    repo_name: str | None,
    repo_url: str | None = None,
) -> Repo | None:
    """按仓库名称或 URL 解析仓库实体。"""
    normalized_name = _normalize_optional_string(repo_name)
    normalized_url = _normalize_optional_string(repo_url)

    if normalized_name:
        stmt = select(Repo).where(Repo.repo_key == normalized_name)
        repo = session.execute(stmt).scalars().first()
        if repo is not None:
            _sync_repo_url(repo, normalized_url)
            return repo

        stmt = select(Repo).where(func.lower(Repo.name) == normalized_name.lower())
        repo = session.execute(stmt).scalars().first()
        if repo is not None:
            _sync_repo_url(repo, normalized_url)
            return repo

    if normalized_url:
        stmt = select(Repo).where(func.lower(Repo.web_url) == normalized_url.lower())
        repo = session.execute(stmt).scalars().first()
        if repo is not None:
            return repo

    if not normalized_name:
        return None

    repo = Repo(repo_key=normalized_name, name=normalized_name, web_url=normalized_url)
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
    normalized_email = _normalize_email(email)
    normalized_git_name = _normalize_optional_string(git_name)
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
    if profile.department_path:
        department = _get_or_create_department_tree(session, profile.department_path)
        user.department_id = department.id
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


def _normalize_email(email: str | None) -> str | None:
    """标准化邮箱。"""
    if email is None:
        return None
    normalized = str(email).strip().lower()
    return normalized or None


def _normalize_worker_id(worker_id: str | None) -> str | None:
    """标准化并校验 worker_id，只接受 6 位数字。"""
    normalized = _normalize_optional_string(worker_id)
    if normalized in {None, "unknown"}:
        return None
    if not _WORKER_ID_PATTERN.fullmatch(normalized):
        return None
    return normalized


def _normalize_optional_string(value: Any) -> str | None:
    """标准化可选字符串。"""
    if value is None:
        return None
    normalized = str(value).strip()
    return normalized or None
