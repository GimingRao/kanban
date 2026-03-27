from __future__ import annotations

from app.api.reports import get_department_snapshot_endpoint
from app.core.db import Base
from app.core.models import CommitStat, DailyStat, Department, Repo, User
from scripts.render_department_snapshot import add_rank, render_html

from datetime import date, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker


@pytest.fixture
def db_session(tmp_path: Path) -> Session:
    db_path = tmp_path / "test_render_department_snapshot.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    testing_session_local = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    session = testing_session_local()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_render_html_contains_department_and_user_tables(db_session: Session) -> None:
    repo = Repo(repo_key="render-repo", name="Render Repo", web_url="https://example.com/render")
    db_session.add(repo)
    db_session.flush()

    root = Department(name="平台开发部", parent_id=None, path="500/")
    child = Department(name="后端组", parent_id=None, path="500/501/")
    child.parent_id = root.id
    db_session.add_all([root, child])
    db_session.flush()
    child.path = f"{root.path}501/"

    user = User(git_name="zhangsan", name="张三", department_id=child.id)
    db_session.add(user)
    db_session.flush()

    day = date(2026, 3, 20)
    db_session.add(DailyStat(repo_id=repo.id, user_id=user.id, day=day, added=123, commits_count=1))
    db_session.add(
        CommitStat(
            repo_id=repo.id,
            user_id=user.id,
            commit_url="render-1",
            patch_fingerprint="render-fp-1",
            committed_at=datetime(2026, 3, 20, 9, 0, 0),
            additions=123,
            files_changed=1,
            message="render",
            ai_generated_lines=45,
        )
    )
    db_session.commit()

    payload = get_department_snapshot_endpoint(
        department_id=root.id,
        start_date=date(2026, 3, 1),
        end_date=date(2026, 3, 27),
        sort="ai_ratio",
        limit_users=None,
        limit_departments=None,
        repo_id=-1,
        session=db_session,
    )
    html = render_html(add_rank(payload))

    assert "平台开发部 AI 排行榜" in html
    assert "直属子部门表现" in html
    assert "成员表现" in html
    assert "后端组" in html
    assert "张三" in html
    assert "36.6%" in html
