"""Tests for leaderboard API pagination and department filtering behavior."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from app.api import create_app
from app.core.db import Base
from app.core.models import CommitStat, DailyStat, Department, Repo, User

TEST_DATABASE_URL = "sqlite:///./test_leaderboards.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture
def db_session() -> Session:
    Path("test_leaderboards.db").unlink(missing_ok=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        Path("test_leaderboards.db").unlink(missing_ok=True)


@pytest.fixture
def client(db_session: Session) -> TestClient:
    from app.api.dependencies import get_db_session

    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    return TestClient(app)


def _seed_base_data(db_session: Session) -> dict[str, int]:
    repo = Repo(repo_key="repo-1", name="Repo 1", web_url="https://example.com/repo-1")
    db_session.add(repo)
    db_session.flush()

    dept_a = Department(name="Dept A", parent_id=None, path="/1")
    dept_b = Department(name="Dept B", parent_id=None, path="/2")
    dept_zero = Department(name="Dept Zero", parent_id=None, path="/3")
    db_session.add_all([dept_a, dept_b, dept_zero])
    db_session.flush()

    users = [
        User(git_name="alice", name="Alice Chen", department_id=dept_a.id),
        User(git_name="bob", name="Bob Li", department_id=dept_a.id),
        User(git_name="charlie", name="Charlie Wang", department_id=dept_b.id),
        User(git_name="delta_x", name="Delta", department_id=dept_b.id),
        User(git_name="zero_user", name="Zero User", department_id=dept_zero.id),
    ]
    db_session.add_all(users)
    db_session.flush()

    target_day = date(2026, 2, 10)
    db_session.add_all(
        [
            DailyStat(repo_id=repo.id, user_id=users[0].id, day=target_day, added=100, commits_count=2),
            DailyStat(repo_id=repo.id, user_id=users[1].id, day=target_day, added=50, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=users[2].id, day=target_day, added=30, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=users[3].id, day=target_day, added=20, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=users[4].id, day=target_day, added=0, commits_count=1),
        ]
    )

    commit_time = datetime(2026, 2, 10, 10, 0, 0)
    db_session.add_all(
        [
            CommitStat(repo_id=repo.id, user_id=users[0].id, commit_url="sha-1", patch_fingerprint="fp-1", committed_at=commit_time, additions=100, files_changed=1, message="c1", ai_generated_lines=60),
            CommitStat(repo_id=repo.id, user_id=users[1].id, commit_url="sha-2", patch_fingerprint="fp-2", committed_at=commit_time, additions=50, files_changed=1, message="c2", ai_generated_lines=10),
            CommitStat(repo_id=repo.id, user_id=users[2].id, commit_url="sha-3", patch_fingerprint="fp-3", committed_at=commit_time, additions=30, files_changed=1, message="c3", ai_generated_lines=15),
            CommitStat(repo_id=repo.id, user_id=users[3].id, commit_url="sha-4", patch_fingerprint="fp-4", committed_at=commit_time, additions=20, files_changed=1, message="c4", ai_generated_lines=10),
            CommitStat(repo_id=repo.id, user_id=users[4].id, commit_url="sha-5", patch_fingerprint="fp-5", committed_at=commit_time, additions=0, files_changed=1, message="c5", ai_generated_lines=0),
        ]
    )

    db_session.commit()

    return {"dept_zero_id": dept_zero.id, "zero_user_id": users[4].id}


def test_users_search_match_name(client: TestClient, db_session: Session) -> None:
    _seed_base_data(db_session)

    response = client.get(
        "/leaderboards/users",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28", "search": "Alice"},
    )
    assert response.status_code == 200
    data = response.json()

    assert data["pagination"]["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["user"]["name"] == "Alice Chen"


def test_users_search_match_git_name(client: TestClient, db_session: Session) -> None:
    _seed_base_data(db_session)

    response = client.get(
        "/leaderboards/users",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28", "search": "delta_"},
    )
    assert response.status_code == 200
    data = response.json()

    assert data["pagination"]["total"] == 1
    assert data["items"][0]["user"]["git_name"] == "delta_x"


def test_users_department_filter_includes_descendants(client: TestClient, db_session: Session) -> None:
    repo = Repo(repo_key="repo-dept-tree", name="Repo Dept Tree", web_url="https://example.com/repo-dept-tree")
    db_session.add(repo)
    db_session.flush()

    root = Department(name="Root Dept", parent_id=None, path="100/")
    db_session.add(root)
    db_session.flush()

    child = Department(name="Child Dept", parent_id=root.id, path=f"{root.path}101/")
    grandchild = Department(name="Grandchild Dept", parent_id=child.id, path=f"{child.path}102/")
    other = Department(name="Other Dept", parent_id=None, path="200/")
    db_session.add_all([child, grandchild, other])
    db_session.flush()

    root_user = User(git_name="root-user", name="Root User", department_id=root.id)
    child_user = User(git_name="child-user", name="Child User", department_id=child.id)
    grandchild_user = User(git_name="grandchild-user", name="Grandchild User", department_id=grandchild.id)
    other_user = User(git_name="other-user", name="Other User", department_id=other.id)
    db_session.add_all([root_user, child_user, grandchild_user, other_user])
    db_session.flush()

    target_day = date(2026, 2, 10)
    db_session.add_all(
        [
            DailyStat(repo_id=repo.id, user_id=root_user.id, day=target_day, added=30, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=child_user.id, day=target_day, added=20, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=grandchild_user.id, day=target_day, added=10, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=other_user.id, day=target_day, added=40, commits_count=1),
        ]
    )
    db_session.add_all(
        [
            CommitStat(repo_id=repo.id, user_id=root_user.id, commit_url="dept-tree-1", patch_fingerprint="dept-tree-fp-1", committed_at=datetime(2026, 2, 10, 10, 0, 0), additions=30, files_changed=1, message="root", ai_generated_lines=15),
            CommitStat(repo_id=repo.id, user_id=child_user.id, commit_url="dept-tree-2", patch_fingerprint="dept-tree-fp-2", committed_at=datetime(2026, 2, 10, 11, 0, 0), additions=20, files_changed=1, message="child", ai_generated_lines=8),
            CommitStat(repo_id=repo.id, user_id=grandchild_user.id, commit_url="dept-tree-3", patch_fingerprint="dept-tree-fp-3", committed_at=datetime(2026, 2, 10, 12, 0, 0), additions=10, files_changed=1, message="grandchild", ai_generated_lines=4),
            CommitStat(repo_id=repo.id, user_id=other_user.id, commit_url="dept-tree-4", patch_fingerprint="dept-tree-fp-4", committed_at=datetime(2026, 2, 10, 13, 0, 0), additions=40, files_changed=1, message="other", ai_generated_lines=20),
        ]
    )
    db_session.commit()

    response = client.get(
        "/leaderboards/users",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28", "department_id": root.id, "page_size": 50},
    )
    assert response.status_code == 200

    data = response.json()
    user_ids = [item["user"]["id"] for item in data["items"]]

    assert data["pagination"]["total"] == 3
    assert root_user.id in user_ids
    assert child_user.id in user_ids
    assert grandchild_user.id in user_ids
    assert other_user.id not in user_ids


def test_users_department_filter_can_be_combined_with_search_compatibly(client: TestClient, db_session: Session) -> None:
    repo = Repo(repo_key="repo-dept-search", name="Repo Dept Search", web_url="https://example.com/repo-dept-search")
    db_session.add(repo)
    db_session.flush()

    dept = Department(name="Search Dept", parent_id=None, path="300/")
    other_dept = Department(name="Other Search Dept", parent_id=None, path="400/")
    db_session.add_all([dept, other_dept])
    db_session.flush()

    matched_user = User(git_name="search-target", name="Search Target", department_id=dept.id)
    non_matched_user = User(git_name="search-other", name="Search Other", department_id=dept.id)
    outside_user = User(git_name="search-outside", name="Search Outside", department_id=other_dept.id)
    db_session.add_all([matched_user, non_matched_user, outside_user])
    db_session.flush()

    target_day = date(2026, 2, 11)
    db_session.add_all(
        [
            DailyStat(repo_id=repo.id, user_id=matched_user.id, day=target_day, added=50, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=non_matched_user.id, day=target_day, added=40, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=outside_user.id, day=target_day, added=30, commits_count=1),
        ]
    )
    db_session.add_all(
        [
            CommitStat(repo_id=repo.id, user_id=matched_user.id, commit_url="dept-search-1", patch_fingerprint="dept-search-fp-1", committed_at=datetime(2026, 2, 11, 10, 0, 0), additions=50, files_changed=1, message="match", ai_generated_lines=25),
            CommitStat(repo_id=repo.id, user_id=non_matched_user.id, commit_url="dept-search-2", patch_fingerprint="dept-search-fp-2", committed_at=datetime(2026, 2, 11, 11, 0, 0), additions=40, files_changed=1, message="other", ai_generated_lines=20),
            CommitStat(repo_id=repo.id, user_id=outside_user.id, commit_url="dept-search-3", patch_fingerprint="dept-search-fp-3", committed_at=datetime(2026, 2, 11, 12, 0, 0), additions=30, files_changed=1, message="outside", ai_generated_lines=15),
        ]
    )
    db_session.commit()

    response = client.get(
        "/leaderboards/users",
        params={
            "start_date": "2026-02-01",
            "end_date": "2026-02-28",
            "department_id": dept.id,
            "search": "Target",
            "page_size": 50,
        },
    )
    assert response.status_code == 200

    data = response.json()
    assert data["pagination"]["total"] == 1
    assert data["items"][0]["user"]["id"] == matched_user.id


def test_users_empty_search_equals_no_search(client: TestClient, db_session: Session) -> None:
    _seed_base_data(db_session)

    base_resp = client.get(
        "/leaderboards/users",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28", "page_size": 50},
    )
    empty_resp = client.get(
        "/leaderboards/users",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28", "search": "   ", "page_size": 50},
    )

    assert base_resp.status_code == 200
    assert empty_resp.status_code == 200

    base_data = base_resp.json()
    empty_data = empty_resp.json()

    assert empty_data["pagination"] == base_data["pagination"]
    assert [item["user"]["id"] for item in empty_data["items"]] == [item["user"]["id"] for item in base_data["items"]]


def test_users_exclude_zero_total_lines(client: TestClient, db_session: Session) -> None:
    seeded = _seed_base_data(db_session)

    response = client.get(
        "/leaderboards/users",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28", "page_size": 50},
    )
    assert response.status_code == 200
    data = response.json()

    user_ids = [item["user"]["id"] for item in data["items"]]
    assert seeded["zero_user_id"] not in user_ids


def test_departments_exclude_zero_total_lines(client: TestClient, db_session: Session) -> None:
    seeded = _seed_base_data(db_session)

    response = client.get(
        "/leaderboards/departments",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28", "page_size": 50},
    )
    assert response.status_code == 200
    data = response.json()

    dept_ids = [item["department"]["id"] for item in data["items"]]
    assert seeded["dept_zero_id"] not in dept_ids


def test_users_pagination_fields_and_rank_offset(client: TestClient, db_session: Session) -> None:
    _seed_base_data(db_session)

    response = client.get(
        "/leaderboards/users",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28", "sort": "total_lines", "page": 2, "page_size": 2},
    )
    assert response.status_code == 200
    data = response.json()

    assert data["pagination"] == {"total": 4, "page": 2, "page_size": 2, "total_pages": 2}
    assert len(data["items"]) == 2
    assert data["items"][0]["rank"] == 3
    assert data["items"][1]["rank"] == 4


def test_departments_pagination_fields_and_rank_offset(client: TestClient, db_session: Session) -> None:
    _seed_base_data(db_session)

    response = client.get(
        "/leaderboards/departments",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28", "sort": "total_lines", "page": 2, "page_size": 1},
    )
    assert response.status_code == 200
    data = response.json()

    assert data["pagination"] == {"total": 2, "page": 2, "page_size": 1, "total_pages": 2}
    assert len(data["items"]) == 1
    assert data["items"][0]["rank"] == 2


def test_departments_level2_includes_direct_child_department_users(client: TestClient, db_session: Session) -> None:
    repo = Repo(repo_key="repo-tree", name="Repo Tree", web_url="https://example.com/repo-tree")
    db_session.add(repo)
    db_session.flush()

    root = Department(name="Root", parent_id=None, path="1/")
    db_session.add(root)
    db_session.flush()

    level2 = Department(name="Level2", parent_id=root.id, path=f"{root.path}2/")
    db_session.add(level2)
    db_session.flush()

    level3 = Department(name="Level3", parent_id=level2.id, path=f"{level2.path}3/")
    db_session.add(level3)
    db_session.flush()

    level3_user = User(git_name="l3-user", name="Level3 User", department_id=level3.id)
    db_session.add(level3_user)
    db_session.flush()

    target_day = date(2026, 2, 10)
    db_session.add(DailyStat(repo_id=repo.id, user_id=level3_user.id, day=target_day, added=120, commits_count=2))
    db_session.add(
        CommitStat(repo_id=repo.id, user_id=level3_user.id, commit_url="tree-sha-1", patch_fingerprint="tree-fp-1", committed_at=datetime(2026, 2, 10, 10, 0, 0), additions=120, files_changed=1, message="tree commit", ai_generated_lines=72)
    )
    db_session.commit()

    response = client.get(
        "/leaderboards/departments",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28", "level": 2, "sort": "total_lines", "page_size": 50},
    )

    assert response.status_code == 200
    data = response.json()

    item = next((it for it in data["items"] if it["department"]["id"] == level2.id), None)
    assert item is not None
    assert item["metrics"]["total_lines"] == 120
    assert item["metrics"]["ai_lines"] == 72


def test_departments_level2_sums_direct_and_direct_child_users(client: TestClient, db_session: Session) -> None:
    repo = Repo(repo_key="repo-tree-2", name="Repo Tree 2", web_url="https://example.com/repo-tree-2")
    db_session.add(repo)
    db_session.flush()

    root = Department(name="Root2", parent_id=None, path="10/")
    db_session.add(root)
    db_session.flush()

    level2 = Department(name="Level2-2", parent_id=root.id, path=f"{root.path}11/")
    db_session.add(level2)
    db_session.flush()

    level3 = Department(name="Level3-2", parent_id=level2.id, path=f"{level2.path}12/")
    db_session.add(level3)
    db_session.flush()

    direct_user = User(git_name="direct-user", name="Direct User", department_id=level2.id)
    child_user = User(git_name="child-user", name="Child User", department_id=level3.id)
    db_session.add_all([direct_user, child_user])
    db_session.flush()

    target_day = date(2026, 2, 12)
    db_session.add_all(
        [
            DailyStat(repo_id=repo.id, user_id=direct_user.id, day=target_day, added=80, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=child_user.id, day=target_day, added=20, commits_count=1),
        ]
    )
    db_session.add_all(
        [
            CommitStat(repo_id=repo.id, user_id=direct_user.id, commit_url="tree2-sha-1", patch_fingerprint="tree2-fp-1", committed_at=datetime(2026, 2, 12, 10, 0, 0), additions=80, files_changed=1, message="direct commit", ai_generated_lines=40),
            CommitStat(repo_id=repo.id, user_id=child_user.id, commit_url="tree2-sha-2", patch_fingerprint="tree2-fp-2", committed_at=datetime(2026, 2, 12, 11, 0, 0), additions=20, files_changed=1, message="child commit", ai_generated_lines=10),
        ]
    )
    db_session.commit()

    response = client.get(
        "/leaderboards/departments",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28", "level": 2, "sort": "total_lines", "page_size": 50},
    )

    assert response.status_code == 200
    data = response.json()

    item = next((it for it in data["items"] if it["department"]["id"] == level2.id), None)
    assert item is not None
    assert item["metrics"]["total_lines"] == 100
    assert item["metrics"]["ai_lines"] == 50


def test_departments_level3_includes_direct_child_department_users(client: TestClient, db_session: Session) -> None:
    repo = Repo(repo_key="repo-tree-3", name="Repo Tree 3", web_url="https://example.com/repo-tree-3")
    db_session.add(repo)
    db_session.flush()

    root = Department(name="Root3", parent_id=None, path="20/")
    db_session.add(root)
    db_session.flush()

    level2 = Department(name="Level2-3", parent_id=root.id, path=f"{root.path}21/")
    db_session.add(level2)
    db_session.flush()

    level3 = Department(name="Level3-3", parent_id=level2.id, path=f"{level2.path}22/")
    db_session.add(level3)
    db_session.flush()

    level4 = Department(name="Level4-3", parent_id=level3.id, path=f"{level3.path}23/")
    db_session.add(level4)
    db_session.flush()

    direct_user = User(git_name="l3-direct", name="L3 Direct", department_id=level3.id)
    child_user = User(git_name="l4-child", name="L4 Child", department_id=level4.id)
    db_session.add_all([direct_user, child_user])
    db_session.flush()

    target_day = date(2026, 2, 15)
    db_session.add_all(
        [
            DailyStat(repo_id=repo.id, user_id=direct_user.id, day=target_day, added=50, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=child_user.id, day=target_day, added=30, commits_count=1),
        ]
    )
    db_session.add_all(
        [
            CommitStat(repo_id=repo.id, user_id=direct_user.id, commit_url="tree3-sha-1", patch_fingerprint="tree3-fp-1", committed_at=datetime(2026, 2, 15, 10, 0, 0), additions=50, files_changed=1, message="l3 direct", ai_generated_lines=20),
            CommitStat(repo_id=repo.id, user_id=child_user.id, commit_url="tree3-sha-2", patch_fingerprint="tree3-fp-2", committed_at=datetime(2026, 2, 15, 11, 0, 0), additions=30, files_changed=1, message="l4 child", ai_generated_lines=12),
        ]
    )
    db_session.commit()

    response = client.get(
        "/leaderboards/departments",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28", "level": 3, "sort": "total_lines", "page_size": 50},
    )

    assert response.status_code == 200
    data = response.json()

    item = next((it for it in data["items"] if it["department"]["id"] == level3.id), None)
    assert item is not None
    assert item["metrics"]["total_lines"] == 80
    assert item["metrics"]["ai_lines"] == 32


def test_users_sort_by_ai_ratio_desc(client: TestClient, db_session: Session) -> None:
    _seed_base_data(db_session)

    response = client.get(
        "/leaderboards/users",
        params={"start_date": "2026-02-01", "end_date": "2026-02-28", "sort": "ai_ratio", "page_size": 50},
    )
    assert response.status_code == 200
    data = response.json()

    ratios = [item["metrics"]["ai_ratio"] for item in data["items"]]
    assert ratios == sorted(ratios, reverse=True)


def test_users_leaderboard_aggregates_within_date_range(client: TestClient, db_session: Session) -> None:
    repo = Repo(repo_key="repo-range", name="Repo Range", web_url="https://example.com/repo-range")
    dept = Department(name="Dept Range", parent_id=None, path="/10")
    user = User(git_name="range-user", name="Range User", department_id=None)
    db_session.add_all([repo, dept, user])
    db_session.flush()
    user.department_id = dept.id

    db_session.add_all(
        [
            DailyStat(repo_id=repo.id, user_id=user.id, day=date(2026, 3, 1), added=10, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=user.id, day=date(2026, 3, 5), added=20, commits_count=1),
            DailyStat(repo_id=repo.id, user_id=user.id, day=date(2026, 3, 6), added=999, commits_count=1),
        ]
    )
    db_session.add_all(
        [
            CommitStat(repo_id=repo.id, user_id=user.id, commit_url="range-1", patch_fingerprint="range-fp-1", committed_at=datetime(2026, 3, 1, 10, 0, 0), additions=10, files_changed=1, message="range 1", ai_generated_lines=4),
            CommitStat(repo_id=repo.id, user_id=user.id, commit_url="range-2", patch_fingerprint="range-fp-2", committed_at=datetime(2026, 3, 5, 10, 0, 0), additions=20, files_changed=1, message="range 2", ai_generated_lines=8),
            CommitStat(repo_id=repo.id, user_id=user.id, commit_url="range-3", patch_fingerprint="range-fp-3", committed_at=datetime(2026, 3, 6, 10, 0, 0), additions=999, files_changed=1, message="range 3", ai_generated_lines=999),
        ]
    )
    db_session.commit()

    response = client.get(
        "/leaderboards/users",
        params={"start_date": "2026-03-01", "end_date": "2026-03-05", "page_size": 50},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["period"] == {"start_date": "2026-03-01", "end_date": "2026-03-05"}
    assert data["items"][0]["metrics"]["total_lines"] == 30
    assert data["items"][0]["metrics"]["ai_lines"] == 12


def test_leaderboards_reject_invalid_date_range(client: TestClient, db_session: Session) -> None:
    _seed_base_data(db_session)

    response = client.get(
        "/leaderboards/users",
        params={"start_date": "2026-03-10", "end_date": "2026-03-05"},
    )

    assert response.status_code == 400
    assert "must be before or equal to end_date" in response.json()["detail"]


def test_leaderboards_reject_future_end_date(client: TestClient, db_session: Session) -> None:
    _seed_base_data(db_session)

    response = client.get(
        "/leaderboards/departments",
        params={"start_date": "2026-03-01", "end_date": "2026-03-27"},
    )

    assert response.status_code == 400
    assert "cannot be later than today" in response.json()["detail"]


def test_leaderboards_reject_too_large_date_range(client: TestClient, db_session: Session) -> None:
    _seed_base_data(db_session)

    response = client.get(
        "/leaderboards/departments",
        params={"start_date": "2025-12-01", "end_date": "2026-03-26"},
    )

    assert response.status_code == 400
    assert "cannot exceed 93 days" in response.json()["detail"]
