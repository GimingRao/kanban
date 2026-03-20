from __future__ import annotations

from typing import Any

from fastapi import HTTPException


def raise_api_error(*, status_code: int, code: str, message: str) -> None:
    """抛出带统一错误码结构的 HTTP 异常。"""
    raise HTTPException(status_code=status_code, detail={"code": code, "message": message})


def success_response(*, data: Any = None, code: str = "OK", message: str = "success") -> dict[str, Any]:
    """构造统一成功响应。"""
    payload = {"code": code, "message": message}
    if data is not None:
        payload["data"] = data
    return payload
