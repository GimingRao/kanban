"""排行榜排序功能使用示例。"""

from __future__ import annotations

import requests
from typing import Any


def get_leaderboard(
    base_url: str,
    repo_id: int,
    sort_by: str = "net",
    months: int = 3,
    limit: int = 20,
) -> dict[str, Any]:
    """获取排行榜数据。

    Args:
        base_url: API 基础 URL，如 "http://localhost:8000/api"
        repo_id: 仓库 ID
        sort_by: 排序字段，可选值:
            - net: 按净增行数排序（默认）
            - additions: 按新增代码行数排序
            - commits_count: 按提交次数排序
            - ai_generated_lines: 按AI生成代码行数排序
            - ai_generated_ratio: 按AI生成代码占比排序
        months: 统计月数
        limit: 返回条数

    Returns:
        排行榜数据
    """
    url = f"{base_url}/repos/{repo_id}/leaderboard"
    params = {
        "sort": sort_by,
        "months": months,
        "limit": limit,
    }

    response = requests.get(url, params=params)
    response.raise_for_status()
    return response.json()


def print_top_users(data: dict[str, Any], top_n: int = 5) -> None:
    """打印排行榜前 N 名用户。"""
    print(f"\n=== 排行榜 (排序字段: {data['sort']}) ===")
    print(f"统计周期: {data['months']} 个月\n")

    for item in data["items"][:top_n]:
        print(f"#{item['rank']} - {item['name']} (@{item['username']})")
        print(f"  提交次数: {item['commits']}")
        print(f"  新增代码: {item['lines_added']} 行")
        print(f"  删除代码: {item['lines_removed']} 行")
        print(f"  净增代码: {item['net_lines']} 行")
        print(f"  AI生成代码: {item['ai_generated_lines']} 行 ({item['ai_generated_ratio'] * 100:.1f}%)")
        print(f"  人工代码: {item['human_generated_lines']} 行")
        print()


def main() -> None:
    """主函数：演示各种排序方式。"""
    base_url = "http://localhost:8000/api"
    repo_id = 1

    print("=" * 60)
    print("排行榜排序功能示例")
    print("=" * 60)

    # 示例 1: 按净增行数排序（默认）
    print("\n【示例 1】按净增行数排序（默认）")
    data = get_leaderboard(base_url, repo_id, sort_by="net")
    print_top_users(data, top_n=3)

    # 示例 2: 按新增代码行数排序
    print("\n【示例 2】按新增代码行数排序")
    data = get_leaderboard(base_url, repo_id, sort_by="additions")
    print_top_users(data, top_n=3)

    # 示例 3: 按提交次数排序
    print("\n【示例 3】按提交次数排序")
    data = get_leaderboard(base_url, repo_id, sort_by="commits_count")
    print_top_users(data, top_n=3)

    # 示例 4: 按 AI 生成代码行数排序
    print("\n【示例 4】按 AI 生成代码行数排序")
    data = get_leaderboard(base_url, repo_id, sort_by="ai_generated_lines")
    print_top_users(data, top_n=3)

    # 示例 5: 按 AI 生成代码占比排序
    print("\n【示例 5】按 AI 生成代码占比排序")
    data = get_leaderboard(base_url, repo_id, sort_by="ai_generated_ratio")
    print_top_users(data, top_n=3)

    print("\n" + "=" * 60)
    print("演示完成！")
    print("=" * 60)


if __name__ == "__main__":
    # 注意：运行此示例前，请确保 API 服务正在运行
    # python -m uvicorn app.main:app --reload

    try:
        main()
    except requests.exceptions.ConnectionError:
        print("\n错误: 无法连接到 API 服务")
        print("请先启动 API 服务: python -m uvicorn app.main:app --reload")
    except Exception as e:
        print(f"\n错误: {e}")
