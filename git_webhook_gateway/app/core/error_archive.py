from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import Request


WEBHOOK_ERROR_ARCHIVE_DIR = Path(__file__).resolve().parents[2] / "logs" / "webhook_errors"


def archive_webhook_error(
    request: Request,
    *,
    error_type: str,
    detail: Any,
    payload: Any = None,
    status_code: int | None = None,
    now: datetime | None = None,
) -> Path:
    """将 webhook 错误按天追加到 JSONL 文件，便于容器外挂载排查。"""
    resolved_now = now or datetime.now()
    archive_dir = _build_error_archive_dir()
    archive_dir.mkdir(parents=True, exist_ok=True)
    archive_file = archive_dir / f"{resolved_now.strftime('%Y-%m-%d')}.jsonl"

    record = {
        "archived_at": resolved_now.isoformat(),
        "error_type": error_type,
        "status_code": status_code,
        "method": request.method,
        "path": request.url.path,
        "query": request.url.query,
        "client": request.client.host if request.client else "",
        "detail": _make_json_safe(detail),
        "payload": _make_json_safe(payload),
    }

    with archive_file.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False))
        handle.write("\n")

    return archive_file


def _build_error_archive_dir() -> Path:
    """解析 webhook 错误归档目录，统一落到网关项目内的 logs 目录。"""
    return WEBHOOK_ERROR_ARCHIVE_DIR


def _make_json_safe(value: Any) -> Any:
    """将错误细节递归转换为可 JSON 序列化的结构。"""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): _make_json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_make_json_safe(item) for item in value]
    return str(value)
