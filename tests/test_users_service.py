from __future__ import annotations

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import Base
from app.core.models import Department
from app.domain.users.service import resolve_user
from app.domain.users.worker_directory import WorkerDirectory, WorkerProfile

TEST_DATABASE_URL = "sqlite:///./test_users_service.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def test_resolve_user_creates_department_tree_from_worker_profile(monkeypatch) -> None:
    """worker_id 命中后应按部门路径逐级创建整棵部门树。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        directory = WorkerDirectory(
            {
                "10001": WorkerProfile(
                    worker_id="10001",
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
            worker_id="10001",
        )
        session.commit()

        departments = session.execute(select(Department).order_by(Department.id.asc())).scalars().all()
        assert [department.name for department in departments] == ["研发中心", "平台研发部", "后端组"]
        assert departments[0].parent_id is None
        assert departments[0].path.endswith(f"{departments[0].id}/")
        assert departments[1].parent_id == departments[0].id
        assert departments[1].path == f"{departments[0].path}{departments[1].id}/"
        assert departments[2].parent_id == departments[1].id
        assert departments[2].path == f"{departments[1].path}{departments[2].id}/"
        assert user.name == "张三"
        assert user.department_id == departments[2].id
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)