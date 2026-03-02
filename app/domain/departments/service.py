from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.models import Department, User


def list_departments(session: Session) -> list[dict[str, Any]]:
    rows = session.execute(
        select(Department.id, Department.name, Department.parent_id, Department.path)
        .order_by(Department.path.asc(), Department.id.asc())
    ).all()
    return [
        {
            "id": int(row.id),
            "name": row.name,
            "parent_id": row.parent_id,
            "path": row.path,
        }
        for row in rows
    ]


def get_subdepartment_ids(session: Session, department_id: int) -> list[int]:
    """获取指定部门及其所有子部门的 ID 列表。

    Args:
        session: 数据库会话
        department_id: 部门 ID，-1 表示未分配部门（无子部门）

    Returns:
        包含指定部门 ID 和所有子部门 ID 的列表
    """
    if department_id == -1:
        return []

    dept = session.get(Department, department_id)
    if dept is None:
        return []

    path_prefix = f"{dept.path}%"
    result = session.execute(
        select(Department.id).where(Department.path.like(path_prefix))
    ).all()
    return [int(row.id) for row in result]


def get_department_users(session: Session, department_id: int) -> list[dict[str, Any]]:
    if department_id == -1:
        rows = session.execute(
            select(
                User.id,
                User.gitlab_user_id,
                User.username,
                User.name,
                User.email,
                User.department_id,
                User.worker_id,
            ).where(User.department_id.is_(None))
        ).all()
    else:
        dept = session.get(Department, department_id)
        if dept is None:
            return []
        path_prefix = f"{dept.path}%"
        dept_ids = select(Department.id).where(Department.path.like(path_prefix))
        rows = session.execute(
            select(
                User.id,
                User.gitlab_user_id,
                User.username,
                User.name,
                User.email,
                User.department_id,
                User.worker_id,
            ).where(User.department_id.in_(dept_ids))
        ).all()

    return [
        {
            "id": int(row.id),
            "gitlab_user_id": int(row.gitlab_user_id),
            "username": row.username,
            "name": row.name,
            "email": row.email,
            "department_id": row.department_id,
            "worker_id": row.worker_id,
        }
        for row in rows
    ]


def create_department(
    session: Session, name: str, parent_id: int | None
) -> dict[str, Any]:
    parent = None
    if parent_id is not None:
        parent = session.get(Department, parent_id)
        if parent is None:
            raise ValueError("parent_not_found")

    dept = Department(name=name, parent=parent, path="pending")
    session.add(dept)
    session.flush()

    if parent is None:
        dept.path = f"{dept.id}/"
    else:
        dept.path = f"{parent.path}{dept.id}/"

    session.commit()

    return {
        "id": int(dept.id),
        "name": dept.name,
        "parent_id": dept.parent_id,
        "path": dept.path,
    }


def delete_department(session: Session, department_id: int) -> None:
    dept = session.get(Department, department_id)
    if dept is None:
        raise ValueError("department_not_found")

    child_count = session.execute(
        select(func.count(Department.id)).where(Department.parent_id == department_id)
    ).scalar_one()
    if int(child_count or 0) > 0:
        raise ValueError("department_has_children")

    user_count = session.execute(
        select(func.count(User.id)).where(User.department_id == department_id)
    ).scalar_one()
    if int(user_count or 0) > 0:
        raise ValueError("department_has_users")

    session.delete(dept)
    session.commit()
