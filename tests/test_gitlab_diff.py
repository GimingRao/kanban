"""
测试 GitLab Commit Diff API 返回结构
用于查看重命名文件时的 diff 格式
"""
import requests
import json
from typing import Any


# GitLab 配置
GITLAB_BASE_URL = "http://172.16.0.9:30000"
GITLAB_TOKEN = "x8yac1_HNsuPy476xisv"

# 测试仓库配置
REPO_URL = "http://172.16.0.9:30000/taurus/ronds.taurus"
# 从 web_url 提取 project_path (需要对 / 进行 URL 编码)
PROJECT_PATH = "taurus%2Fronds.taurus"


def get_headers() -> dict[str, str]:
    """构建请求头"""
    return {
        "PRIVATE-TOKEN": GITLAB_TOKEN,
        "Content-Type": "application/json"
    }


def list_recent_commits(project_path: str, per_page: int = 20) -> list[dict[str, Any]]:
    """
    获取最近的 commits

    GET /projects/:id/repository/commits
    """
    url = f"{GITLAB_BASE_URL}/api/v4/projects/{project_path}/repository/commits"
    params = {"per_page": per_page, "with_stats": True}

    response = requests.get(url, headers=get_headers(), params=params, timeout=10)
    response.raise_for_status()
    return response.json()


def get_commit_diff(project_path: str, commit_sha: str) -> list[dict[str, Any]]:
    """
    获取指定 commit 的 diff（支持分页）

    GET /projects/:id/repository/commits/:sha/diff
    """
    url = f"{GITLAB_BASE_URL}/api/v4/projects/{project_path}/repository/commits/{commit_sha}/diff"
    all_diffs = []
    page = 1

    while True:
        params = {"per_page": 100, "page": page}
        response = requests.get(url, headers=get_headers(), params=params, timeout=10)
        response.raise_for_status()

        diffs = response.json()
        if not diffs:
            break

        all_diffs.extend(diffs)
        page += 1

    return all_diffs


def print_diff_analysis(diff_items: list[dict[str, Any]]) -> None:
    """分析并打印 diff 信息"""
    print(f"\n总共 {len(diff_items)} 个文件变更\n")

    for i, diff in enumerate(diff_items, 1):
        print(f"【文件 {i}】")
        print(f"  old_path: {diff.get('old_path')}")
        print(f"  new_path: {diff.get('new_path')}")
        print(f"  new_file: {diff.get('new_file')}")
        print(f"  renamed_file: {diff.get('renamed_file')}")
        print(f"  deleted_file: {diff.get('deleted_file')}")

        diff_text = diff.get('diff', '')
        if diff_text:
            # 只显示前几行
            lines = diff_text.split('\n')[:5]
            print(f"  diff (前5行):")
            for line in lines:
                print(f"    {line}")
        else:
            print(f"  diff: <空>")
        print()


def find_rename_commits(project_path: str, limit: int = 50) -> None:
    """查找包含重命名操作的 commit"""
    print(f"正在查找最近 {limit} 个 commits 中的重命名操作...\n")

    commits = list_recent_commits(project_path, per_page=limit)
    found_rename = False

    for commit in commits:
        commit_sha = commit.get('id')
        commit_title = commit.get('title', '')
        print(f"检查 commit: {commit_sha[:8]} - {commit_title[:60]}")

        try:
            diff_items = get_commit_diff(project_path, commit_sha)

            # 检查是否有重命名
            has_rename = any(d.get('renamed_file') for d in diff_items)

            if has_rename:
                found_rename = True
                print(f"  ⚠️  发现重命名操作！\n")
                print_diff_analysis(diff_items)
                print("=" * 80)
                break
        except requests.RequestException as e:
            print(f"  ❌ 获取 diff 失败: {e}\n")

    if not found_rename:
        print("\n未在最近的 commits 中找到重命名操作")
        print("你可以手动指定一个 commit SHA 来查看其 diff 结构")


def main():
    """主函数"""
    print("GitLab Commit Diff API 测试工具")
    print("=" * 80)
    print(f"GitLab URL: {GITLAB_BASE_URL}")
    print(f"Project: {REPO_URL}")
    print("=" * 80)

    # 方式1: 自动查找重命名 commit
    # find_rename_commits(PROJECT_PATH, limit=30)

    # 方式2: 手动指定 commit SHA (取消注释并修改)
    commit_sha = "621b39ebee9f1a40ac9d75f4816957e22c3e4ba7"
    diff_items = get_commit_diff(PROJECT_PATH, commit_sha)
    print_diff_analysis(diff_items)


if __name__ == "__main__":
    main()
