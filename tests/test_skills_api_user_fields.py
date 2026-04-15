"""Skills 接口创建者信息字段与鉴权行为测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.api.dependencies import get_current_active_user, get_db_session, get_skill_package_storage
from app.core.db import Base
from app.core.models import Department, Label, Skill, User
from app.domain.auth import service as auth_service
from app.domain.auth.security import hash_password
from app.domain.skills.storage import SkillPackageDownloadResult, SkillPackageUploadResult
from tests.auth_test_support import auth_client as auth_client_fixture, login as auth_login, worker_directory  # noqa: F401

TEST_DATABASE_URL = "sqlite:///./test_skills_user_fields.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class FakeSkillPackageStorage:
    """提供测试所需的 Skill 包存储桩实现。"""

    def __init__(self) -> None:
        self.downloads: dict[str, bytes] = {}

    def upload_package(self, *, skill_id: int, filename: str, content: bytes) -> SkillPackageUploadResult:
        return SkillPackageUploadResult(path=f"skills/{skill_id}/{filename}")

    def download_package(self, *, path: str) -> SkillPackageDownloadResult:
        if path not in self.downloads:
            raise FileNotFoundError(path)
        return SkillPackageDownloadResult(filename=path.rsplit("/", 1)[-1], content=self.downloads[path])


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
def storage() -> FakeSkillPackageStorage:
    return FakeSkillPackageStorage()


@pytest.fixture
def client(db_session: Session, storage: FakeSkillPackageStorage) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_skill_package_storage] = lambda: storage
    app.dependency_overrides[get_current_active_user] = lambda: db_session.query(User).filter(User.email == "zhangsan@example.com").one()
    return TestClient(app)


@pytest.fixture
def auth_client(db_session: Session, storage: FakeSkillPackageStorage, worker_directory, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from app.api.dependencies import get_db_session

    app = create_app(require_auth=True)
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_skill_package_storage] = lambda: storage
    monkeypatch.setattr("app.api.auth_runtime.get_session_factory", lambda: (lambda: db_session))
    return TestClient(app, base_url="https://testserver")


def _seed_department_tree(db_session: Session) -> Department:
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
    leaf_department = _seed_department_tree(db_session)
    user = User(
        name="张三",
        email="zhangsan@example.com",
        department_id=int(leaf_department.id),
        worker_id="001508",
        password_hash=hash_password(auth_service.DEFAULT_PASSWORD),
        status="active",
        is_admin=False,
        must_change_password=True,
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


def test_list_skills_returns_user_name_and_secondary_department(client: TestClient, db_session: Session) -> None:
    _seed_skill(db_session)

    response = client.get("/api/v1/skills")

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"][0]["user_name"] == "张三"
    assert payload["items"][0]["department_name"] == "平台研发部"
    assert payload["items"][0]["star_count"] == 0
    assert payload["items"][0]["is_starred"] is False


def test_get_skill_detail_returns_user_name_and_secondary_department(client: TestClient, db_session: Session) -> None:
    skill = _seed_skill(db_session)

    response = client.get(f"/api/v1/skills/{skill.id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["user_name"] == "张三"
    assert payload["department_name"] == "平台研发部"
    assert payload["star_count"] == 0
    assert payload["is_starred"] is False


def test_auth_middleware_requires_login_for_skills_list(auth_client: TestClient, db_session: Session) -> None:
    _seed_skill(db_session)

    response = auth_client.get("/api/v1/skills")

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_auth_middleware_requires_login_for_skill_detail(auth_client: TestClient, db_session: Session) -> None:
    skill = _seed_skill(db_session)

    response = auth_client.get(f"/api/v1/skills/{skill.id}")

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_authenticated_skills_read_returns_user_fields(auth_client: TestClient, db_session: Session) -> None:
    _seed_skill(db_session)
    auth_login(auth_client, worker_id="001508")

    response = auth_client.get("/api/v1/skills")

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"][0]["user_name"] == "张三"
    assert payload["items"][0]["department_name"] == "平台研发部"


def test_authenticated_skill_detail_returns_user_fields(auth_client: TestClient, db_session: Session) -> None:
    skill = _seed_skill(db_session)
    auth_login(auth_client, worker_id="001508")

    response = auth_client.get(f"/api/v1/skills/{skill.id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["user_name"] == "张三"
    assert payload["department_name"] == "平台研发部"
    assert payload["star_count"] == 0
    assert payload["is_starred"] is False


def test_download_remains_public_with_auth_middleware(
    auth_client: TestClient,
    db_session: Session,
    storage: FakeSkillPackageStorage,
) -> None:
    skill = _seed_skill(db_session)
    storage.downloads[skill.path] = b"archive"

    response = auth_client.get(f"/api/v1/skills/download/{skill.name}")

    assert response.status_code == 200
    assert response.content == b"archive"
