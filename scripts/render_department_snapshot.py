from __future__ import annotations

import argparse
import html
import json
import tempfile
from pathlib import Path
from typing import Any

import httpx


DEFAULT_TIMEOUT = 30.0
DEFAULT_WIDTH = 1200


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="调用部门快照接口并生成排行榜 PNG 图片")
    parser.add_argument("--api-base-url", required=True, help="Kanban API 基础地址，例如 http://127.0.0.1:8000")
    parser.add_argument("--department-id", required=True, type=int, help="部门 ID")
    parser.add_argument("--start-date", required=True, help="开始日期 YYYY-MM-DD")
    parser.add_argument("--end-date", required=True, help="结束日期 YYYY-MM-DD")
    parser.add_argument("--output", required=True, help="输出 PNG 文件路径")
    parser.add_argument("--sort", default="ai_ratio", choices=["ai_ratio", "ai_lines", "total_lines"])
    parser.add_argument("--limit-users", type=int, default=None, help="用户明细数量上限")
    parser.add_argument("--limit-departments", type=int, default=None, help="直属子部门数量上限")
    parser.add_argument("--repo-id", type=int, default=-1, help="仓库 ID，默认 -1 表示所有仓库")
    parser.add_argument("--api-token", default=None, help="可选，接口 Bearer Token")
    parser.add_argument("--html-output", default=None, help="可选，同时导出渲染后的 HTML 文件")
    parser.add_argument("--title", default=None, help="可选，自定义图片标题")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="接口请求超时时间，单位秒")
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH, help="截图宽度")
    return parser.parse_args()


def fetch_snapshot(
    *,
    api_base_url: str,
    department_id: int,
    start_date: str,
    end_date: str,
    sort: str,
    limit_users: int | None,
    limit_departments: int | None,
    repo_id: int,
    api_token: str | None,
    timeout: float,
) -> dict[str, Any]:
    base_url = api_base_url.rstrip("/")
    headers = {"Accept": "application/json"}
    if api_token:
        headers["Authorization"] = f"Bearer {api_token}"

    params: dict[str, Any] = {
        "department_id": department_id,
        "start_date": start_date,
        "end_date": end_date,
        "sort": sort,
        "repo_id": repo_id,
    }
    if limit_users is not None:
        params["limit_users"] = limit_users
    if limit_departments is not None:
        params["limit_departments"] = limit_departments

    with httpx.Client(timeout=timeout) as client:
        response = client.get(f"{base_url}/reports/department-snapshot", params=params, headers=headers)
        response.raise_for_status()
        return response.json()


