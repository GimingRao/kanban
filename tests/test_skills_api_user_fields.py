"""Skills 接口创建者信息字段测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.api.dependencies import get_db_session, get_skill_package_storage
from app.core.db import Base
from app.core.models import Department, Label, Skill, User
from app.domain.skills.storage import SkillPackageUploadResult

TEST_DATABASE_URL = "sqlite:///./test_skills_user_fields.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class FakeSkillPackageStorage:
    """提供测试所需的 Skill 包上传桩实现。"""

    def upload_package(self, *, skill_id: int, filename: str, content: bytes) -> SkillPackageUploadResult:
        """返回一个稳定的对象路径，避免测试依赖外部存储。"""
        return SkillPackageUploadResult(path=f"skills/{skill_id}/{filename}")


@pytest.fixture
def db_session() -> Session:
    """创建并清理当前测试使用的独立数据库。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(db_session: Session) -> TestClient:
    """绑定测试数据库和上传存储依赖，返回 FastAPI 测试客户端。"""
    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_skill_package_storage] = lambda: FakeSkillPackageStorage()
    return TestClient(app)


def _seed_department_tree(db_session: Session) -> Department:
    """写入三级部门树，并返回叶子部门供测试用户绑定。"""
    root_department = Department(name="研发中心", path="pending")
    db_session.add(root_department)
    db_session.flush()
    root_department.path = f"{root_department.id}/"

    second_department = Department(name="平台研发部", parent=root_department, path="pending")
    db_session.add(second_department)
    db_session.flush()
    second_department.path = f"{root_department.path}{second_department.id}/"

    leaf_department = Department(name="后端组", parent=second_department, path="pending")
    db_session.add(leaf_department)
    db_session.flush()
    leaf_department.path = f"{second_department.path}{leaf_department.id}/"

    db_session.flush()
    return leaf_department


def _seed_skill(db_session: Session) -> Skill:
    """写入带创建者和部门信息的 Skill 样例数据。"""
    leaf_department = _seed_department_tree(db_session)
    user = User(
        name="张三",
        email="zhangsan@example.com",
        department_id=int(leaf_department.id),
        password_hash="hashed",
        status="active",
        is_admin=False,
    )
    db_session.add(user)
    db_session.flush()

    label = Label(name="自动化")
    db_session.add(label)
    db_session.flush()

    skill = Skill(
        name="Feishu Robot Helper",
        version="v2.1.0",
        user_id=int(user.id),
        description="处理飞书机器人通知与消息编排。",
        skill_md_content="# Feishu Robot Helper\n\n处理飞书消息。",
        path="skills/1/feishu-robot-helper.zip",
    )
    skill.labels = [label]
    db_session.add(skill)
    db_session.commit()
    db_session.refresh(skill)
    return skill


def test_list_skills_returns_user_name_and_secondary_department(
    client: TestClient,
    db_session: Session,
) -> None:
    """验证 Skills 列表接口返回创建者姓名和二级部门名称。"""
    _seed_skill(db_session)

    response = client.get("/api/v1/skills")

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"][0]["user_name"] == "张三"
    assert payload["items"][0]["department_name"] == "平台研发部"


def test_get_skill_detail_returns_user_name_and_secondary_department(
    client: TestClient,
    db_session: Session,
) -> None:
    """验证 Skill 详情接口返回创建者姓名和二级部门名称。"""
    skill = _seed_skill(db_session)

    response = client.get(f"/api/v1/skills/{skill.id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["user_name"] == "张三"
    assert payload["department_name"] == "平台研发部"
