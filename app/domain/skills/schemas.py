from __future__ import annotations

import json

from typing import Any

from pydantic import BaseModel, Field


class SkillCreateRequest(BaseModel):
    """Skill 新增请求体。"""

    name: str = Field(default="", max_length=255)
    description: str = Field(default="", max_length=5000)
    version: str = Field(default="", max_length=50)
    labels: list[str] = Field(default_factory=list)
    visible_department_ids: list[int] = Field(default_factory=list)

    @classmethod
    def from_form_data(
        cls,
        *,
        name: str | None,
        description: str | None,
        version: str | None,
        labels: str | None,
        visible_department_ids: str | None = None,
    ) -> "SkillCreateRequest":
        """将 multipart/form-data 中的文本字段转换为业务请求对象。"""
        raw_labels = labels or "[]"
        try:
            parsed_labels = json.loads(raw_labels)
        except json.JSONDecodeError as exc:
            raise ValueError("invalid_labels") from exc

        if not isinstance(parsed_labels, list):
            raise ValueError("invalid_labels")

        return cls(
            name=(name or "").strip(),
            description=(description or "").strip(),
            version=(version or "").strip(),
            labels=[str(item) for item in parsed_labels],
            visible_department_ids=_parse_visible_department_ids(visible_department_ids, default=[]),
        )


class SkillUpdateRequest(BaseModel):
    """Skill 更新请求体。"""

    description: str = Field(default="", max_length=5000)
    version: str = Field(default="", max_length=50)
    labels: list[str] = Field(default_factory=list)
    parse_package_metadata: bool = Field(default=False)
    visible_department_ids: list[int] | None = None

    @classmethod
    def from_form_data(
        cls,
        *,
        description: str | None,
        version: str | None,
        labels: str | None,
        parse_package_metadata: str | bool | None,
        visible_department_ids: str | None = None,
    ) -> "SkillUpdateRequest":
        """将 multipart/form-data 中的更新字段转换为业务请求对象。"""
        raw_labels = labels or "[]"
        try:
            parsed_labels = json.loads(raw_labels)
        except json.JSONDecodeError as exc:
            raise ValueError("invalid_labels") from exc

        if not isinstance(parsed_labels, list):
            raise ValueError("invalid_labels")

        if isinstance(parse_package_metadata, bool):
            resolved_parse_flag = parse_package_metadata
        else:
            normalized_parse_flag = str(parse_package_metadata or "").strip().lower()
            resolved_parse_flag = normalized_parse_flag in {"1", "true", "yes", "on"}

        return cls(
            description=(description or "").strip(),
            version=(version or "").strip(),
            labels=[str(item) for item in parsed_labels],
            parse_package_metadata=resolved_parse_flag,
            visible_department_ids=_parse_visible_department_ids(visible_department_ids, default=None),
        )


def _parse_visible_department_ids(raw_value: str | None, *, default: list[int] | None) -> list[int] | None:
    """Parse and deduplicate department visibility IDs from a form JSON field."""
    if raw_value is None:
        return default
    try:
        parsed_value: Any = json.loads(raw_value)
    except json.JSONDecodeError as exc:
        raise ValueError("invalid_visible_department_ids") from exc

    if not isinstance(parsed_value, list):
        raise ValueError("invalid_visible_department_ids")

    result: list[int] = []
    seen: set[int] = set()
    for item in parsed_value:
        if isinstance(item, bool):
            raise ValueError("invalid_visible_department_ids")
        if isinstance(item, int):
            department_id = item
        elif isinstance(item, str) and item.strip().isdigit():
            department_id = int(item.strip())
        else:
            raise ValueError("invalid_visible_department_ids")
        if department_id <= 0:
            raise ValueError("invalid_visible_department_ids")
        if department_id not in seen:
            seen.add(department_id)
            result.append(department_id)
    return result
