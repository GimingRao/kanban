from __future__ import annotations

import pytest

from app.domain.collector.gitlab import GitLabClient


@pytest.mark.parametrize(
    ("web_url", "expected"),
    [
        ("https://gitlab.com/group/project", "https://gitlab.com"),
        ("http://172.16.0.9:30000/group/project", "http://172.16.0.9:30000"),
        ("https://gitlab.company.com/a/b/project.git", "https://gitlab.company.com"),
    ],
)
def test_get_base_url_from_web_url(web_url: str, expected: str) -> None:
    client = GitLabClient.__new__(GitLabClient)
    assert client._get_base_url_from_web_url(web_url) == expected


@pytest.mark.parametrize(
    ("web_url", "expected"),
    [
        ("https://gitlab.com/group/project", "group/project"),
        ("http://172.16.0.9:30000/group/project", "group/project"),
        ("https://gitlab.company.com/a/b/project.git", "a/b/project"),
    ],
)
def test_get_project_path_from_url(web_url: str, expected: str) -> None:
    client = GitLabClient.__new__(GitLabClient)
    assert client._get_project_path_from_url(web_url) == expected


@pytest.mark.parametrize("web_url", ["", "group/project", "https://gitlab.com"])
def test_invalid_web_url_raises_value_error(web_url: str) -> None:
    client = GitLabClient.__new__(GitLabClient)
    with pytest.raises(ValueError):
        client._get_project_path_from_url(web_url)
