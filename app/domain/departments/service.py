from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.models import Department, User


def list_departments(session: Session) -> list[dict[str, Any]]:
    """返回部门树的平铺列表。"""
    rows = session.execute(
        select(Department.id, Department.name, Department.parent_id, Department.path)
        .order_by(Department.path.asc(), Department.id.asc())
    ).all()
    return [
        {"id": int(row.id), "name": row.name, "parent_id": row.parent_id, "path": row.path}
        for row in rows
    ]


def get_subdepartment_ids(session: Session, department_id: int) -> list[int]:
    """获取指定部门及其全部子部门 ID。"""
    if department_id == -1:
        return []

    dept = session.get(Department, department_id)
    if dept is None:
        return []

    path_prefix = f"{dept.path}%"
    result = session.execute(select(Department.id).where(Department.path.like(path_prefix))).all()
    return [int(row.id) for row in result]


def get_department_users(session: Session, department_id: int) -> list[dict[str, Any]]:
    """获取部门下的用户列表。"""
    columns = (User.id, User.git_name, User.name, User.email, User.department_id, User.worker_id, User.is_agent)

    if department_id == -1:
        rows = session.execute(select(*columns).where(User.department_id.is_(None))).all()
    else:
        dept = session.get(Department, department_id)
        if dept is None:
            return []
        path_prefix = f"{dept.path}%"
        dept_ids = select(Department.id).where(Department.path.like(path_prefix))
        rows = session.execute(select(*columns).where(User.department_id.in_(dept_ids))).all()

    return [
        {
            "id": int(row.id),
            "git_name": row.git_name,
            "name": row.name,
            "email": row.email,
            "department_id": row.department_id,
            "worker_id": row.worker_id,
            "is_agent": bool(row.is_agent),
        }
        for row in rows
    ]


def list_department_users_page(
    session: Session,
    department_id: int,
    *,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """按部门返回用户分页结果，支持姓名/邮箱/工号搜索。"""
    columns = (User.id, User.git_name, User.name, User.email, User.department_id, User.worker_id, User.is_agent)
    statement = select(*columns)

    if department_id == -1:
        statement = statement.where(User.department_id.is_(None))
    else:
        dept = session.get(Department, department_id)
        if dept is None:
            return {
                "items": [],
                "pagination": {"total": 0, "page": page, "page_size": page_size, "total_pages": 0},
            }
        path_prefix = f"{dept.path}%"
        dept_ids = select(Department.id).where(Department.path.like(path_prefix))
        statement = statement.where(User.department_id.in_(dept_ids))

    normalized_search = (search or "").strip()
    if normalized_search:
        keyword = f"%{normalized_search}%"
        statement = statement.where(
            or_(
                User.name.ilike(keyword),
                User.email.ilike(keyword),
                User.worker_id.ilike(keyword),
                User.git_name.ilike(keyword),
            )
        )

    total = int(session.execute(select(func.count()).select_from(statement.subquery())).scalar_one())
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    offset = (page - 1) * page_size
    rows = session.execute(
        statement.order_by(User.name.asc(), User.id.asc()).offset(offset).limit(page_size)
    ).all()

    return {
        "items": [
            {
                "id": int(row.id),
                "git_name": row.git_name,
                "name": row.name,
                "email": row.email,
                "department_id": row.department_id,
                "worker_id": row.worker_id,
                "is_agent": bool(row.is_agent),
            }
            for row in rows
        ],
        "pagination": {
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        },
    }


def create_department(session: Session, name: str, parent_id: int | None) -> dict[str, Any]:
    """创建部门并维护树路径。"""
    parent = None
    if parent_id is not None:
        parent = session.get(Department, parent_id)
        if parent is None:
            raise ValueError("parent_not_found")

    dept = Department(name=name, parent=parent, path="pending")
    session.add(dept)
    session.flush()
    dept.path = f"{dept.id}/" if parent is None else f"{parent.path}{dept.id}/"
    session.commit()
    return {"id": int(dept.id), "name": dept.name, "parent_id": dept.parent_id, "path": dept.path}


def delete_department(session: Session, department_id: int) -> None:
    """删除空部门。"""
    dept = session.get(Department, department_id)
    if dept is None:
        raise ValueError("department_not_found")

    child_count = session.execute(select(func.count(Department.id)).where(Department.parent_id == department_id)).scalar_one()
    if int(child_count or 0) > 0:
        raise ValueError("department_has_children")

    user_count = session.execute(select(func.count(User.id)).where(User.department_id == department_id)).scalar_one()
    if int(user_count or 0) > 0:
        raise ValueError("department_has_users")

    session.delete(dept)
    session.commit()
