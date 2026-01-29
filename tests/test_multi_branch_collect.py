from app.domain.collector.service import merge_branch_stats


def test_merge_branch_stats_dedup_by_commit_sha() -> None:
    stats_by_branch = {
        "main": [
            {"commit_sha": "a"},
            {"commit_sha": "b"},
        ],
        "release": [
            {"commit_sha": "b"},
            {"commit_sha": "c"},
        ],
    }

    merged = merge_branch_stats(stats_by_branch)
    assert [item["commit_sha"] for item in merged] == ["a", "b", "c"]
