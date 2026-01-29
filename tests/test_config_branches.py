from app.core.config import RepoConfig


def test_repo_config_branches_dedup_and_strip() -> None:
    repo = RepoConfig(
        name="repo",
        web_url="https://example.com/repo",
        branches=[" main ", "main", "release", ""],
    )
    assert repo.branches == ["main", "release"]


def test_repo_config_branch_fallback() -> None:
    repo = RepoConfig(
        name="repo",
        web_url="https://example.com/repo",
        branch="main",
    )
    assert repo.branches == ["main"]


def test_repo_config_branches_override_branch() -> None:
    repo = RepoConfig(
        name="repo",
        web_url="https://example.com/repo",
        branch="main",
        branches=["dev"],
    )
    assert repo.branches == ["dev"]