def render_html(payload: dict[str, Any], *, title: str | None = None) -> str:
    department = payload["department"]
    period = payload["period"]
    summary = payload["summary"]
    departments = payload["departments"]
    users = payload["users"]

    page_title = title or f"{department['name']} AI 排行榜"
    summary_cards = [
        ("总代码行数", format_int(summary["total_lines"])),
        ("AI 行数", format_int(summary["ai_lines"])),
        ("AI 占比", format_ratio(summary["ai_ratio"])),
        ("活跃成员", format_int(summary["active_users"])),
        ("活跃直属子部门", format_int(summary["active_departments"])),
    ]

    summary_html = "".join(
        f"""
        <div class="metric-card">
          <div class="metric-label">{escape_text(label)}</div>
          <div class="metric-value">{escape_text(value)}</div>
        </div>
        """
        for label, value in summary_cards
    )

    department_rows = "".join(render_department_row(item) for item in departments) or empty_row("当前时间窗口内没有活跃直属子部门")
    user_rows = "".join(render_user_row(item) for item in users) or empty_row("当前时间窗口内没有活跃成员")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{escape_text(page_title)}</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #f3efe6;
      --paper: #fffdfa;
      --ink: #172033;
      --muted: #697389;
      --line: rgba(23, 32, 51, 0.10);
      --accent: #b45309;
      --accent-soft: #ffedd5;
      --green: #0f766e;
      --shadow: 0 28px 60px rgba(23, 32, 51, 0.12);
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif;
      background:
        radial-gradient(circle at top left, rgba(180, 83, 9, 0.10), transparent 30%),
        radial-gradient(circle at top right, rgba(15, 118, 110, 0.10), transparent 24%),
        linear-gradient(180deg, #f7f3ea 0%, #efe9dc 100%);
      color: var(--ink);
    }}
    .page {{
      width: 100%;
      max-width: 1120px;
      margin: 0 auto;
      padding: 44px 36px 40px;
    }}
    .sheet {{
      background: rgba(255, 253, 250, 0.94);
      border: 1px solid rgba(255, 255, 255, 0.7);
      border-radius: 28px;
      box-shadow: var(--shadow);
      overflow: hidden;
      backdrop-filter: blur(10px);
    }}
    .hero {{
      padding: 34px 36px 28px;
      background:
        linear-gradient(135deg, rgba(180, 83, 9, 0.14), rgba(15, 118, 110, 0.08)),
        linear-gradient(180deg, #fffdfa 0%, #fff8ee 100%);
      border-bottom: 1px solid var(--line);
    }}
    .eyebrow {{
      display: inline-block;
      padding: 8px 12px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.88);
      color: var(--accent);
      font-size: 14px;
      font-weight: 700;
      letter-spacing: 0.08em;
    }}
    h1 {{
      margin: 16px 0 8px;
      font-size: 38px;
      line-height: 1.12;
    }}
    .subline {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px 18px;
      color: var(--muted);
      font-size: 15px;
    }}
    .metrics {{
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      gap: 14px;
      padding: 26px 36px 8px;
    }}
    .metric-card {{
      padding: 18px 18px 16px;
      border-radius: 22px;
      background: linear-gradient(180deg, rgba(255,255,255,0.92), rgba(255,247,237,0.82));
      border: 1px solid rgba(180, 83, 9, 0.12);
    }}
    .metric-label {{
      color: var(--muted);
      font-size: 13px;
      margin-bottom: 12px;
      letter-spacing: 0.04em;
    }}
    .metric-value {{
      font-size: 28px;
      font-weight: 700;
    }}
    .sections {{
      padding: 22px 36px 36px;
      display: grid;
      grid-template-columns: 1fr;
      gap: 24px;
    }}
    .panel {{
      border: 1px solid var(--line);
      border-radius: 24px;
      overflow: hidden;
      background: rgba(255, 255, 255, 0.86);
    }}
    .panel-header {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 18px 20px;
      border-bottom: 1px solid var(--line);
      background: rgba(243, 239, 230, 0.5);
    }}
    .panel-title {{
      font-size: 20px;
      font-weight: 700;
    }}
    .panel-note {{
      font-size: 13px;
      color: var(--muted);
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
    }}
    th, td {{
      padding: 14px 16px;
      text-align: left;
      border-bottom: 1px solid var(--line);
      font-size: 14px;
      vertical-align: middle;
    }}
    th {{
      font-size: 12px;
      color: var(--muted);
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      background: rgba(255,255,255,0.64);
    }}
    tr:last-child td {{
      border-bottom: none;
    }}
    .rank {{
      width: 72px;
      font-weight: 700;
      color: var(--accent);
    }}
    .name {{
      font-size: 15px;
      font-weight: 700;
    }}
    .subname {{
      margin-top: 4px;
      color: var(--muted);
      font-size: 12px;
    }}
    .ratio {{
      font-weight: 700;
      color: var(--green);
    }}
    .empty {{
      padding: 28px 16px;
      text-align: center;
      color: var(--muted);
      font-size: 14px;
    }}
    .footer {{
      padding: 0 36px 28px;
      color: var(--muted);
      font-size: 12px;
    }}
    @media (max-width: 980px) {{
      .page {{ padding: 24px 18px; }}
      .hero, .metrics, .sections, .footer {{ padding-left: 20px; padding-right: 20px; }}
      .metrics {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
      h1 {{ font-size: 30px; }}
    }}
  </style>
</head>
<body>
  <div class="page">
    <div class="sheet">
      <section class="hero">
        <div class="eyebrow">DEPARTMENT SNAPSHOT</div>
        <h1>{escape_text(page_title)}</h1>
        <div class="subline">
          <span>部门：{escape_text(department['name'])}</span>
          <span>统计区间：{escape_text(period['start_date'])} 至 {escape_text(period['end_date'])}</span>
          <span>生成时间：{escape_text(payload['generated_at'])}</span>
        </div>
      </section>

      <section class="metrics">
        {summary_html}
      </section>

      <section class="sections">
        <div class="panel">
          <div class="panel-header">
            <div class="panel-title">直属子部门表现</div>
            <div class="panel-note">仅展示当前时间窗口内有提交的直属子部门</div>
          </div>
          <table>
            <thead>
              <tr>
                <th class="rank">排名</th>
                <th>部门</th>
                <th>总行数</th>
                <th>AI 行数</th>
                <th>AI 占比</th>
              </tr>
            </thead>
            <tbody>
              {department_rows}
            </tbody>
          </table>
        </div>

        <div class="panel">
          <div class="panel-header">
            <div class="panel-title">成员表现</div>
            <div class="panel-note">包含当前部门及所有子部门中有提交的成员</div>
          </div>
          <table>
            <thead>
              <tr>
                <th class="rank">排名</th>
                <th>成员</th>
                <th>总行数</th>
                <th>AI 行数</th>
                <th>AI 占比</th>
              </tr>
            </thead>
            <tbody>
              {user_rows}
            </tbody>
          </table>
        </div>
      </section>

      <div class="footer">Data Source: Kanban / API reports.department-snapshot</div>
    </div>
  </div>
</body>
</html>
"""


def render_department_row(item: dict[str, Any]) -> str:
    department = item["department"]
    metrics = item["metrics"]
    return render_table_row(
        rank=item.get("rank"),
        name=department["name"],
        subname=department.get("path"),
        total_lines=metrics["total_lines"],
        ai_lines=metrics["ai_lines"],
        ai_ratio=metrics["ai_ratio"],
    )


def render_user_row(item: dict[str, Any]) -> str:
    user = item["user"]
    metrics = item["metrics"]
    department = user.get("department") or {}
    git_name = user.get("git_name") or "-"
    subname = f"{department.get('name') or '-'} / {git_name}"
    return render_table_row(
        rank=item.get("rank"),
        name=user["name"],
        subname=subname,
        total_lines=metrics["total_lines"],
        ai_lines=metrics["ai_lines"],
        ai_ratio=metrics["ai_ratio"],
    )


def render_table_row(
    *,
    rank: int | None,
    name: str,
    subname: str | None,
    total_lines: int,
    ai_lines: int,
    ai_ratio: float,
) -> str:
    rank_text = f"#{rank}" if rank is not None else "-"
    subline_html = f'<div class="subname">{escape_text(subname)}</div>' if subname else ""
    return f"""
    <tr>
      <td class="rank">{escape_text(rank_text)}</td>
      <td>
        <div class="name">{escape_text(name)}</div>
        {subline_html}
      </td>
      <td>{escape_text(format_int(total_lines))}</td>
      <td>{escape_text(format_int(ai_lines))}</td>
      <td class="ratio">{escape_text(format_ratio(ai_ratio))}</td>
    </tr>
    """


def empty_row(message: str) -> str:
    return f'<tr><td class="empty" colspan="5">{escape_text(message)}</td></tr>'


def save_html_file(content: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def render_png(html_content: str, *, output_path: Path, width: int) -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "缺少 playwright 依赖。请在脚本运行环境安装 `pip install playwright`，"
            "然后执行 `playwright install chromium`。"
        ) from exc

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="department-snapshot-") as temp_dir:
        html_path = Path(temp_dir) / "snapshot.html"
        html_path.write_text(html_content, encoding="utf-8")

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": width, "height": 1200}, device_scale_factor=2)
            page.goto(html_path.as_uri(), wait_until="networkidle")
            page.screenshot(path=str(output_path), full_page=True)
            browser.close()


def format_int(value: int) -> str:
    return f"{int(value):,}"


def format_ratio(value: float) -> str:
    return f"{float(value) * 100:.1f}%"


def escape_text(value: Any) -> str:
    if value is None:
        return ""
    return html.escape(str(value))


def add_rank(payload: dict[str, Any]) -> dict[str, Any]:
    copied = json.loads(json.dumps(payload))
    for index, item in enumerate(copied.get("departments", []), start=1):
        item["rank"] = index
    for index, item in enumerate(copied.get("users", []), start=1):
        item["rank"] = index
    return copied


def main() -> None:
    args = parse_args()
    payload = fetch_snapshot(
        api_base_url=args.api_base_url,
        department_id=args.department_id,
        start_date=args.start_date,
        end_date=args.end_date,
        sort=args.sort,
        limit_users=args.limit_users,
        limit_departments=args.limit_departments,
        repo_id=args.repo_id,
        api_token=args.api_token,
        timeout=args.timeout,
    )
    payload = add_rank(payload)
    html_content = render_html(payload, title=args.title)

    if args.html_output:
        save_html_file(html_content, Path(args.html_output))

    render_png(html_content, output_path=Path(args.output), width=args.width)
    print(f"PNG generated: {args.output}")
    if args.html_output:
        print(f"HTML generated: {args.html_output}")


if __name__ == "__main__":
    main()
