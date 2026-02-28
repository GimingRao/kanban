"""Commits API tests - 测试未分配部门用户场景"""

from __future__ import annotations

from app.domain.commits import models, queries
from app.core.models import CommitStat, DailyStat, Department, Repo, User


def test_commit_item_with_unassigned_department() -> None:
    """测试未分配部门用户的 commit item 格式化"""
    # 模拟未分配部门用户的查询结果行
    class MockRow:
        def __init__(self):
            self.commit_id = 1
            self.commit_sha = "abc123"
            self.message = "test commit"
            self.committed_at = "2026-02-28 10:00:00"
            self.additions = 100
            self.files_changed = 1
            self.ai_generated_lines = 50
            self.user_id = 1
            self.username = "shiquan"
            self.user_name = "shiquan"
            self.dept_id = None  # 未分配部门
            self.dept_name = None
            self.repo_id = 1
            self.repo_name = "test-repo"
            self.web_url = "https://gitlab.com/test-repo"

    row = MockRow()
    ai_lines = int(row.ai_generated_lines or 0)
    additions = int(row.additions or 0)
    human_lines = additions - ai_lines
    ai_ratio = round(ai_lines / additions * 100, 2) if additions > 0 else 0.0

    # 格式化为 commit item 字典（与 queries.py 中的格式化逻辑一致）
    item_dict = {
        "commit": {
            "id": int(row.commit_id),
            "sha": row.commit_sha,
            "message": row.message or "",
            "committed_at": row.committed_at,
        },
        "user": {
            "id": int(row.user_id),
            "name": row.user_name or "",
            "username": row.username,
            "department": {
                "id": int(row.dept_id) if row.dept_id is not None else -1,
                "name": row.dept_name or "未分配部门",
            },
        },
        "repo": {
            "id": int(row.repo_id),
            "name": row.repo_name,
            "web_url": row.web_url or "",
        },
        "stats": {
            "additions": additions,
            "files_changed": int(row.files_changed or 0),
            "ai_lines": ai_lines,
            "human_lines": human_lines,
            "ai_ratio": ai_ratio,
        },
    }

    # 验证 department.id 不为 None，且值为 -1
    assert item_dict["user"]["department"]["id"] == -1
    # 验证 department.name 有默认值
    assert item_dict["user"]["department"]["name"] == "未分配部门"

    # 验证可以成功创建 CommitItem（Pydantic 验证）
    commit_item = models.CommitItem(**item_dict)
    assert commit_item is not None
    assert commit_item.user.department.id == -1
    assert commit_item.user.department.name == "未分配部门"


def test_commit_item_with_assigned_department() -> None:
    """测试已分配部门用户的 commit item 格式化"""
    # 模拟已分配部门用户的查询结果行
    class MockRow:
        def __init__(self):
            self.commit_id = 1
            self.commit_sha = "abc123"
            self.message = "test commit"
            self.committed_at = "2026-02-28 10:00:00"
            self.additions = 100
            self.files_changed = 1
            self.ai_generated_lines = 50
            self.user_id = 1
            self.username = "shiquan"
            self.user_name = "shiquan"
            self.dept_id = 5  # 已分配部门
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
            "sha": row.commit_sha,
            "message": row.message or "",
            "committed_at": row.committed_at,
        },
        "user": {
            "id": int(row.user_id),
            "name": row.user_name or "",
            "username": row.username,
            "department": {
                "id": int(row.dept_id) if row.dept_id is not None else -1,
                "name": row.dept_name or "未分配部门",
            },
        },
        "repo": {
            "id": int(row.repo_id),
            "name": row.repo_name,
            "web_url": row.web_url or "",
        },
        "stats": {
            "additions": additions,
            "files_changed": int(row.files_changed or 0),
            "ai_lines": ai_lines,
            "human_lines": human_lines,
            "ai_ratio": ai_ratio,
        },
    }

    # 验证已分配部门的用户 department.id 正常
    assert item_dict["user"]["department"]["id"] == 5
    assert item_dict["user"]["department"]["name"] == "研发部"

    # 验证可以成功创建 CommitItem
    commit_item = models.CommitItem(**item_dict)
    assert commit_item is not None
    assert commit_item.user.department.id == 5
    assert commit_item.user.department.name == "研发部"


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
