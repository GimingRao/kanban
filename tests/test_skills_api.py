"""Skills 接口测试。"""

from __future__ import annotations

import io
import json
import zipfile

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.api.dependencies import get_current_active_user, get_skill_package_storage
from app.core.db import Base
from app.core.models import Label, Skill, User
from app.domain.skills.storage import SkillPackageDownloadResult, SkillPackageUploadResult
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
    """创建绑定测试数据库和测试存储的 FastAPI 客户端。"""
    from app.api.dependencies import get_db_session

    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_skill_package_storage] = lambda: fake_storage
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


def _seed_user(db_session: Session, *, user_id: int, email: str) -> User:
    """写入测试所需的用户。"""
    user = User(
        id=user_id,
        name=f"用户{user_id}",
        email=email,
        password_hash="hashed",
        status="active",
        is_admin=False,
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


def _override_current_user(*, user_id: int, email: str) -> User:
    """构造用于依赖覆盖的当前用户对象。"""
    return User(
        id=user_id,
        name="当前用户",
        email=email,
        password_hash="hashed",
        status="active",
        is_admin=False,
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
