from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.core.models import Department, User
from app.domain.departments import service


def _make_session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, future=True)()


def _create_department(session, name, parent=None):
    dept = Department(name=name, parent=parent, path="pending")
    session.add(dept)
    session.flush()
    if parent is None:
        dept.path = f"{dept.id}/"
    else:
        dept.path = f"{parent.path}{dept.id}/"
    return dept


def test_department_subtree_users():
    session = _make_session()
    root = _create_department(session, "Root")
    child = _create_department(session, "Child", parent=root)
    other = _create_department(session, "Other")

    user_root = User(
        gitlab_user_id=1001,
        username="root_user",
        name="Root User",
        email="root@example.com",
        department_id=root.id,
    )
    user_child = User(
        gitlab_user_id=1002,
        username="child_user",
        name="Child User",
        email="child@example.com",
        department_id=child.id,
    )
    user_other = User(
        gitlab_user_id=1003,
        username="other_user",
        name="Other User",
        email="other@example.com",
        department_id=other.id,
    )
    user_unassigned = User(
        gitlab_user_id=1004,
        username="none_user",
        name="None User",
        email="none@example.com",
        department_id=None,
    )

    session.add_all([user_root, user_child, user_other, user_unassigned])
    session.commit()

    result = service.get_department_users(session, root.id)
    result_ids = {item["id"] for item in result}
    assert user_root.id in result_ids
    assert user_child.id in result_ids
    assert user_other.id not in result_ids
    assert user_unassigned.id not in result_ids

    unassigned = service.get_department_users(session, -1)
    unassigned_ids = {item["id"] for item in unassigned}
    assert user_unassigned.id in unassigned_ids
    assert user_root.id not in unassigned_ids


def test_get_subdepartment_ids():
    """测试 get_subdepartment_ids 函数的子部门查询逻辑"""
    session = _make_session()
    root = _create_department(session, "Root")
    child = _create_department(session, "Child", parent=root)
    grandchild = _create_department(session, "Grandchild", parent=child)
    other = _create_department(session, "Other")

    session.commit()

    # 测试查询根部门及其所有子部门
    result = service.get_subdepartment_ids(session, root.id)
    result_set = set(result)
    assert root.id in result_set
    assert child.id in result_set
    assert grandchild.id in result_set
    assert other.id not in result_set

    # 测试查询子部门及其子部门
    result = service.get_subdepartment_ids(session, child.id)
    result_set = set(result)
    assert root.id not in result_set
    assert child.id in result_set
    assert grandchild.id in result_set
    assert other.id not in result_set

    # 测试查询叶子部门（无子部门）
    result = service.get_subdepartment_ids(session, grandchild.id)
    result_set = set(result)
    assert grandchild.id in result_set
    assert len(result_set) == 1

    # 测试特殊值 -1（未分配部门）
    result = service.get_subdepartment_ids(session, -1)
    assert result == []

    # 测试不存在的部门
    result = service.get_subdepartment_ids(session, 999)
    assert result == []
