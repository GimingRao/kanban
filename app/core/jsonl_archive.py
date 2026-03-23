from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


def append_daily_jsonl_record(base_dir: Path, record: dict[str, Any], *, now: datetime | None = None) -> Path:
    """将记录按天追加写入 JSONL 文件，并返回目标文件路径。"""
    resolved_now = now or datetime.now()
    base_dir.mkdir(parents=True, exist_ok=True)
    file_path = base_dir / f"{resolved_now.strftime('%Y-%m-%d')}.jsonl"

    with file_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False))
        handle.write("\n")

    return file_path
