"""Tests for BI home overview API."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api import create_app
from app.core.db import Base
from app.core.models import CommitStat, DailyStat, Department, Label, Repo, Skill, SkillLabel, SkillStar, User

TEST_DATABASE_URL = "sqlite:///./test_bi_home.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture
def db_session() -> Session:
    Path("test_bi_home.db").unlink(missing_ok=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
        Path("test_bi_home.db").unlink(missing_ok=True)


@pytest.fixture
def client(db_session: Session) -> TestClient:
    from app.api.dependencies import get_db_session

    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    return TestClient(app)


def _seed_bi_overview_data(db_session: Session) -> dict[str, int]:
    repo = Repo(repo_key="repo-bi-home", name="Repo BI Home", web_url="https://example.com/repo-bi-home")
    root = Department(name="Org", parent_id=None, path="100/")
    db_session.add_all([repo, root])
    db_session.flush()

    team_a = Department(name="Team A", parent_id=root.id, path="100/101/")
    team_b = Department(name="Team B", parent_id=root.id, path="100/102/")
    team_c = Department(name="Team C", parent_id=root.id, path="100/103/")
    db_session.add_all([team_a, team_b, team_c])
    db_session.flush()

    squad_a = Department(name="Squad A1", parent_id=team_a.id, path="100/101/201/")
    squad_b = Department(name="Squad B1", parent_id=team_b.id, path="100/102/202/")
    squad_c = Department(name="Squad C1", parent_id=team_c.id, path="100/103/203/")
    db_session.add_all([squad_a, squad_b, squad_c])
    db_session.flush()

    alice = User(git_name="alice", name="Alice Chen", department_id=squad_a.id)
    bob = User(git_name="bob", name="Bob Li", department_id=squad_b.id)
    dave = User(git_name="dave", name="Dave Xu", department_id=squad_b.id)
    carol = User(git_name="carol", name="Carol Wang", department_id=squad_c.id)
    eve = User(git_name="eve", name="Eve Zhao", department_id=squad_c.id)
    tiny = User(git_name="tiny", name="Tiny User", department_id=squad_a.id)
    db_session.add_all([alice, bob, dave, carol, eve, tiny])
    db_session.flush()

    today = date.today()
    commit_time = datetime.combine(today, datetime.min.time()).replace(hour=10, minute=0, second=0)
    daily_rows = [
        DailyStat(repo_id=repo.id, user_id=alice.id, day=today, added=1000, commits_count=10),
        DailyStat(repo_id=repo.id, user_id=bob.id, day=today, added=50, commits_count=1),
        DailyStat(repo_id=repo.id, user_id=dave.id, day=today, added=700, commits_count=7),
        DailyStat(repo_id=repo.id, user_id=carol.id, day=today, added=800, commits_count=8),
        DailyStat(repo_id=repo.id, user_id=eve.id, day=today, added=400, commits_count=4),
        DailyStat(repo_id=repo.id, user_id=tiny.id, day=today, added=10, commits_count=1),
    ]
    commit_rows = [
        CommitStat(
            repo_id=repo.id,
            user_id=alice.id,
            commit_url="alice-1",
            patch_fingerprint="alice-fp-1",
            committed_at=commit_time,
            additions=1000,
            files_changed=2,
            message="alice",
            ai_generated_lines=350,
        ),
        CommitStat(
            repo_id=repo.id,
            user_id=bob.id,
            commit_url="bob-1",
            patch_fingerprint="bob-fp-1",
            committed_at=commit_time,
            additions=50,
            files_changed=1,
            message="bob",
            ai_generated_lines=40,
        ),
        CommitStat(
            repo_id=repo.id,
            user_id=dave.id,
            commit_url="dave-1",
            patch_fingerprint="dave-fp-1",
            committed_at=commit_time,
            additions=700,
            files_changed=2,
            message="dave",
            ai_generated_lines=140,
        ),
        CommitStat(
            repo_id=repo.id,
            user_id=carol.id,
            commit_url="carol-1",
            patch_fingerprint="carol-fp-1",
            committed_at=commit_time,
            additions=800,
            files_changed=2,
            message="carol",
            ai_generated_lines=160,
        ),
        CommitStat(
            repo_id=repo.id,
            user_id=eve.id,
            commit_url="eve-1",
            patch_fingerprint="eve-fp-1",
            committed_at=commit_time,
            additions=400,
            files_changed=1,
            message="eve",
            ai_generated_lines=80,
        ),
        CommitStat(
            repo_id=repo.id,
            user_id=tiny.id,
            commit_url="tiny-1",
            patch_fingerprint="tiny-fp-1",
            committed_at=commit_time,
            additions=10,
            files_changed=1,
            message="tiny",
            ai_generated_lines=10,
        ),
    ]
    db_session.add_all(daily_rows + commit_rows)
    db_session.flush()

    ai_label = Label(name="AI")
    review_label = Label(name="Review")
    docs_label = Label(name="Docs")
    tests_label = Label(name="Tests")
    db_session.add_all([ai_label, review_label, docs_label, tests_label])
    db_session.flush()

    skill_alpha = Skill(name="alpha", version="1.0.0", user_id=alice.id, description="alpha", path="alpha.zip", download_count=12)
    skill_beta = Skill(name="beta", version="1.0.0", user_id=bob.id, description="beta", path="beta.zip", download_count=7)
    skill_gamma = Skill(name="gamma", version="1.0.0", user_id=carol.id, description="gamma", path="gamma.zip", download_count=5)
    skill_delta = Skill(name="delta", version="1.0.0", user_id=dave.id, description="delta", path="delta.zip", download_count=3)
    db_session.add_all([skill_alpha, skill_beta, skill_gamma, skill_delta])
    db_session.flush()

    db_session.add_all(
        [
            SkillLabel(skill_id=skill_alpha.id, label_id=ai_label.id),
            SkillLabel(skill_id=skill_alpha.id, label_id=review_label.id),
            SkillLabel(skill_id=skill_beta.id, label_id=ai_label.id),
            SkillLabel(skill_id=skill_beta.id, label_id=docs_label.id),
            SkillLabel(skill_id=skill_gamma.id, label_id=review_label.id),
            SkillLabel(skill_id=skill_gamma.id, label_id=tests_label.id),
            SkillLabel(skill_id=skill_delta.id, label_id=ai_label.id),
        ]
    )
    db_session.add_all(
        [
            SkillStar(skill_id=skill_alpha.id, user_id=bob.id),
            SkillStar(skill_id=skill_alpha.id, user_id=carol.id),
            SkillStar(skill_id=skill_beta.id, user_id=alice.id),
        ]
    )
    db_session.commit()

    return {
        "repo_id": repo.id,
        "alice_id": alice.id,
        "bob_id": bob.id,
        "tiny_id": tiny.id,
        "team_a_id": team_a.id,
        "team_b_id": team_b.id,
        "team_c_id": team_c.id,
    }


def test_bi_home_overview_returns_new_overview_contract(client: TestClient, db_session: Session) -> None:
    seeded = _seed_bi_overview_data(db_session)
    response = client.get("/bi/home/ai-overview")
    assert response.status_code == 200

    data = response.json()
    today = date.today().isoformat()

    assert "skills_trend" not in data
    assert data["summary_cards"]["today"]["period"] == {"start_date": today, "end_date": today}
    assert data["summary_cards"]["last_7_days"]["period"]["end_date"] == today
    assert data["summary_cards"]["today"]["summary"]["total_lines"] == 2960
    assert data["summary_cards"]["today"]["summary"]["ai_lines"] == 780
    assert data["summary_cards"]["skills"] == {
        "total_skills": 4,
        "total_downloads": 27,
        "total_stars": 3,
    }

    assert data["trend"]["period"] == {
        "start_date": (date.today() - timedelta(days=29)).isoformat(),
        "end_date": today,
    }
    assert len(data["trend"]["data_points"]) == 30

    assert data["rankings"]["personal_rules"] == {
        "min_total_lines": 300,
        "min_commits": 2,
    }
    assert data["rankings"]["department_level2_rules"] == {
        "min_total_lines": 1000,
        "min_commits": 3,
    }
    assert data["rankings"]["department_level3_rules"] == {
        "min_total_lines": 600,
        "min_commits": 2,
    }

    personal_top10 = data["rankings"]["personal_top10"]
    department_level2_topn = data["rankings"]["department_level2_topn"]
    department_level3_heatmap_items = data["rankings"]["department_level3_heatmap_items"]

    assert [item["user"]["name"] for item in personal_top10] == ["Alice Chen", "Carol Wang", "Dave Xu", "Eve Zhao"]
    assert personal_top10[0]["metrics"]["ai_ratio"] > personal_top10[1]["metrics"]["ai_ratio"]
    assert personal_top10[1]["metrics"]["ai_ratio"] == personal_top10[2]["metrics"]["ai_ratio"]
    assert personal_top10[1]["metrics"]["total_lines"] > personal_top10[2]["metrics"]["total_lines"]
    assert all(item["qualified"] is True for item in personal_top10)
    assert all(item["user"]["id"] != seeded["tiny_id"] for item in personal_top10)

    assert [item["department"]["name"] for item in department_level2_topn] == ["Team A", "Team C"]
    assert [item["department"]["name"] for item in department_level3_heatmap_items] == ["Squad A1", "Squad B1", "Squad C1"]
    assert department_level2_topn[0]["qualified"] is True
    assert department_level3_heatmap_items[0]["qualified"] is True

    scopes = {scope["scope"]: scope for scope in data["distribution"]["scopes"]}
    assert scopes["personal"]["qualified_entities"] == 4
    assert scopes["personal"]["total_entities"] == 4
    assert sum(bucket["count"] for bucket in scopes["personal"]["buckets"]) == 4
    assert scopes["department_level2"]["total_entities"] == 2
    assert scopes["department_level3"]["total_entities"] == 3

    top_tags = data["skill_tag_composition"]["top_tags"]
    assert data["skill_tag_composition"]["total_labeled_skills"] == 4
    assert len(top_tags) == 4
    assert [item["tag"] for item in top_tags] == ["AI", "Review", "Docs", "Tests"]
    assert top_tags[0]["count"] == 3
    assert top_tags[0]["ratio"] == 0.75
    assert all(item["ratio"] <= 1 for item in top_tags)
    assert all("skills_trend" not in item for item in top_tags)
    assert all(item["tag"] for item in top_tags)

    personal_bucket_counts = {bucket["key"]: bucket["count"] for bucket in scopes["personal"]["buckets"]}
    level3_bucket_counts = {bucket["key"]: bucket["count"] for bucket in scopes["department_level3"]["buckets"]}
    assert personal_bucket_counts["20_40"] == 4
    assert level3_bucket_counts["20_40"] == 3
    assert scopes["personal"]["label"] == "个人分布"
    assert data["rankings"]["period"] == {
        "start_date": (date.today() - timedelta(days=6)).isoformat(),
        "end_date": today,
    }
    assert data["distribution"]["period"] == {
        "start_date": (date.today() - timedelta(days=6)).isoformat(),
        "end_date": today,
    }

    assert seeded["repo_id"] > 0
    assert seeded["alice_id"] > 0
    assert seeded["team_a_id"] > 0
    assert seeded["team_b_id"] > 0
    assert seeded["team_c_id"] > 0


def test_bi_home_overview_returns_empty_skill_tag_composition_without_skills(client: TestClient, db_session: Session) -> None:
    repo = Repo(repo_key="repo-empty-skills", name="Repo Empty Skills", web_url="https://example.com/repo-empty-skills")
    db_session.add(repo)
    db_session.commit()

    response = client.get("/bi/home/ai-overview")
    assert response.status_code == 200

    data = response.json()
    assert data["summary_cards"]["skills"] == {
        "total_skills": 0,
        "total_downloads": 0,
        "total_stars": 0,
    }
    assert data["skill_tag_composition"] == {
        "total_labeled_skills": 0,
        "top_tags": [],
    }
    assert "skills_trend" not in data

    scopes = {scope["scope"]: scope for scope in data["distribution"]["scopes"]}
    assert scopes["personal"]["total_entities"] == 0
    assert scopes["department_level2"]["total_entities"] == 0
    assert scopes["department_level3"]["total_entities"] == 0
    assert all(bucket["count"] == 0 for scope in scopes.values() for bucket in scope["buckets"])

    assert data["rankings"]["personal_top10"] == []
    assert data["rankings"]["department_level2_topn"] == []
    assert data["rankings"]["department_level3_heatmap_items"] == []

    assert len(data["trend"]["data_points"]) == 30
    assert data["summary_cards"]["today"]["summary"]["total_lines"] == 0
    assert data["summary_cards"]["last_7_days"]["summary"]["total_lines"] == 0

    today = date.today().isoformat()
    assert data["summary_cards"]["today"]["period"] == {"start_date": today, "end_date": today}
    assert data["rankings"]["period"]["end_date"] == today
    assert data["distribution"]["period"]["end_date"] == today

    assert data["rankings"]["personal_rules"] == {
        "min_total_lines": 300,
        "min_commits": 2,
    }
    assert data["rankings"]["department_level2_rules"] == {
        "min_total_lines": 1000,
        "min_commits": 3,
    }
    assert data["rankings"]["department_level3_rules"] == {
        "min_total_lines": 600,
        "min_commits": 2,
    }

    assert data["generated_at"]
    assert len(data["distribution"]["scopes"]) == 3
    assert all(scope["qualified_entities"] == 0 for scope in data["distribution"]["scopes"])
    assert len(data["distribution"]["scopes"][0]["buckets"]) == 5
    assert data["summary_cards"]["today"]["summary"]["ai_lines"] == 0
    assert data["summary_cards"]["last_7_days"]["summary"]["ai_lines"] == 0
    assert data["trend"]["summary"]["total_lines"] == 0


# noqa: PLR0915
# The assertions are intentionally explicit to lock the new API contract.
