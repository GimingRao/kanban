from __future__ import annotations

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import Base
from app.core.models import Department, Repo, User
from app.domain.users.service import (
    _clear_repo_resolution_cache,
    _get_repo_resolution_cache_snapshot,
    refresh_repo_resolution_cache,
    resolve_repo,
    resolve_user,
)
from app.domain.users.worker_directory import WorkerDirectory, WorkerProfile
from app.utils import Normalizer

TEST_DATABASE_URL = "sqlite:///./test_users_service.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def test_resolve_user_creates_department_tree_from_worker_profile(monkeypatch) -> None:
    """合法 worker_id 命中后应按部门路径逐级创建部门树。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        directory = WorkerDirectory(
            {
                "100001": WorkerProfile(
                    worker_id="100001",
                    email="zhangsan@example.com",
                    name="张三",
                    department_path=("研发中心", "平台研发部", "后端组"),
                )
            }
        )
        monkeypatch.setattr("app.domain.users.service.get_worker_directory", lambda: directory)

        user = resolve_user(
            session,
            git_name="zhangsan",
            email="zhangsan@example.com",
            worker_id="100001",
        )
        session.commit()

        departments = session.execute(
            select(Department).order_by(Department.id.asc())
        ).scalars().all()
        assert [department.name for department in departments] == ["研发中心", "平台研发部", "后端组"]
        assert departments[0].parent_id is None
        assert departments[0].path.endswith(f"{departments[0].id}/")
        assert departments[1].parent_id == departments[0].id
        assert departments[1].path == f"{departments[0].path}{departments[1].id}/"
        assert departments[2].parent_id == departments[1].id
        assert departments[2].path == f"{departments[1].path}{departments[2].id}/"
        assert user.worker_id == "100001"
        assert user.name == "张三"
        assert user.department_id == departments[2].id
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_resolve_user_falls_back_to_worker_directory_email_when_worker_id_invalid(monkeypatch) -> None:
    """非法 worker_id 时应按 email 回查目录并补齐 worker_id 和部门。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        directory = WorkerDirectory(
            {
                "001508": WorkerProfile(
                    worker_id="001508",
                    email="raoyu@example.com",
                    name="饶宇",
                    department_path=("研发中心", "后端研发部"),
                )
            }
        )
        monkeypatch.setattr("app.domain.users.service.get_worker_directory", lambda: directory)

        user = resolve_user(
            session,
            git_name="raoyu",
            email="raoyu@example.com",
            worker_id="abc123",
        )
        session.commit()

        departments = session.execute(
            select(Department).order_by(Department.id.asc())
        ).scalars().all()
        assert user.worker_id == "001508"
        assert user.name == "饶宇"
        assert user.department_id == departments[-1].id
        assert [department.name for department in departments] == ["研发中心", "后端研发部"]
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_resolve_user_reuses_existing_user_by_worker_id_when_email_and_git_name_missing(monkeypatch) -> None:
    """AI 事件缺少邮箱和 git 名称时，应优先按合法工号复用已有用户。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        directory = WorkerDirectory(
            {
                "001187": WorkerProfile(
                    worker_id="001187",
                    email="weixin.zhang@ronds.com.cn",
                    name="张维新",
                    department_path=("平台研发中心", "内核组"),
                )
            }
        )
        monkeypatch.setattr("app.domain.users.service.get_worker_directory", lambda: directory)

        existing_user = User(
            git_name="zhangweixin",
            name="张维新",
            email="weixin.zhang@ronds.com.cn",
            worker_id="001187",
        )
        session.add(existing_user)
        session.commit()

        user = resolve_user(
            session,
            git_name=None,
            email=None,
            worker_id="001187",
        )
        session.commit()

        users = session.execute(select(User).order_by(User.id.asc())).scalars().all()
        assert user.id == existing_user.id
        assert len(users) == 1
        assert users[0].worker_id == "001187"
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_resolve_user_populates_email_from_worker_directory_when_worker_id_only(monkeypatch) -> None:
    """仅有合法工号且库内无匹配用户时，应回填飞书邮箱后再创建用户。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        directory = WorkerDirectory(
            {
                "001187": WorkerProfile(
                    worker_id="001187",
                    email="weixin.zhang@ronds.com.cn",
                    name="张维新",
                    department_path=("平台研发中心", "内核组"),
                )
            }
        )
        monkeypatch.setattr("app.domain.users.service.get_worker_directory", lambda: directory)

        user = resolve_user(
            session,
            git_name=None,
            email=None,
            worker_id="001187",
        )
        session.commit()

        assert user.email == "weixin.zhang@ronds.com.cn"
        assert user.worker_id == "001187"
        assert user.name == "张维新"
        departments = session.execute(
            select(Department).order_by(Department.id.asc())
        ).scalars().all()
        assert [department.name for department in departments] == ["平台研发中心", "内核组"]
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_resolve_repo_prefers_web_url_and_reuses_existing_repo() -> None:
    """验证仓库解析会优先按 web_url 复用已有仓库。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        _clear_repo_resolution_cache()
        existing_repo = Repo(
            repo_key="group/existing-repo",
            name="group/existing-repo",
            web_url="https://gitlab.example.com/group/existing-repo",
        )
        session.add(existing_repo)
        session.commit()

        repo = resolve_repo(
            session,
            repo_key="another/display-name",
            repo_url="https://gitlab.example.com/group/existing-repo.git",
        )

        assert repo is not None
        assert repo.id == existing_repo.id
        assert repo.repo_key == "group/existing-repo"
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_resolve_repo_matches_existing_repo_by_alias() -> None:
    """验证仓库解析会通过 aliases_json 命中已有仓库。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        _clear_repo_resolution_cache()
        existing_repo = Repo(
            repo_key="frontend/ronds-os-frontend",
            name="frontend/ronds-os-frontend",
            web_url="http://172.16.0.9:30000/frontend/ronds-os-frontend",
            aliases_json='["http://172.16.0.9:30000/yinrenjie/ronds-os-frontend"]',
        )
        session.add(existing_repo)
        session.commit()

        repo = resolve_repo(
            session,
            repo_key="yinrenjie/ronds-os-frontend",
            repo_url="http://172.16.0.9:30000/yinrenjie/ronds-os-frontend",
        )

        assert repo is not None
        assert repo.id == existing_repo.id
        assert _get_repo_resolution_cache_snapshot()["http://172.16.0.9:30000/yinrenjie/ronds-os-frontend"] == existing_repo.id
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_resolve_repo_matches_existing_repo_by_normalized_alias() -> None:
    """验证仓库别名会按现有 URL 规则标准化后参与匹配。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        _clear_repo_resolution_cache()
        existing_repo = Repo(
            repo_key="frontend/ronds-os-frontend",
            name="frontend/ronds-os-frontend",
            web_url="http://172.16.0.9:30000/frontend/ronds-os-frontend",
            aliases_json='["http://172.16.0.9:30000/yinrenjie/ronds-os-frontend.git/"]',
        )
        session.add(existing_repo)
        session.commit()

        repo = resolve_repo(
            session,
            repo_key="yinrenjie/ronds-os-frontend",
            repo_url="http://172.16.0.9:30000/yinrenjie/ronds-os-frontend/",
        )

        assert repo is not None
        assert repo.id == existing_repo.id
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_resolve_repo_requires_cache_refresh_after_alias_update() -> None:
    """验证手工修改 aliases_json 后需要显式刷新缓存才会命中新别名。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        _clear_repo_resolution_cache()
        existing_repo = Repo(
            repo_key="frontend/ronds-os-frontend",
            name="frontend/ronds-os-frontend",
            web_url="http://172.16.0.9:30000/frontend/ronds-os-frontend",
        )
        session.add(existing_repo)
        session.commit()

        refresh_repo_resolution_cache(session)
        existing_repo.aliases_json = '["http://172.16.0.9:30000/yinrenjie/ronds-os-frontend"]'
        session.commit()

        assert resolve_repo(
            session,
            repo_key=None,
            repo_url="http://172.16.0.9:30000/yinrenjie/ronds-os-frontend",
        ) is None

        refresh_repo_resolution_cache(session)
        repo = resolve_repo(
            session,
            repo_key=None,
            repo_url="http://172.16.0.9:30000/yinrenjie/ronds-os-frontend",
        )

        assert repo is not None
        assert repo.id == existing_repo.id
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_resolve_repo_prefers_repo_key_and_updates_web_url() -> None:
    """验证同一 repo_key 在 URL 不同的情况下仍会复用已有仓库。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        existing_repo = Repo(
            repo_key="os/ronds.os.kernel",
            name="os/ronds.os.kernel",
            web_url="http://172.16.0.9:30000/os/ronds.os.kernel",
        )
        session.add(existing_repo)
        session.commit()

        repo = resolve_repo(
            session,
            repo_key="os/ronds.os.kernel",
            repo_url="ssh://git@172.16.0.9:30001/os/ronds.os.kernel.git",
        )

        assert repo is not None
        assert repo.id == existing_repo.id
        assert repo.repo_key == "os/ronds.os.kernel"
        assert repo.web_url == "ssh://git@172.16.0.9:30001/os/ronds.os.kernel"
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_resolve_repo_backfills_project_name_when_missing() -> None:
    """验证仓库缺少项目名时会按新事件回填 project_name。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        existing_repo = Repo(
            repo_key="group/demo",
            name="group/demo",
            web_url="https://gitlab.example.com/group/demo",
            project_name=None,
        )
        session.add(existing_repo)
        session.commit()

        repo = resolve_repo(
            session,
            repo_key="group/demo",
            repo_url="https://gitlab.example.com/group/demo.git",
            project_name="upstream/project",
        )

        assert repo is not None
        assert repo.id == existing_repo.id
        assert repo.project_name == "upstream/project"
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_resolve_repo_keeps_existing_project_name() -> None:
    """验证仓库已有项目名时不会被新的 project_name 覆盖。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        existing_repo = Repo(
            repo_key="group/demo",
            name="group/demo",
            web_url="https://gitlab.example.com/group/demo",
            project_name="existing/project",
        )
        session.add(existing_repo)
        session.commit()

        repo = resolve_repo(
            session,
            repo_key="group/demo",
            repo_url="https://gitlab.example.com/group/demo.git",
            project_name="upstream/project",
        )

        assert repo is not None
        assert repo.id == existing_repo.id
        assert repo.project_name == "existing/project"
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_normalizer_repo_key_from_url_extracts_path_without_host() -> None:
    """验证 repo_key 会从 URL 中提取去掉域名后的路径。"""
    assert (
        Normalizer.repo_key_from_url("http://172.16.0.9:30000/taurus/ronds.taurus.git")
        == "taurus/ronds.taurus"
    )
