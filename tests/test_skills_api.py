"""Tests for Skills API endpoints."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

from app.api import create_app
from app.core.db import Base
from app.core.models import Skill
from app.domain.skills import models


# Test database setup
TEST_DATABASE_URL = "sqlite:///./test_skills.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture
def db_session() -> Session:
    """Create a test database session."""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(db_session: Session) -> TestClient:
    """Create a test client with database dependency override."""
    from app.api.dependencies import get_db_session

    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    return TestClient(app)


def test_create_skill(client: TestClient) -> None:
    """Test creating a new skill."""
    response = client.post(
        "/api/v1/skills",
        json={
            "name": "Python",
            "slug": "python",
            "description": "Python programming language",
            "category": "Programming Languages",
            "icon": "python",
            "color": "#3776AB",
            "display_order": 1,
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Python"
    assert data["slug"] == "python"
    assert data["category"] == "Programming Languages"
    assert "id" in data


def test_list_skills(client: TestClient, db_session: Session) -> None:
    """Test listing skills."""
    # Create test skills
    skill1 = Skill(
        name="JavaScript",
        slug="javascript",
        description="JavaScript programming language",
        category="Programming Languages",
        is_active=True,
        display_order=2,
    )
    skill2 = Skill(
        name="React",
        slug="react",
        description="React framework",
        category="Frontend",
        is_active=True,
        display_order=1,
    )
    db_session.add(skill1)
    db_session.add(skill2)
    db_session.commit()

    response = client.get("/api/v1/skills")
    assert response.status_code == 200
    data = response.json()
    assert "items" in data
    assert "total" in data
    assert data["total"] == 2
    assert len(data["items"]) == 2


def test_get_skill_categories(client: TestClient, db_session: Session) -> None:
    """Test getting skill categories."""
    # Create test skills with categories
    skill1 = Skill(
        name="Python",
        slug="python",
        category="Programming Languages",
        is_active=True,
        display_order=1,
    )
    skill2 = Skill(
        name="React",
        slug="react",
        category="Frontend",
        is_active=True,
        display_order=2,
    )
    db_session.add(skill1)
    db_session.add(skill2)
    db_session.commit()

    response = client.get("/api/v1/skills/categories")
    assert response.status_code == 200
    categories = response.json()
    assert isinstance(categories, list)
    assert "Programming Languages" in categories
    assert "Frontend" in categories


def test_get_skill_by_id(client: TestClient, db_session: Session) -> None:
    """Test getting a skill by ID."""
    skill = Skill(
        name="TypeScript",
        slug="typescript",
        description="TypeScript programming language",
        category="Programming Languages",
        is_active=True,
        display_order=1,
    )
    db_session.add(skill)
    db_session.commit()
    db_session.refresh(skill)

    response = client.get(f"/api/v1/skills/{skill.id}")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "TypeScript"
    assert data["slug"] == "typescript"


def test_update_skill(client: TestClient, db_session: Session) -> None:
    """Test updating a skill."""
    skill = Skill(
        name="Vue.js",
        slug="vuejs",
        description="Vue.js framework",
        category="Frontend",
        is_active=True,
        display_order=1,
    )
    db_session.add(skill)
    db_session.commit()
    db_session.refresh(skill)

    response = client.patch(
        f"/api/v1/skills/{skill.id}",
        json={
            "description": "Vue.js progressive framework",
            "color": "#42B883",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["description"] == "Vue.js progressive framework"
    assert data["color"] == "#42B883"


def test_delete_skill(client: TestClient, db_session: Session) -> None:
    """Test deleting a skill."""
    skill = Skill(
        name="Angular",
        slug="angular",
        description="Angular framework",
        category="Frontend",
        is_active=True,
        display_order=1,
    )
    db_session.add(skill)
    db_session.commit()
    db_session.refresh(skill)

    response = client.delete(f"/api/v1/skills/{skill.id}")
    assert response.status_code == 200
    data = response.json()
    assert data["deleted"] is True
    assert data["id"] == skill.id

    # Verify skill is deleted
    get_response = client.get(f"/api/v1/skills/{skill.id}")
    assert get_response.status_code == 404


def test_filter_skills_by_category(client: TestClient, db_session: Session) -> None:
    """Test filtering skills by category."""
    # Create test skills
    skill1 = Skill(
        name="Python",
        slug="python",
        category="Backend",
        is_active=True,
        display_order=1,
    )
    skill2 = Skill(
        name="React",
        slug="react",
        category="Frontend",
        is_active=True,
        display_order=2,
    )
    skill3 = Skill(
        name="Django",
        slug="django",
        category="Backend",
        is_active=True,
        display_order=3,
    )
    db_session.add(skill1)
    db_session.add(skill2)
    db_session.add(skill3)
    db_session.commit()

    response = client.get("/api/v1/skills?category=Backend")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 2
    skill_names = [item["name"] for item in data["items"]]
    assert "Python" in skill_names
    assert "Django" in skill_names
    assert "React" not in skill_names


def test_search_skills(client: TestClient, db_session: Session) -> None:
    """Test searching skills."""
    # Create test skills
    skill1 = Skill(
        name="Python",
        slug="python",
        description="Python programming language",
        is_active=True,
        display_order=1,
    )
    skill2 = Skill(
        name="JavaScript",
        slug="javascript",
        description="JavaScript programming language",
        is_active=True,
        display_order=2,
    )
    db_session.add(skill1)
    db_session.add(skill2)
    db_session.commit()

    response = client.get("/api/v1/skills?search=programming")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 2
