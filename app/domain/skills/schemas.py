from __future__ import annotations

import json

from pydantic import BaseModel, Field


class SkillCreateRequest(BaseModel):
    """Skill 新增请求体。"""

    name: str = Field(default="", max_length=255)
    description: str = Field(default="", max_length=5000)
    version: str = Field(default="", max_length=50)
    labels: list[str] = Field(default_factory=list)

    @classmethod
    def from_form_data(
        cls,
        *,
        name: str | None,
        description: str | None,
        version: str | None,
        labels: str | None,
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
        )


class SkillUpdateRequest(BaseModel):
    """Skill 更新请求体。"""

    description: str = Field(default="", max_length=5000)
    version: str = Field(default="", max_length=50)
    labels: list[str] = Field(default_factory=list)
    parse_package_metadata: bool = Field(default=False)

    @classmethod
    def from_form_data(
        cls,
        *,
        description: str | None,
        version: str | None,
        labels: str | None,
        parse_package_metadata: str | bool | None,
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
        )
