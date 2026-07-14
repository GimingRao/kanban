"""Skills 接口测试。"""

from __future__ import annotations

import io
import json
import zipfile

import app.domain.skills.service as skill_service

RAR_TEST_HEADER = b"Rar!\x1a\x07\x01\x00"
RAR_TEST_SEPARATOR = b"\n--SKILL-CONTENT--\n"

class FakeRarArchive:
    """用于测试的简化 RAR 读取器。"""

    def __init__(self, payload: bytes) -> None:
        if not payload.startswith(RAR_TEST_HEADER):
            raise ValueError("invalid_fake_rar_payload")
        raw_payload = payload[len(RAR_TEST_HEADER) :]
        parts = raw_payload.split(RAR_TEST_SEPARATOR, 1)
        if len(parts) != 2:
            raise ValueError("invalid_fake_rar_payload")
        self._file_names = [parts[0].decode("utf-8")]
        self._content = parts[1]

    def namelist(self) -> list[str]:
        return list(self._file_names)

    def read(self, name: str) -> bytes:
        if name not in self._file_names:
            raise KeyError(name)
        return self._content

def _install_fake_rar_support(monkeypatch: pytest.MonkeyPatch) -> None:
    """为测试注入可预测的 RAR 解析行为。"""

    def fake_open_rar_archive(package_content: bytes) -> skill_service.SkillArchiveContent:
        try:
            archive = FakeRarArchive(package_content)
        except ValueError as exc:
            raise ValueError("invalid_package_archive") from exc
        return skill_service.SkillArchiveContent(file_names=archive.namelist(), reader=archive)

    monkeypatch.setattr(skill_service, "_open_rar_archive", fake_open_rar_archive)

def _build_skill_rar(skill_md_content: str, *, skill_md_path: str = "SKILL.md") -> bytes:
    """构造用于测试的伪 RAR 压缩包。"""
    return RAR_TEST_HEADER + skill_md_path.encode("utf-8") + RAR_TEST_SEPARATOR + skill_md_content.encode("utf-8")

def _build_invalid_skill_rar() -> bytes:
    """构造格式非法的伪 RAR 压缩包。"""
    return RAR_TEST_HEADER + b"invalid"

def _mock_rar_dependency_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟后端未安装 RAR 解析依赖。"""

    def fake_open_rar_archive(package_content: bytes) -> skill_service.SkillArchiveContent:
        raise RuntimeError("rar_dependency_missing")

    monkeypatch.setattr(skill_service, "_open_rar_archive", fake_open_rar_archive)


def _mock_rar_runtime_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟后端缺少可用的 RAR 运行时解析器。"""

    def fake_open_rar_archive(package_content: bytes) -> skill_service.SkillArchiveContent:
        raise RuntimeError("rar_runtime_unavailable")

    monkeypatch.setattr(skill_service, "_open_rar_archive", fake_open_rar_archive)

class EncryptedArchiveError(RuntimeError):
    """用于测试的加密压缩包错误。"""

