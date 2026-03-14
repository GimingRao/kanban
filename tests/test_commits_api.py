"""Commits API tests."""

from __future__ import annotations

from app.domain.commits import models


def test_commit_item_with_unassigned_department() -> None:
    """验证未分配部门用户的 CommitItem 结构。"""

    class MockRow:
        def __init__(self) -> None:
            self.commit_id = 1
            self.commit_url = "abc123"
            self.message = "test commit"
            self.committed_at = "2026-02-28 10:00:00"
            self.additions = 100
            self.files_changed = 1
            self.ai_generated_lines = 50
            self.user_id = 1
            self.git_name = "shiquan"
            self.user_name = "shiquan"
            self.dept_id = None
            self.dept_name = None
            self.repo_id = 1
            self.repo_name = "test-repo"
            self.web_url = "https://gitlab.com/test-repo"

    row = MockRow()
    ai_lines = int(row.ai_generated_lines or 0)
    additions = int(row.additions or 0)
    human_lines = additions - ai_lines
    ai_ratio = round(ai_lines / additions * 100, 2) if additions > 0 else 0.0

    item_dict = {
        "commit": {
            "id": int(row.commit_id),
            "url": row.commit_url,
            "message": row.message or "",
            "committed_at": row.committed_at,
        },
        "user": {
            "id": int(row.user_id),
            "name": row.user_name or "",
            "git_name": row.git_name,
            "department": {"id": -1, "name": "未分配部门"},
        },
        "repo": {"id": int(row.repo_id), "name": row.repo_name, "web_url": row.web_url or ""},
        "stats": {
            "additions": additions,
            "files_changed": int(row.files_changed or 0),
            "ai_lines": ai_lines,
            "human_lines": human_lines,
            "ai_ratio": ai_ratio,
        },
    }

    commit_item = models.CommitItem(**item_dict)
    assert commit_item.user.department.id == -1
    assert commit_item.user.department.name == "未分配部门"


def test_commit_item_with_assigned_department() -> None:
    """验证已分配部门用户的 CommitItem 结构。"""

    class MockRow:
        def __init__(self) -> None:
            self.commit_id = 1
            self.commit_url = "abc123"
            self.message = "test commit"
            self.committed_at = "2026-02-28 10:00:00"
            self.additions = 100
            self.files_changed = 1
            self.ai_generated_lines = 50
            self.user_id = 1
            self.git_name = "shiquan"
            self.user_name = "shiquan"
            self.dept_id = 5
            self.dept_name = "研发部"
            self.repo_id = 1
            self.repo_name = "test-repo"
            self.web_url = "https://gitlab.com/test-repo"

    row = MockRow()
    ai_lines = int(row.ai_generated_lines or 0)
    additions = int(row.additions or 0)
    human_lines = additions - ai_lines
    ai_ratio = round(ai_lines / additions * 100, 2) if additions > 0 else 0.0

    item_dict = {
        "commit": {
            "id": int(row.commit_id),
            "url": row.commit_url,
            "message": row.message or "",
            "committed_at": row.committed_at,
        },
        "user": {
            "id": int(row.user_id),
            "name": row.user_name or "",
            "git_name": row.git_name,
            "department": {"id": int(row.dept_id), "name": row.dept_name or "未分配部门"},
        },
        "repo": {"id": int(row.repo_id), "name": row.repo_name, "web_url": row.web_url or ""},
        "stats": {
            "additions": additions,
            "files_changed": int(row.files_changed or 0),
            "ai_lines": ai_lines,
            "human_lines": human_lines,
            "ai_ratio": ai_ratio,
        },
    }

    commit_item = models.CommitItem(**item_dict)
    assert commit_item.user.department.id == 5
    assert commit_item.user.department.name == "研发部"
