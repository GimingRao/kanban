"""Skills 排行榜接口测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.api.dependencies import get_current_active_user, get_db_session
from app.core.db import Base
from app.core.models import Department, Skill, SkillStar, SkillVisibleDepartment, User

TEST_DATABASE_URL = "sqlite:///./test_skills_rankings.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture
def db_session() -> Session:
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(db_session: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_current_active_user] = lambda: db_session.get(User, 900)
    return TestClient(app)


def _add_department(
    db_session: Session,
    *,
    department_id: int,
    name: str,
    path: str,
    parent_id: int | None = None,
) -> Department:
    department = Department(id=department_id, name=name, path=path, parent_id=parent_id)
    db_session.add(department)
    return department


def _add_user(db_session: Session, *, user_id: int, name: str, department_id: int | None) -> User:
    user = User(
        id=user_id,
        name=name,
        email=f"user{user_id}@example.com",
        password_hash="hashed",
        status="active",
        department_id=department_id,
    )
    db_session.add(user)
    return user


def _add_skill(
    db_session: Session,
    *,
    skill_id: int,
    name: str,
    user_id: int,
    download_count: int = 0,
) -> Skill:
    skill = Skill(
        id=skill_id,
        name=name,
        version="v1",
        user_id=user_id,
        description="desc",
        path=f"skills/{skill_id}/{name}.zip",
        download_count=download_count,
    )
    db_session.add(skill)
    return skill


def _add_stars(db_session: Session, *, skill_id: int, user_ids: list[int]) -> None:
    for user_id in user_ids:
        db_session.add(SkillStar(skill_id=skill_id, user_id=user_id))


def _seed_rankings(db_session: Session) -> None:
    _add_department(db_session, department_id=1, name="公司", path="1/")
    _add_department(db_session, department_id=10, name="平台研发部", path="1/10/", parent_id=1)
    _add_department(db_session, department_id=11, name="后端组", path="1/10/11/", parent_id=10)
    _add_department(db_session, department_id=12, name="框架小队", path="1/10/11/12/", parent_id=11)
    _add_department(db_session, department_id=20, name="数据研发部", path="1/20/", parent_id=1)
    _add_department(db_session, department_id=21, name="算法组", path="1/20/21/", parent_id=20)
    _add_department(db_session, department_id=30, name="空部门", path="1/30/", parent_id=1)
    _add_department(db_session, department_id=99, name="不可见部门", path="1/99/", parent_id=1)

    _add_user(db_session, user_id=900, name="当前用户", department_id=None)
    _add_user(db_session, user_id=901, name="收藏用户1", department_id=99)
    _add_user(db_session, user_id=902, name="收藏用户2", department_id=99)
    _add_user(db_session, user_id=101, name="平台 Owner", department_id=10)
    _add_user(db_session, user_id=102, name="后端 Owner", department_id=11)
    _add_user(db_session, user_id=103, name="框架 Owner", department_id=12)
    _add_user(db_session, user_id=201, name="数据 Owner", department_id=21)

    _add_skill(db_session, skill_id=1, name="platform-one", user_id=101, download_count=4)
    _add_skill(db_session, skill_id=2, name="backend-one", user_id=102, download_count=6)
    _add_skill(db_session, skill_id=3, name="backend-two", user_id=102, download_count=1)
    _add_skill(db_session, skill_id=4, name="framework-one", user_id=103, download_count=50)
    _add_skill(db_session, skill_id=5, name="data-one", user_id=201, download_count=20)

    db_session.flush()
    _add_stars(db_session, skill_id=1, user_ids=[901])
    _add_stars(db_session, skill_id=2, user_ids=[901, 902])
    _add_stars(db_session, skill_id=3, user_ids=[901])
    _add_stars(db_session, skill_id=4, user_ids=[901, 902])
    _add_stars(db_session, skill_id=5, user_ids=[901])
    db_session.add(SkillVisibleDepartment(skill_id=2, department_id=99))
    db_session.commit()


def test_skill_rankings_sort_and_paginate_department_l2(client: TestClient, db_session: Session) -> None:
    _seed_rankings(db_session)

    response = client.get(
        "/api/v1/skills/rankings",
        params={"scope": "department_l2", "metric": "download_count", "page": 1, "page_size": 1},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 2
    assert payload["total_pages"] == 2
    assert payload["items"] == [
        {
            "rank": 1,
            "id": 20,
            "name": "数据研发部",
            "skill_count": 1,
            "download_count": 20,
            "star_count": 1,
        }
    ]

    response = client.get(
        "/api/v1/skills/rankings",
        params={"scope": "department_l2", "metric": "download_count", "page": 2, "page_size": 1},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"][0]["rank"] == 2
    assert payload["items"][0]["id"] == 10
    assert payload["items"][0]["skill_count"] == 3
    assert payload["items"][0]["download_count"] == 11
    assert payload["items"][0]["star_count"] == 4


def test_skill_rankings_include_visibility_restricted_skills(client: TestClient, db_session: Session) -> None:
    _seed_rankings(db_session)

    response = client.get("/api/v1/skills/rankings", params={"scope": "user", "metric": "star_count"})

    assert response.status_code == 200
    items = response.json()["items"]
    backend_owner = next(item for item in items if item["id"] == 102)
    assert backend_owner["skill_count"] == 2
    assert backend_owner["download_count"] == 7
    assert backend_owner["star_count"] == 3


def test_skill_rankings_department_l3_uses_direct_children_only(client: TestClient, db_session: Session) -> None:
    _seed_rankings(db_session)

    response = client.get(
        "/api/v1/skills/rankings",
        params={"scope": "department_l3", "metric": "skill_count"},
    )

    assert response.status_code == 200
    items_by_id = {item["id"]: item for item in response.json()["items"]}
    assert items_by_id[11]["skill_count"] == 3
    assert items_by_id[11]["download_count"] == 57
    assert items_by_id[21]["skill_count"] == 1


def test_list_skills_filters_by_owner_user(client: TestClient, db_session: Session) -> None:
    _seed_rankings(db_session)
    client.app.dependency_overrides[get_current_active_user] = lambda: db_session.get(User, 901)

    response = client.get("/api/v1/skills", params={"owner_user_id": 102})

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert [item["name"] for item in payload["items"]] == ["backend-one"]


def test_list_skills_filters_by_owner_department_direct_scope(client: TestClient, db_session: Session) -> None:
    _seed_rankings(db_session)
    client.app.dependency_overrides[get_current_active_user] = lambda: db_session.get(User, 901)

    response = client.get(
        "/api/v1/skills",
        params={"owner_department_id": 10, "owner_department_level": 2, "sort": "download_count"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 3
    assert [item["name"] for item in payload["items"]] == ["backend-one", "platform-one", "backend-two"]


def test_list_skills_department_owner_filter_excludes_grandchildren(client: TestClient, db_session: Session) -> None:
    _seed_rankings(db_session)
    client.app.dependency_overrides[get_current_active_user] = lambda: db_session.get(User, 901)

    response = client.get(
        "/api/v1/skills",
        params={"owner_department_id": 10, "owner_department_level": 2, "sort": "download_count"},
    )

    assert response.status_code == 200
    assert "framework-one" not in [item["name"] for item in response.json()["items"]]