def _mock_encrypted_rar(monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟 RAR 压缩包已加密且未提供密码。"""

    def fake_open_rar_archive(package_content: bytes) -> skill_service.SkillArchiveContent:
        raise EncryptedArchiveError("encrypted archive requires password")

    monkeypatch.setattr(skill_service, "_open_rar_archive", fake_open_rar_archive)

def _mock_encrypted_zip(monkeypatch: pytest.MonkeyPatch) -> None:
    """模拟 ZIP 压缩包已加密且未提供密码。"""

    def fake_open_zip_archive(package_content: bytes) -> skill_service.SkillArchiveContent:
        raise RuntimeError("password required for encrypted file")

    monkeypatch.setattr(skill_service, "_open_zip_archive", fake_open_zip_archive)

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.api.dependencies import get_current_active_user, get_db_session, get_skill_package_storage
from app.core.db import Base
from app.core.models import Department, Label, Skill, SkillVisibleDepartment, User
from app.domain.skills.storage import SkillPackageDownloadResult, SkillPackageUploadResult, detect_archive_content_type
from tests.auth_test_support import auth_client, worker_directory  # noqa: F401

TEST_DATABASE_URL = "sqlite:///./test_skills.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

class FakeSkillPackageStorage:
    """用于测试的 Skill 压缩包存储桩。"""

    def __init__(self) -> None:
        """初始化测试存储。"""
        self.uploads: list[dict[str, str | int]] = []
        self.downloads: dict[str, bytes] = {}

    def upload_package(self, *, skill_id: int, filename: str, content: bytes) -> SkillPackageUploadResult:
        """记录上传参数并返回模拟对象路径。"""
        object_path = f"skills/{skill_id}/{filename}"
        self.uploads.append(
            {
                "skill_id": skill_id,
                "filename": filename,
                "size": len(content),
            }
        )
        self.downloads[object_path] = content
        return SkillPackageUploadResult(path=object_path)

    def download_package(self, *, path: str) -> SkillPackageDownloadResult:
        """按对象路径返回测试压缩包内容。"""
        if path not in self.downloads:
            raise FileNotFoundError(path)
        return SkillPackageDownloadResult(
            filename=path.rsplit("/", 1)[-1],
            content=self.downloads[path],
        )

@pytest.fixture
def db_session() -> Session:
    """创建 Skills 接口测试使用的数据库会话。"""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)

@pytest.fixture
def fake_storage() -> FakeSkillPackageStorage:
    """提供用于依赖覆盖的假存储。"""
    return FakeSkillPackageStorage()

@pytest.fixture
def client(db_session: Session, fake_storage: FakeSkillPackageStorage) -> TestClient:
    """创建绑定测试数据库、默认登录态和测试存储的 FastAPI 客户端。"""
    from app.api.dependencies import get_db_session

    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_skill_package_storage] = lambda: fake_storage
    app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=101,
        email="skills-owner@example.com",
        worker_id="001508",
    )
    return TestClient(app)

def _build_skill_zip(skill_md_content: str, *, skill_md_path: str = "SKILL.md") -> bytes:
    """构造包含 UTF-8 编码 SKILL.md 的 zip 压缩包。"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(skill_md_path, skill_md_content)
    return buffer.getvalue()

def _build_non_utf8_skill_zip(skill_md_content: str, *, encoding: str = "gbk") -> bytes:
    """构造包含非 UTF-8 编码 SKILL.md 的 zip 压缩包。"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("SKILL.md", skill_md_content.encode(encoding))
    return buffer.getvalue()

def _seed_user(db_session: Session, *, user_id: int, email: str, department_id: int | None = None) -> User:
    """写入测试所需的用户。"""
    user = User(
        id=user_id,
        name=f"用户{user_id}",
        email=email,
        password_hash="hashed",
        status="active",
        is_admin=False,
        department_id=department_id,
    )
    db_session.add(user)
    db_session.commit()
    return user

def _seed_skills(db_session: Session) -> Skill:
    """写入 Skills 接口测试所需的样例数据。"""
    user = _seed_user(db_session, user_id=101, email="skills-owner@example.com")
    github_label = Label(name="代码协作")
    automation_label = Label(name="自动化")
    db_session.add_all([github_label, automation_label])
    db_session.flush()

    skill_one = Skill(
        name="GitHub PR Assistant",
        version="v1.8.4",
        user_id=int(user.id),
        description="帮助查看 PR、整理评论与发布流程。",
        skill_md_content="# GitHub PR Assistant\n\n处理 PR 评审流程。",
        path="skills/1/github-pr-assistant.zip",
        download_count=0,
    )
    skill_one.labels = [github_label]

    skill_two = Skill(
        name="Feishu Robot Helper",
        version="v2.1.0",
        user_id=int(user.id),
        description="处理飞书机器人通知与消息编排。",
        skill_md_content=None,
        path="skills/2/feishu-robot-helper.zip",
        download_count=3,
    )
    skill_two.labels = [automation_label]

    db_session.add_all([skill_one, skill_two])
    db_session.commit()
    return skill_one

def _override_current_user(
    *,
    user_id: int,
    email: str,
    worker_id: str = "001508",
    department_id: int | None = None,
) -> User:
    """构造用于依赖覆盖的当前用户对象。"""
    return User(
        id=user_id,
        name="当前用户",
        email=email,
        worker_id=worker_id,
        password_hash="hashed",
        status="active",
        is_admin=False,
        department_id=department_id,
    )

def test_list_skills_returns_download_count(client: TestClient, db_session: Session) -> None:
    """验证 Skills 列表接口会返回下载次数。"""
    _seed_skills(db_session)

    response = client.get("/api/v1/skills")

    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 2
    assert data["items"][0]["name"] == "Feishu Robot Helper"
    assert data["items"][0]["download_count"] == 3

def test_get_skill_detail_allows_nullable_skill_md_content(client: TestClient, db_session: Session) -> None:
    """验证 Skill 详情接口允许返回空的 skill_md_content。"""
    _seed_skills(db_session)
    skill = db_session.query(Skill).filter(Skill.name == "Feishu Robot Helper").one()

    response = client.get(f"/api/v1/skills/{skill.id}")

    assert response.status_code == 200
    data = response.json()
    assert data["skill_md_content"] is None
    assert data["download_count"] == 3

def test_list_skills_supports_keyword_search_by_name(client: TestClient, db_session: Session) -> None:
    """验证 Skills 列表支持按名称关键字搜索。"""
    _seed_skills(db_session)

    response = client.get("/api/v1/skills", params={"keyword": "github"})

    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert [item["name"] for item in data["items"]] == ["GitHub PR Assistant"]

def test_list_skills_supports_keyword_search_by_description(client: TestClient, db_session: Session) -> None:
    """验证 Skills 列表支持按描述关键字搜索。"""
    _seed_skills(db_session)

    response = client.get("/api/v1/skills", params={"keyword": "消息编排"})

    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert [item["name"] for item in data["items"]] == ["Feishu Robot Helper"]

def test_list_skills_supports_keyword_search_by_label(client: TestClient, db_session: Session) -> None:
    """验证 Skills 列表支持按标签关键字搜索。"""
    _seed_skills(db_session)

    response = client.get("/api/v1/skills", params={"keyword": "自动化"})

    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert [item["name"] for item in data["items"]] == ["Feishu Robot Helper"]

def test_list_skills_supports_exact_tag_filter(client: TestClient, db_session: Session) -> None:
    """验证 Skills 列表保留按标签精确过滤能力。"""
    _seed_skills(db_session)

    response = client.get("/api/v1/skills", params={"tag": "代码协作"})

    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert [item["name"] for item in data["items"]] == ["GitHub PR Assistant"]


def test_skill_visibility_filters_no_department_user(client: TestClient, db_session: Session) -> None:
    """验证无部门用户不能看到部门受限 Skill。"""
    _seed_skills(db_session)
    department = Department(id=10, name="平台部", path="平台部")
    db_session.add(department)
    restricted_skill = db_session.query(Skill).filter(Skill.name == "GitHub PR Assistant").one()
    db_session.add(SkillVisibleDepartment(skill_id=int(restricted_skill.id), department_id=10))
    db_session.commit()

    response = client.get("/api/v1/skills")

    assert response.status_code == 200
    data = response.json()
    assert [item["name"] for item in data["items"]] == ["Feishu Robot Helper"]


def test_skill_visibility_allows_matching_department_user(client: TestClient, db_session: Session) -> None:
    """验证同部门用户可以看到部门受限 Skill。"""
    _seed_skills(db_session)
    db_session.add(Department(id=10, name="平台部", path="平台部"))
    restricted_skill = db_session.query(Skill).filter(Skill.name == "GitHub PR Assistant").one()
    db_session.add(SkillVisibleDepartment(skill_id=int(restricted_skill.id), department_id=10))
    db_session.commit()
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=102,
        email="dept-user@example.com",
        department_id=10,
    )

    response = client.get("/api/v1/skills")

    client.app.dependency_overrides.pop(get_current_active_user, None)
    assert response.status_code == 200
    assert {item["name"] for item in response.json()["items"]} == {"GitHub PR Assistant", "Feishu Robot Helper"}


def test_skill_visibility_allows_descendant_department_user(client: TestClient, db_session: Session) -> None:
    """验证可见部门的后代部门用户也能看到受限 Skill（向下继承）。"""
    _seed_skills(db_session)
    # 部门层级：根(10) -> 父(20) -> 子(30)，可见部门配置在父部门
    db_session.add_all([
        Department(id=10, name="集团", path="1/10/", parent_id=None),
        Department(id=20, name="研发部", path="1/10/20/", parent_id=10),
        Department(id=30, name="后端组", path="1/10/20/30/", parent_id=20),
    ])
    restricted_skill = db_session.query(Skill).filter(Skill.name == "GitHub PR Assistant").one()
    db_session.add(SkillVisibleDepartment(skill_id=int(restricted_skill.id), department_id=20))
    db_session.commit()
    # 当前用户位于子部门(30)，是配置部门(20)的后代
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=103,
        email="descendant-user@example.com",
        department_id=30,
    )

    response = client.get("/api/v1/skills")

    client.app.dependency_overrides.pop(get_current_active_user, None)
    assert response.status_code == 200
    assert {item["name"] for item in response.json()["items"]} == {"GitHub PR Assistant", "Feishu Robot Helper"}


def test_skill_visibility_blocks_unrelated_department_user(client: TestClient, db_session: Session) -> None:
    """验证与可见部门无祖先关系的部门用户看不到受限 Skill。"""
    _seed_skills(db_session)
    db_session.add_all([
        Department(id=10, name="集团", path="1/10/"),
        Department(id=40, name="市场部", path="1/40/"),
    ])
    restricted_skill = db_session.query(Skill).filter(Skill.name == "GitHub PR Assistant").one()
    db_session.add(SkillVisibleDepartment(skill_id=int(restricted_skill.id), department_id=10))
    db_session.commit()
    # 当前用户位于无关分支(40)，不是配置部门(10)的后代（兄弟分支，path 前缀不匹配）
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=104,
        email="unrelated-user@example.com",
        department_id=40,
    )

    response = client.get("/api/v1/skills")

    client.app.dependency_overrides.pop(get_current_active_user, None)
    assert response.status_code == 200
    assert [item["name"] for item in response.json()["items"]] == ["Feishu Robot Helper"]


def test_update_skill_owner_not_blocked_by_visibility(client: TestClient, db_session: Session) -> None:
    """验证 owner 即使不在可见部门内也能继续更新自己的 Skill。"""
    _seed_user(db_session, user_id=101, email="skills-owner@example.com")
    db_session.add(Department(id=20, name="其他部门", path="其他部门"))
    skill = Skill(
        name="Restricted Owner Skill",
        version="v1.0.0",
        user_id=101,
        description="旧描述",
        skill_md_content="# Restricted Owner Skill",
        path="skills/1/restricted.zip",
        download_count=0,
    )
    db_session.add(skill)
    db_session.flush()
    db_session.add(SkillVisibleDepartment(skill_id=int(skill.id), department_id=20))
    db_session.commit()

    response = client.put(
        f"/api/v1/skills/{skill.id}",
        data={
            "description": "新描述",
            "version": "v1.0.1",
            "labels": "[]",
        },
    )

    assert response.status_code == 200
    assert response.json()["description"] == "新描述"
    assert db_session.query(SkillVisibleDepartment).filter_by(skill_id=int(skill.id)).count() == 1


def test_update_skill_visible_departments_empty_list_clears(client: TestClient, db_session: Session) -> None:
    """验证显式提交空可见部门列表会清空限制。"""
    _seed_user(db_session, user_id=101, email="skills-owner@example.com")
    db_session.add(Department(id=20, name="其他部门", path="其他部门"))
    skill = Skill(name="Clear Visibility Skill", version="v1", user_id=101, description="desc", path="skills/1/a.zip")
    db_session.add(skill)
    db_session.flush()
    db_session.add(SkillVisibleDepartment(skill_id=int(skill.id), department_id=20))
    db_session.commit()

    response = client.put(
        f"/api/v1/skills/{skill.id}",
        data={"description": "desc", "version": "v1", "labels": "[]", "visible_department_ids": "[]"},
    )

    assert response.status_code == 200
    assert db_session.query(SkillVisibleDepartment).filter_by(skill_id=int(skill.id)).count() == 0


def test_create_skill_rejects_invalid_visible_department_ids(client: TestClient, db_session: Session) -> None:
    """验证非法或不存在的可见部门 ID 返回 400。"""
    _seed_user(db_session, user_id=1009, email="creator-invalid-dept@example.com")
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=1009,
        email="creator-invalid-dept@example.com",
    )

    response = client.post(
        "/api/v1/skills",
        data={"version": "v1", "labels": "[]", "visible_department_ids": "[999]"},
        files={
            "package_file": (
                "invalid-dept.zip",
                io.BytesIO(_build_skill_zip("# Invalid Dept\n\n描述。")),
                "application/zip",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_VISIBLE_DEPARTMENT_IDS"


def test_download_skill_package_uses_name_and_increments_count(
    client: TestClient,
    db_session: Session,
    fake_storage: FakeSkillPackageStorage,
) -> None:
    """验证下载接口按名称下载且会先累加下载次数。"""
    skill = _seed_skills(db_session)
    package_content = _build_skill_zip("# GitHub PR Assistant\n\n处理 PR 评审流程。")
    fake_storage.downloads[skill.path] = package_content

    response = client.get("/api/v1/skills/download/GitHub PR Assistant")

    assert response.status_code == 200
    assert response.content == package_content
    refreshed_skill = db_session.query(Skill).filter(Skill.name == "GitHub PR Assistant").one()
    assert refreshed_skill.download_count == 1

def test_download_skill_package_requires_no_login(
    client: TestClient,
    db_session: Session,
    fake_storage: FakeSkillPackageStorage,
) -> None:
    """验证下载接口无需登录即可访问。"""
    skill = _seed_skills(db_session)
    fake_storage.downloads[skill.path] = _build_skill_zip("# GitHub PR Assistant\n\n处理 PR 评审流程。")

    response = client.get("/api/v1/skills/download/GitHub PR Assistant")

    assert response.status_code == 200

def test_download_skill_package_requires_no_login_with_auth_middleware(
    auth_client: TestClient,
    db_session: Session,
    fake_storage: FakeSkillPackageStorage,
) -> None:
    """验证下载接口在启用认证中间件后仍允许匿名访问。"""
    skill = _seed_skills(db_session)
    auth_client.app.dependency_overrides[get_skill_package_storage] = lambda: fake_storage
    fake_storage.downloads[skill.path] = _build_skill_zip("# GitHub PR Assistant\n\n处理 PR 评审流程。")

    response = auth_client.get("/api/v1/skills/download/GitHub PR Assistant")

    auth_client.app.dependency_overrides.pop(get_skill_package_storage, None)

    assert response.status_code == 200

def test_download_skill_package_returns_404_for_unknown_name(client: TestClient) -> None:
    """验证下载接口在名称不存在时返回 404。"""
    response = client.get("/api/v1/skills/download/not-exists")

    assert response.status_code == 404
    assert response.json()["detail"] == "Skill not found"

def test_create_skill_rejects_duplicate_name(client: TestClient, db_session: Session) -> None:
    """验证新增 Skill 时会在创建前校验名称唯一性。"""
    _seed_skills(db_session)
    _seed_user(db_session, user_id=999, email="creator@example.com")
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=999,
        email="creator@example.com",
    )

    response = client.post(
        "/api/v1/skills",
        data={
            "name": "GitHub PR Assistant",
            "description": "重复的 Skill。",
            "version": "v1.0.0",
            "labels": json.dumps(["创建"], ensure_ascii=False),
        },
        files={
            "package_file": (
                "github-pr-assistant.zip",
                io.BytesIO(_build_skill_zip("# GitHub PR Assistant\n\n重复的 Skill。")),
                "application/zip",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 409
    assert response.json()["code"] == "SKILL_NAME_ALREADY_EXISTS"

def test_create_skill_initializes_download_count_to_zero(client: TestClient, db_session: Session) -> None:
    """验证新增 Skill 时下载次数默认初始化为 0。"""
    _seed_user(db_session, user_id=1001, email="creator-zero@example.com")
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=1001,
        email="creator-zero@example.com",
    )

    response = client.post(
        "/api/v1/skills",
        data={
            "version": "v1.0.0",
            "labels": json.dumps(["创建", "平台"], ensure_ascii=False),
        },
        files={
            "package_file": (
                "skill-creator.zip",
                io.BytesIO(
                    _build_skill_zip(
                        """---
name: Skill Creator
description: 用于创建和维护 Skill。
---

# Skill Creator

这里是正文。
"""
                    )
                ),
                "application/zip",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Skill Creator"
    assert data["description"] == "用于创建和维护 Skill。"
    assert data["download_count"] == 0
    assert data["skill_md_content"].startswith("---")
    created_skill = db_session.query(Skill).filter(Skill.name == "Skill Creator").one()
    assert created_skill.download_count == 0

def test_create_skill_accepts_rar_package(
    client: TestClient,
    db_session: Session,
    fake_storage: FakeSkillPackageStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证新增 Skill 时支持上传 rar 压缩包。"""
    _install_fake_rar_support(monkeypatch)
    _seed_user(db_session, user_id=1004, email="creator-rar@example.com")
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=1004,
        email="creator-rar@example.com",
    )

    response = client.post(
        "/api/v1/skills",
        data={
            "version": "v1.0.0",
            "labels": json.dumps(["创建", "平台"], ensure_ascii=False),
        },
        files={
            "package_file": (
                "skill-creator.rar",
                io.BytesIO(
                    _build_skill_rar(
                        """---
name: Skill Creator RAR
description: 使用 rar 上传的 Skill。
---

# Skill Creator RAR

这里是正文。
"""
                    )
                ),
                "application/vnd.rar",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Skill Creator RAR"
    assert data["description"] == "使用 rar 上传的 Skill。"
    assert fake_storage.uploads[-1]["filename"] == "skill-creator.rar"
    assert detect_archive_content_type(fake_storage.uploads[-1]["filename"]) == "application/vnd.rar"

def test_create_skill_rejects_unsupported_archive_extension(client: TestClient, db_session: Session) -> None:
    """验证新增 Skill 时仍会拒绝非 zip/rar 文件。"""
    _seed_user(db_session, user_id=1005, email="creator-tar@example.com")
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=1005,
        email="creator-tar@example.com",
    )

    response = client.post(
        "/api/v1/skills",
        data={
            "version": "v1.0.0",
            "labels": json.dumps(["创建"], ensure_ascii=False),
        },
        files={
            "package_file": (
                "skill-creator.tar",
                io.BytesIO(b"not-an-archive"),
                "application/x-tar",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_PACKAGE_FILE"

def test_create_skill_broken_rar_falls_back_to_manual_metadata(
    client: TestClient,
    db_session: Session,
    fake_storage: FakeSkillPackageStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证异常 rar 在公司环境策略下可回退到手动补录。"""
    _install_fake_rar_support(monkeypatch)
    _seed_user(db_session, user_id=1006, email="creator-broken-rar@example.com")
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=1006,
        email="creator-broken-rar@example.com",
    )

    response = client.post(
        "/api/v1/skills",
        data={
            "name": "Broken RAR Skill",
            "description": "手动填写的损坏 RAR 描述",
            "version": "v1.0.0",
            "labels": json.dumps(["创建"], ensure_ascii=False),
        },
        files={
            "package_file": (
                "broken.rar",
                io.BytesIO(_build_invalid_skill_rar()),
                "application/vnd.rar",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 201
    assert response.json()["name"] == "Broken RAR Skill"
    assert response.json()["skill_md_content"] is None
    assert fake_storage.uploads[-1]["filename"] == "broken.rar"

def test_create_skill_broken_rar_requires_manual_metadata(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证异常 rar 未手填元数据时会进入手动补录。"""
    _install_fake_rar_support(monkeypatch)
    _seed_user(db_session, user_id=1011, email="creator-broken-rar-manual@example.com")
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=1011,
        email="creator-broken-rar-manual@example.com",
    )

    response = client.post(
        "/api/v1/skills",
        data={
            "version": "v1.0.0",
            "labels": json.dumps(["创建"], ensure_ascii=False),
        },
        files={
            "package_file": (
                "broken.rar",
                io.BytesIO(_build_invalid_skill_rar()),
                "application/vnd.rar",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 400
    assert response.json()["code"] == "SKILL_METADATA_REQUIRED"

def test_create_skill_returns_dependency_error_when_rar_support_missing(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证后端缺少 RAR 依赖时会返回明确错误。"""
    _mock_rar_dependency_missing(monkeypatch)
    _seed_user(db_session, user_id=1007, email="creator-missing-rar@example.com")
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=1007,
        email="creator-missing-rar@example.com",
    )

    response = client.post(
        "/api/v1/skills",
        data={
            "version": "v1.0.0",
            "labels": json.dumps(["创建"], ensure_ascii=False),
        },
        files={
            "package_file": (
                "missing-support.rar",
                io.BytesIO(_build_skill_rar("# Missing RAR\n\n依赖缺失。")),
                "application/vnd.rar",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 500
    assert response.json()["code"] == "RAR_DEPENDENCY_MISSING"


def test_create_skill_returns_runtime_error_when_rar_extractor_unavailable(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证后端缺少 RAR 运行时解析器时会返回明确错误。"""
    _mock_rar_runtime_unavailable(monkeypatch)
    _seed_user(db_session, user_id=1012, email="creator-rar-runtime@example.com")
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=1012,
        email="creator-rar-runtime@example.com",
    )

    response = client.post(
        "/api/v1/skills",
        data={
            "version": "v1.0.0",
            "labels": json.dumps(["创建"], ensure_ascii=False),
        },
        files={
            "package_file": (
                "runtime-unavailable.rar",
                io.BytesIO(_build_skill_rar("# Runtime Missing\n\n依赖缺失。")),
                "application/vnd.rar",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 500
    assert response.json()["code"] == "RAR_RUNTIME_UNAVAILABLE"

def test_create_skill_allows_encrypted_rar_with_manual_metadata(
    client: TestClient,
    db_session: Session,
    fake_storage: FakeSkillPackageStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证加密 RAR 可上传，但需要依赖前端手动填写元数据。"""
    _mock_encrypted_rar(monkeypatch)
    _seed_user(db_session, user_id=1008, email="creator-encrypted-rar@example.com")
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=1008,
        email="creator-encrypted-rar@example.com",
    )

    response = client.post(
        "/api/v1/skills",
        data={
            "name": "Encrypted RAR Skill",
            "description": "手动填写的加密 RAR 描述",
            "version": "v1.0.0",
            "labels": json.dumps(["创建"], ensure_ascii=False),
        },
        files={
            "package_file": (
                "encrypted-skill.rar",
                io.BytesIO(_build_skill_rar("ignored")),
                "application/vnd.rar",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Encrypted RAR Skill"
    assert data["description"] == "手动填写的加密 RAR 描述"
    assert data["skill_md_content"] is None
    assert fake_storage.uploads[-1]["filename"] == "encrypted-skill.rar"

def test_create_skill_encrypted_zip_still_requires_manual_metadata(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证加密 ZIP 在没有手填元数据时会进入手动补录流程。"""
    _mock_encrypted_zip(monkeypatch)
    _seed_user(db_session, user_id=1009, email="creator-encrypted-zip@example.com")
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=1009,
        email="creator-encrypted-zip@example.com",
    )

    response = client.post(
        "/api/v1/skills",
        data={
            "version": "v1.0.0",
            "labels": json.dumps(["创建"], ensure_ascii=False),
        },
        files={
            "package_file": (
                "encrypted-skill.zip",
                io.BytesIO(_build_skill_zip("# ignored")),
                "application/zip",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 400
    assert response.json()["code"] == "SKILL_METADATA_REQUIRED"

def test_create_skill_allows_encrypted_zip_with_manual_metadata(
    client: TestClient,
    db_session: Session,
    fake_storage: FakeSkillPackageStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证加密 ZIP 可上传，并使用手动填写元数据创建。"""
    _mock_encrypted_zip(monkeypatch)
    _seed_user(db_session, user_id=1010, email="creator-encrypted-zip-manual@example.com")
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=1010,
        email="creator-encrypted-zip-manual@example.com",
    )

    response = client.post(
        "/api/v1/skills",
        data={
            "name": "Encrypted ZIP Skill",
            "description": "手动填写的加密 ZIP 描述",
            "version": "v1.0.0",
            "labels": json.dumps(["创建"], ensure_ascii=False),
        },
        files={
            "package_file": (
                "encrypted-skill.zip",
                io.BytesIO(_build_skill_zip("# ignored")),
                "application/zip",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Encrypted ZIP Skill"
    assert data["description"] == "手动填写的加密 ZIP 描述"
    assert data["skill_md_content"] is None
    assert fake_storage.uploads[-1]["filename"] == "encrypted-skill.zip"

def test_create_skill_requires_manual_metadata_when_skill_md_cannot_be_parsed(
    client: TestClient,
    db_session: Session,
) -> None:
    """验证无法解析 SKILL.md 时会提示前端手动填写名称和描述。"""
    _seed_user(db_session, user_id=1002, email="creator-manual@example.com")
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=1002,
        email="creator-manual@example.com",
    )

    response = client.post(
        "/api/v1/skills",
        data={
            "version": "v1.0.0",
            "labels": json.dumps(["创建"], ensure_ascii=False),
        },
        files={
            "package_file": (
                "manual-required.zip",
                io.BytesIO(_build_non_utf8_skill_zip("# 技能标题\n\n这是 GBK 内容。")),
                "application/zip",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 400
    assert response.json()["code"] == "SKILL_METADATA_REQUIRED"

def test_create_skill_uses_manual_metadata_when_skill_md_cannot_be_parsed(
    client: TestClient,
    db_session: Session,
    fake_storage: FakeSkillPackageStorage,
) -> None:
    """验证无法解析 SKILL.md 时，前端补充名称和描述后仍可创建成功。"""
    _seed_user(db_session, user_id=1003, email="creator-fallback@example.com")
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=1003,
        email="creator-fallback@example.com",
    )

    response = client.post(
        "/api/v1/skills",
        data={
            "name": "Manual Skill",
            "description": "手动填写的描述",
            "version": "v1.0.0",
            "labels": json.dumps(["创建"], ensure_ascii=False),
        },
        files={
            "package_file": (
                "manual-skill.zip",
                io.BytesIO(_build_non_utf8_skill_zip("# 技能标题\n\n这是 GBK 内容。")),
                "application/zip",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Manual Skill"
    assert data["description"] == "手动填写的描述"
    assert data["skill_md_content"] is None
    created_skill = db_session.query(Skill).filter(Skill.name == "Manual Skill").one()
    assert created_skill.skill_md_content is None
    assert fake_storage.uploads[0]["filename"] == "manual-skill.zip"

def test_update_skill_requires_owner(
    client: TestClient,
    db_session: Session,
) -> None:
    """验证只有 owner 才能更新自己的 Skill。"""
    skill = _seed_skills(db_session)
    _seed_user(db_session, user_id=2001, email="other-user@example.com")
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=2001,
        email="other-user@example.com",
    )

    response = client.put(
        f"/api/v1/skills/{skill.id}",
        data={
            "description": "尝试越权修改",
            "version": "v9.9.9",
            "labels": json.dumps(["越权"], ensure_ascii=False),
            "parse_package_metadata": "false",
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 403
    assert response.json()["code"] == "SKILL_UPDATE_FORBIDDEN"

def test_update_skill_updates_manual_fields_without_package(
    client: TestClient,
    db_session: Session,
) -> None:
    """验证 owner 可在不替换 zip 的情况下更新描述、版本和标签。"""
    skill = _seed_skills(db_session)
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=101,
        email="skills-owner@example.com",
    )

    response = client.put(
        f"/api/v1/skills/{skill.id}",
        data={
            "description": "更新后的手动描述",
            "version": "v2.0.0",
            "labels": json.dumps(["自动化", "平台"], ensure_ascii=False),
            "parse_package_metadata": "false",
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 200
    data = response.json()
    assert data["description"] == "更新后的手动描述"
    assert data["version"] == "v2.0.0"
    assert data["labels"] == ["自动化", "平台"]

    refreshed_skill = db_session.query(Skill).filter(Skill.id == skill.id).one()
    assert refreshed_skill.path == "skills/1/github-pr-assistant.zip"
    assert refreshed_skill.skill_md_content == "# GitHub PR Assistant\n\n处理 PR 评审流程。"

def test_update_skill_replaces_package_and_parses_metadata(
    client: TestClient,
    db_session: Session,
    fake_storage: FakeSkillPackageStorage,
) -> None:
    """验证更新时可替换 zip，并用新压缩包重新解析描述和 SKILL.md。"""
    skill = _seed_skills(db_session)
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=101,
        email="skills-owner@example.com",
    )

    response = client.put(
        f"/api/v1/skills/{skill.id}",
        data={
            "description": "这段描述应该被解析结果覆盖",
            "version": "v3.0.0",
            "labels": json.dumps(["代码协作", "发布"], ensure_ascii=False),
            "parse_package_metadata": "true",
        },
        files={
            "package_file": (
                "github-pr-assistant-v3.zip",
                io.BytesIO(
                    _build_skill_zip(
                        """---
description: 新版本的自动解析描述
---

# GitHub PR Assistant

这是新的文档正文。
"""
                    )
                ),
                "application/zip",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 200
    data = response.json()
    assert data["description"] == "新版本的自动解析描述"
    assert data["version"] == "v3.0.0"
    assert data["labels"] == ["代码协作", "发布"]
    assert "这是新的文档正文。" in (data["skill_md_content"] or "")
    assert fake_storage.uploads[-1]["filename"] == "github-pr-assistant-v3.zip"

def test_update_skill_returns_parse_error_when_package_cannot_be_parsed(
    client: TestClient,
    db_session: Session,
) -> None:
    """验证勾选解析压缩包时，解析失败会返回明确错误。"""
    skill = _seed_skills(db_session)
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=101,
        email="skills-owner@example.com",
    )

    response = client.put(
        f"/api/v1/skills/{skill.id}",
        data={
            "description": "手动描述",
            "version": "v3.0.1",
            "labels": json.dumps(["代码协作"], ensure_ascii=False),
            "parse_package_metadata": "true",
        },
        files={
            "package_file": (
                "github-pr-assistant-invalid.zip",
                io.BytesIO(_build_non_utf8_skill_zip("# 技能标题\n\n这是 GBK 内容。")),
                "application/zip",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 400
    assert response.json()["code"] == "SKILL_PACKAGE_PARSE_FAILED"

def test_update_skill_accepts_rar_package_and_parses_metadata(
    client: TestClient,
    db_session: Session,
    fake_storage: FakeSkillPackageStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证更新 Skill 时支持 rar 并可重新解析元数据。"""
    _install_fake_rar_support(monkeypatch)
    skill = _seed_skills(db_session)
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=101,
        email="skills-owner@example.com",
    )

    response = client.put(
        f"/api/v1/skills/{skill.id}",
        data={
            "description": "这段描述应该被解析结果覆盖",
            "version": "v3.1.0",
            "labels": json.dumps(["代码协作", "发布"], ensure_ascii=False),
            "parse_package_metadata": "true",
        },
        files={
            "package_file": (
                "github-pr-assistant-v3.rar",
                io.BytesIO(
                    _build_skill_rar(
                        """---
description: RAR 版本的自动解析描述
---

# GitHub PR Assistant

这是新的 rar 文档正文。
"""
                    )
                ),
                "application/vnd.rar",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 200
    data = response.json()
    assert data["description"] == "RAR 版本的自动解析描述"
    assert data["version"] == "v3.1.0"
    assert data["labels"] == ["代码协作", "发布"]
    assert "这是新的 rar 文档正文。" in (data["skill_md_content"] or "")
    assert fake_storage.uploads[-1]["filename"] == "github-pr-assistant-v3.rar"


def test_update_skill_returns_runtime_error_when_rar_extractor_unavailable(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证更新时缺少 RAR 运行时解析器会返回明确错误。"""
    _mock_rar_runtime_unavailable(monkeypatch)
    skill = _seed_skills(db_session)
    client.app.dependency_overrides[get_current_active_user] = lambda: _override_current_user(
        user_id=101,
        email="skills-owner@example.com",
    )

    response = client.put(
        f"/api/v1/skills/{skill.id}",
        data={
            "description": "手动描述",
            "version": "v3.1.1",
            "labels": json.dumps(["代码协作"], ensure_ascii=False),
            "parse_package_metadata": "true",
        },
        files={
            "package_file": (
                "github-pr-assistant-v3.rar",
                io.BytesIO(_build_skill_rar("# Runtime Missing\n\n依赖缺失。")),
                "application/vnd.rar",
            )
        },
    )

    client.app.dependency_overrides.pop(get_current_active_user, None)

    assert response.status_code == 500
    assert response.json()["code"] == "RAR_RUNTIME_UNAVAILABLE"

def test_download_skill_package_preserves_rar_filename_and_content_type(
    client: TestClient,
    db_session: Session,
    fake_storage: FakeSkillPackageStorage,
) -> None:
    """验证下载 rar 包时会保留原始文件名和响应类型。"""
    skill = _seed_skills(db_session)
    skill.path = "skills/1/github-pr-assistant.rar"
    db_session.add(skill)
    db_session.commit()
    fake_storage.downloads[skill.path] = _build_skill_rar("# GitHub PR Assistant\n\nRAR 下载内容。")

    original_download_package = fake_storage.download_package

    def download_package_with_rar_content_type(*, path: str) -> SkillPackageDownloadResult:
        result = original_download_package(path=path)
        return SkillPackageDownloadResult(
            filename=result.filename,
            content=result.content,
            content_type="application/vnd.rar",
        )

    fake_storage.download_package = download_package_with_rar_content_type

    response = client.get("/api/v1/skills/download/GitHub PR Assistant")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.rar")
    assert "github-pr-assistant.rar" in response.headers["content-disposition"]

def test_download_skill_package_uses_skill_path_extension_when_filename_missing(
    client: TestClient,
    db_session: Session,
    fake_storage: FakeSkillPackageStorage,
) -> None:
    """验证下载文件名缺失时会优先使用 skill.path 中的 .rar 后缀。"""
    skill = _seed_skills(db_session)
    skill.path = "skills/1/writing-plans.rar"
    db_session.add(skill)
    db_session.commit()
    fake_storage.downloads[skill.path] = _build_skill_rar("# writing-plans\n\nRAR 下载内容。")

    original_download_package = fake_storage.download_package

    def download_package_without_filename(*, path: str) -> SkillPackageDownloadResult:
        result = original_download_package(path=path)
        return SkillPackageDownloadResult(
            filename="",
            content=result.content,
            content_type="application/vnd.rar",
        )

    fake_storage.download_package = download_package_without_filename

    response = client.get("/api/v1/skills/download/GitHub PR Assistant")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.rar")
    assert "GitHub-PR-Assistant-v1.8.4.rar" in response.headers["content-disposition"]

def test_download_skill_package_uses_content_type_when_filename_and_path_suffix_missing(
    client: TestClient,
    db_session: Session,
    fake_storage: FakeSkillPackageStorage,
) -> None:
    """验证文件名与路径都缺少后缀时仍可根据 content-type 推断 .rar。"""
    skill = _seed_skills(db_session)
    skill.path = "skills/1/writing-plans"
    db_session.add(skill)
    db_session.commit()
    fake_storage.downloads[skill.path] = _build_skill_rar("# writing-plans\n\nRAR 下载内容。")

    def download_package_without_filename(*, path: str) -> SkillPackageDownloadResult:
        return SkillPackageDownloadResult(
            filename="",
            content=fake_storage.downloads[path],
            content_type="application/vnd.rar",
        )

    fake_storage.download_package = download_package_without_filename

    response = client.get("/api/v1/skills/download/GitHub PR Assistant")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.rar")
    assert "GitHub-PR-Assistant-v1.8.4.rar" in response.headers["content-disposition"]

def test_download_skill_package_defaults_to_zip_when_extension_cannot_be_inferred(
    client: TestClient,
    db_session: Session,
    fake_storage: FakeSkillPackageStorage,
) -> None:
    """验证完全无法判断格式时仍回退为 .zip。"""
    skill = _seed_skills(db_session)
    skill.path = "skills/1/writing-plans"
    db_session.add(skill)
    db_session.commit()
    fake_storage.downloads[skill.path] = _build_skill_zip("# writing-plans\n\nZIP 下载内容。")

    def download_package_without_filename(*, path: str) -> SkillPackageDownloadResult:
        return SkillPackageDownloadResult(
            filename="",
            content=fake_storage.downloads[path],
            content_type="application/octet-stream",
        )

    fake_storage.download_package = download_package_without_filename

    response = client.get("/api/v1/skills/download/GitHub PR Assistant")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/octet-stream")
    assert "GitHub-PR-Assistant-v1.8.4.zip" in response.headers["content-disposition"]

