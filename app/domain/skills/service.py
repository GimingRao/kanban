from __future__ import annotations

from dataclasses import dataclass
import io
from pathlib import Path, PurePosixPath
import re
from typing import Any, Iterable
import zipfile

from sqlalchemy.orm import Session

from app.core.models import Department, Label, Skill, User
from app.domain.labels.service import resolve_labels_by_names

from . import queries
from .schemas import SkillCreateRequest, SkillUpdateRequest
from .storage import SkillPackageDownloadResult, SkillPackageStorage


@dataclass(slots=True)
class ExtractedSkillMetadata:
    """保存从压缩包中提取出的 Skill 元数据。"""

    name: str
    description: str
    skill_md_content: str | None


@dataclass(slots=True)
class SkillPackageDownloadPayload:
    """Skill 下载接口使用的文件载荷。"""

    filename: str
    content: bytes
    content_type: str


def list_skills_payload(
    session: Session,
    *,
    keyword: str | None,
    tag: str | None,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    """组装 Skill 列表接口响应。"""
    items, total = queries.query_skills(
        session,
        keyword=keyword,
        tag=tag,
        page=page,
        page_size=page_size,
    )
    department_name_by_user_id = _build_department_name_by_user_id(session, items)
    return {
        "items": [
            _serialize_skill_summary(
                item,
                department_name=department_name_by_user_id.get(int(item.user_id), ""),
            )
            for item in items
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def get_skill_detail_payload(session: Session, *, skill_id: int) -> dict[str, Any]:
    """组装 Skill 详情接口响应。"""
    skill = queries.get_skill_by_id(session, skill_id=skill_id)
    if skill is None:
        raise ValueError("skill_not_found")
    department_name_by_user_id = _build_department_name_by_user_id(session, [skill])
    return _serialize_skill_detail(
        skill,
        department_name=department_name_by_user_id.get(int(skill.user_id), ""),
    )


def create_skill_payload(
    session: Session,
    *,
    payload: SkillCreateRequest,
    current_user: User,
    package_filename: str,
    package_content: bytes,
    package_storage: SkillPackageStorage,
) -> dict[str, Any]:
    """创建 Skill，优先解析压缩包元数据，失败时再使用前端补充字段。"""
    if not package_content:
        raise ValueError("empty_package_file")

    extracted_metadata = _extract_skill_metadata(
        package_filename=package_filename,
        package_content=package_content,
    )
    resolved_name = extracted_metadata.name or payload.name.strip()
    resolved_description = extracted_metadata.description or payload.description.strip()

    if not resolved_name:
        raise ValueError("skill_metadata_required")

    existing_skill = queries.get_skill_by_name(session, name=resolved_name)
    if existing_skill is not None:
        raise ValueError("skill_name_already_exists")

    skill = Skill(
        name=resolved_name,
        version=payload.version.strip(),
        user_id=int(current_user.id),
        description=resolved_description,
        skill_md_content=extracted_metadata.skill_md_content,
        path="",
        download_count=0,
    )
    session.add(skill)
    session.flush()

    upload_result = package_storage.upload_package(
        skill_id=int(skill.id),
        filename=package_filename,
        content=package_content,
    )
    skill.path = upload_result.path
    skill.labels = _resolve_labels(session, payload.labels)

    session.flush()
    session.refresh(skill)
    department_name_by_user_id = _build_department_name_by_user_id(session, [skill])
    return _serialize_skill_detail(
        skill,
        department_name=department_name_by_user_id.get(int(skill.user_id), ""),
    )


def update_skill_payload(
    session: Session,
    *,
    skill_id: int,
    payload: SkillUpdateRequest,
    current_user: User,
    package_filename: str | None,
    package_content: bytes | None,
    package_storage: SkillPackageStorage,
) -> dict[str, Any]:
    """更新 Skill 元数据和可选的压缩包，仅 owner 可操作。"""
    skill = queries.get_skill_by_id(session, skill_id=skill_id)
    if skill is None:
        raise ValueError("skill_not_found")
    if int(skill.user_id) != int(current_user.id):
        raise PermissionError("skill_update_forbidden")

    skill.version = payload.version.strip()
    skill.description = payload.description.strip()
    skill.labels = _resolve_labels(session, payload.labels)

    if package_filename is not None:
        if package_content is None or not package_content:
            raise ValueError("empty_package_file")

        if payload.parse_package_metadata:
            extracted_metadata = _extract_skill_metadata(
                package_filename=package_filename,
                package_content=package_content,
            )
            if not extracted_metadata.skill_md_content:
                raise ValueError("skill_package_parse_failed")
            skill.description = extracted_metadata.description or skill.description
            skill.skill_md_content = extracted_metadata.skill_md_content

        upload_result = package_storage.upload_package(
            skill_id=int(skill.id),
            filename=package_filename,
            content=package_content,
        )
        skill.path = upload_result.path

    session.add(skill)
    session.flush()
    session.refresh(skill)
    department_name_by_user_id = _build_department_name_by_user_id(session, [skill])
    return _serialize_skill_detail(
        skill,
        department_name=department_name_by_user_id.get(int(skill.user_id), ""),
    )


def get_skill_package_download_payload(
    session: Session,
    *,
    skill_name: str,
    package_storage: SkillPackageStorage,
) -> SkillPackageDownloadPayload:
    """按 Skill 名称查询压缩包，并在下载前累加下载次数。"""
    skill = queries.get_skill_by_name(session, name=skill_name.strip())
    if skill is None:
        raise ValueError("skill_not_found")
    if not (skill.path or "").strip():
        raise ValueError("skill_package_path_missing")

    skill.download_count = int(skill.download_count or 0) + 1
    session.add(skill)
    session.commit()
    session.refresh(skill)

    package = package_storage.download_package(path=skill.path)
    return _serialize_skill_package_download(skill=skill, package=package)


def _serialize_skill_summary(skill: Skill, *, department_name: str) -> dict[str, Any]:
    """序列化 Skill 列表项。"""
    return {
        "id": int(skill.id),
        "name": skill.name,
        "version": skill.version or "",
        "description": skill.description or "",
        "labels": _serialize_labels(skill.labels),
        "download_count": int(skill.download_count or 0),
        "user_id": int(skill.user_id),
        "user_name": _extract_user_name(skill.user),
        "department_name": department_name,
    }


def _serialize_skill_detail(skill: Skill, *, department_name: str) -> dict[str, Any]:
    """序列化 Skill 详情。"""
    return {
        "id": int(skill.id),
        "name": skill.name,
        "version": skill.version or "",
        "description": skill.description or "",
        "skill_md_content": skill.skill_md_content,
        "path": skill.path or "",
        "labels": _serialize_labels(skill.labels),
        "download_count": int(skill.download_count or 0),
        "user_id": int(skill.user_id),
        "user_name": _extract_user_name(skill.user),
        "department_name": department_name,
    }


def _serialize_skill_package_download(
    *,
    skill: Skill,
    package: SkillPackageDownloadResult,
) -> SkillPackageDownloadPayload:
    """组装下载接口使用的文件名和二进制内容。"""
    return SkillPackageDownloadPayload(
        filename=_build_skill_package_filename(skill=skill, original_filename=package.filename),
        content=package.content,
        content_type=package.content_type or "application/zip",
    )


def _serialize_labels(labels: list[Label]) -> list[str]:
    """将标签对象列表序列化为名称列表。"""
    return [label.name for label in labels]


def _build_skill_package_filename(*, skill: Skill, original_filename: str) -> str:
    """优先保留原始 zip 文件名，缺失时根据 Skill 信息兜底生成。"""
    normalized_original_filename = (original_filename or "").strip()
    if normalized_original_filename:
        return normalized_original_filename

    normalized_name = re.sub(r"[^\w\u4e00-\u9fff.-]+", "-", (skill.name or "skill").strip()).strip("-")
    normalized_version = re.sub(r"[^\w.-]+", "-", (skill.version or "").strip()).strip("-")
    if normalized_version:
        return f"{normalized_name or 'skill'}-{normalized_version}.zip"
    return f"{normalized_name or 'skill'}.zip"


def _extract_user_name(user: User | None) -> str:
    """优先返回用户姓名，缺失时回退到 git_name。"""
    if user is None:
        return ""
    if user.name:
        return user.name
    if user.git_name:
        return user.git_name
    return ""


def _build_department_name_by_user_id(
    session: Session,
    skills: list[Skill],
) -> dict[int, str]:
    """按用户批量解析技能创建者对应的二级部门名称。"""
    users_by_id = {
        int(skill.user_id): skill.user
        for skill in skills
        if skill.user is not None
    }
    department_ids = _collect_department_ids_from_users(users_by_id.values())
    departments = queries.find_departments_by_ids(session, department_ids=sorted(department_ids))
    departments_by_id = {int(department.id): department for department in departments}

    return {
        user_id: _extract_secondary_department_name(user.department, departments_by_id)
        for user_id, user in users_by_id.items()
    }


def _collect_department_ids_from_users(users: Iterable[User]) -> set[int]:
    """收集用户部门路径中涉及的全部部门主键。"""
    department_ids: set[int] = set()
    for user in users:
        if user.department is None:
            continue
        for department_id in _parse_department_path_ids(user.department.path):
            department_ids.add(department_id)
    return department_ids


def _extract_secondary_department_name(
    department: Department | None,
    departments_by_id: dict[int, Department],
) -> str:
    """优先返回二级部门名称，层级不足时回退到当前部门名称。"""
    if department is None:
        return ""

    path_ids = _parse_department_path_ids(department.path)
    if not path_ids:
        return department.name or ""

    target_department_id = path_ids[1] if len(path_ids) >= 2 else path_ids[0]
    target_department = departments_by_id.get(target_department_id)
    if target_department is not None and target_department.name:
        return target_department.name
    return department.name or ""


def _parse_department_path_ids(path: str | None) -> list[int]:
    """解析部门路径，返回从根到叶子的部门主键序列。"""
    if not path:
        return []
    return [int(segment) for segment in path.split("/") if segment.strip().isdigit()]


def _resolve_labels(session: Session, labels: list[str]) -> list[Label]:
    """清洗标签并自动补建不存在的标签。"""
    return resolve_labels_by_names(session, names=labels)


def _normalize_labels(labels: list[str]) -> list[str]:
    """清洗并去重标签内容。"""
    normalized_labels: list[str] = []
    seen: set[str] = set()
    for label in labels:
        normalized = str(label).strip()
        if not normalized or normalized in seen:
            continue
        normalized_labels.append(normalized)
        seen.add(normalized)
    return normalized_labels


def _extract_skill_metadata(*, package_filename: str, package_content: bytes) -> ExtractedSkillMetadata:
    """从压缩包中提取元数据，解析失败时回退为空元数据。"""
    try:
        with zipfile.ZipFile(io.BytesIO(package_content)) as archive:
            archive.testzip()
            skill_md_path = _find_skill_md_path(archive.namelist())
            if skill_md_path is None:
                return ExtractedSkillMetadata(
                    name="",
                    description="",
                    skill_md_content=None,
                )
            skill_md_content = _read_skill_md_content(archive, skill_md_path)
    except zipfile.BadZipFile as exc:
        raise ValueError("invalid_package_archive") from exc
    except UnicodeDecodeError:
        return ExtractedSkillMetadata(
            name="",
            description="",
            skill_md_content=None,
        )

    front_matter, body = _split_front_matter(skill_md_content)
    parsed_metadata = _parse_front_matter(front_matter)
    return ExtractedSkillMetadata(
        name=_extract_skill_name(parsed_metadata, body, package_filename),
        description=_extract_skill_description(parsed_metadata, body),
        skill_md_content=skill_md_content,
    )


def _find_skill_md_path(file_names: list[str]) -> str | None:
    """在压缩包内定位 SKILL.md，优先选择层级最浅的文件。"""
    candidates = [
        file_name
        for file_name in file_names
        if not file_name.endswith("/") and PurePosixPath(file_name).name.lower() == "skill.md"
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item.count("/"), len(item), item.lower()))
    return candidates[0]


def _read_skill_md_content(archive: zipfile.ZipFile, skill_md_path: str) -> str:
    """读取并解码压缩包中的 SKILL.md 内容。"""
    raw_content = archive.read(skill_md_path)
    for encoding in ("utf-8", "utf-8-sig"):
        try:
            return raw_content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("utf-8", raw_content, 0, 1, "skill_md_not_utf8")


def _split_front_matter(skill_md_content: str) -> tuple[str, str]:
    """拆分 Markdown 头部元数据和正文内容。"""
    normalized_content = skill_md_content.replace("\r\n", "\n")
    if not normalized_content.startswith("---\n"):
        return "", normalized_content

    lines = normalized_content.split("\n")
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            return "\n".join(lines[1:index]), "\n".join(lines[index + 1 :]).lstrip("\n")
    return "", normalized_content


def _parse_front_matter(front_matter: str) -> dict[str, str]:
    """解析简单的 YAML 头部键值对。"""
    metadata: dict[str, str] = {}
    for raw_line in front_matter.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        normalized_key = key.strip().lower()
        normalized_value = value.strip().strip("\"'")
        if normalized_key:
            metadata[normalized_key] = normalized_value
    return metadata


def _extract_skill_name(metadata: dict[str, str], body: str, package_filename: str) -> str:
    """按固定优先级提取 Skill 名称。"""
    front_matter_name = metadata.get("name", "").strip()
    if front_matter_name:
        return front_matter_name[:255]

    for line in body.splitlines():
        match = re.match(r"^\s*#\s+(.+?)\s*$", line)
        if match:
            return match.group(1).strip()[:255]

    return Path(package_filename).stem.strip()[:255]


def _extract_skill_description(metadata: dict[str, str], body: str) -> str:
    """按固定优先级提取 Skill 描述。"""
    front_matter_description = metadata.get("description", "").strip()
    if front_matter_description:
        return front_matter_description
    return _extract_first_paragraph(body)


def _extract_first_paragraph(body: str) -> str:
    """提取正文中的首个自然段，作为兜底描述。"""
    normalized_body = body.replace("\r\n", "\n")
    paragraph_lines: list[str] = []
    in_code_block = False

    for raw_line in normalized_body.split("\n"):
        stripped_line = raw_line.strip()
        if stripped_line.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue
        if not stripped_line:
            if paragraph_lines:
                break
            continue
        if stripped_line.startswith("#"):
            if paragraph_lines:
                break
            continue
        paragraph_lines.append(stripped_line)

    return " ".join(paragraph_lines).strip()
