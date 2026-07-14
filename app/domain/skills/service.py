from __future__ import annotations

from dataclasses import dataclass
import io
from pathlib import Path, PurePosixPath
import re
from typing import Any, Iterable, Protocol
import zipfile

from sqlalchemy.orm import Session

from app.core.models import Department, Label, Skill, User
from app.domain.auth import service as auth_service
from app.domain.labels.service import resolve_labels_by_names

from . import queries
from .queries import SkillQueryResult
from .schemas import SkillCreateRequest, SkillUpdateRequest
from .storage import DEFAULT_ARCHIVE_CONTENT_TYPE, SkillPackageDownloadResult, SkillPackageStorage

SUPPORTED_ARCHIVE_EXTENSIONS = (".zip", ".rar")
VALID_SKILL_SORTS = {"newest", "download_count", "star_count"}
VALID_SKILL_RANKING_SCOPES = {"department_l2", "department_l3", "user"}
VALID_SKILL_RANKING_METRICS = {"skill_count", "download_count", "star_count"}


@dataclass(slots=True)
class SkillStarPayload:
    """Skill 收藏接口响应载荷。"""

    skill_id: int
    star_count: int
    is_starred: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "skill_id": self.skill_id,
            "star_count": self.star_count,
            "is_starred": self.is_starred,
        }


@dataclass(slots=True)
class SkillPackageDownloadPayload:
    """Skill 下载接口使用的文件载荷。"""

    filename: str
    content: bytes
    content_type: str


@dataclass(slots=True)
class SkillArchiveContent:
    """统一封装压缩包读取后的文件列表与读取器。"""

    file_names: list[str]
    reader: "SkillArchiveReader"


@dataclass(slots=True)
class ExtractedSkillMetadata:
    """保存从压缩包中提取出的 Skill 元数据。"""

    name: str
    description: str
    skill_md_content: str | None


class SkillArchiveReader(Protocol):
    """统一 Skill 压缩包读取能力。"""

    def namelist(self) -> list[str]:
        """返回压缩包内的文件列表。"""

    def read(self, name: str) -> bytes:
        """读取压缩包内指定文件内容。"""


PUBLIC_SKILL_READ_PATHS = {"/api/v1/skills"}
PUBLIC_SKILL_READ_PREFIXES = ("/api/v1/skills/",)
PUBLIC_SKILL_EXCLUDED_PREFIXES = ("/api/v1/skills/download/",)


def list_skills_payload(
    session: Session,
    *,
    keyword: str | None,
    tag: str | None,
    page: int,
    page_size: int,
    current_user: User | None,
    starred_only: bool,
    sort: str,
    owner_user_id: int | None = None,
    owner_department_id: int | None = None,
    owner_department_level: int | None = None,
) -> dict[str, Any]:
    """组装 Skill 列表接口响应。"""
    normalized_user = ensure_skill_read_access(current_user, starred_only=starred_only)
    normalized_sort = _normalize_skill_sort(sort)
    if owner_department_level is not None and owner_department_level not in {2, 3}:
        raise ValueError("invalid_owner_department_level")
    items, total = queries.query_skills(
        session,
        keyword=keyword,
        tag=tag,
        page=page,
        page_size=page_size,
        current_user_id=int(normalized_user.id) if normalized_user is not None else None,
        starred_only=starred_only,
        sort=normalized_sort,
        current_user_department_path=_current_user_department_path(session, normalized_user),
        is_admin=bool(normalized_user.is_admin) if normalized_user else False,
        owner_user_id=owner_user_id,
        owner_department_id=owner_department_id,
        owner_department_level=owner_department_level,
    )
    department_name_by_user_id = _build_department_name_by_user_id(session, [item.skill for item in items])
    visible_dept_ids_by_skill_id = queries.find_visible_department_ids_by_skill_ids(
        session, skill_ids=[int(item.skill.id) for item in items]
    )
    return {
        "items": [
            _serialize_skill_summary(
                item,
                department_name=department_name_by_user_id.get(int(item.skill.user_id), ""),
                visible_department_ids=visible_dept_ids_by_skill_id.get(int(item.skill.id)),
            )
            for item in items
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "sort": normalized_sort,
        "starred_only": starred_only,
    }


def list_skill_rankings_payload(
    session: Session,
    *,
    scope: str,
    metric: str,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    """组装 Skill 排行榜接口响应。"""
    normalized_scope = (scope or "department_l2").strip()
    normalized_metric = (metric or "skill_count").strip()
    if normalized_scope not in VALID_SKILL_RANKING_SCOPES:
        raise ValueError("invalid_ranking_scope")
    if normalized_metric not in VALID_SKILL_RANKING_METRICS:
        raise ValueError("invalid_ranking_metric")

    items, total = queries.query_skill_rankings(
        session,
        scope=normalized_scope,
        metric=normalized_metric,
        page=page,
        page_size=page_size,
    )
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    return {
        "scope": normalized_scope,
        "metric": normalized_metric,
        "items": [
            {
                "rank": (page - 1) * page_size + index + 1,
                "id": item.id,
                "name": item.name,
                "skill_count": item.skill_count,
                "download_count": item.download_count,
                "star_count": item.star_count,
            }
            for index, item in enumerate(items)
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


def get_skill_detail_payload(
    session: Session,
    *,
    skill_id: int,
    current_user: User | None,
) -> dict[str, Any]:
    """组装 Skill 详情接口响应。"""
    normalized_user = ensure_skill_read_access(current_user, starred_only=False)
    skill_result = queries.get_skill_by_id(
        session,
        skill_id=skill_id,
        current_user_id=int(normalized_user.id) if normalized_user is not None else None,
        current_user_department_path=_current_user_department_path(session, normalized_user),
        is_admin=bool(normalized_user.is_admin) if normalized_user else False,
    )
    if skill_result is None:
        raise ValueError("skill_not_found")
    department_name_by_user_id = _build_department_name_by_user_id(session, [skill_result.skill])
    visible_dept_ids_by_skill_id = queries.find_visible_department_ids_by_skill_ids(
        session, skill_ids=[int(skill_result.skill.id)]
    )
    return _serialize_skill_detail(
        skill_result,
        department_name=department_name_by_user_id.get(int(skill_result.skill.user_id), ""),
        visible_department_ids=visible_dept_ids_by_skill_id.get(int(skill_result.skill.id)),
    )


def create_skill_star_payload(
    session: Session,
    *,
    skill_id: int,
    current_user: User,
) -> dict[str, Any]:
    """创建当前用户对指定 Skill 的收藏关系。"""
    _require_authenticated_skill_user(current_user)
    skill_result = queries.get_skill_by_id(
        session,
        skill_id=skill_id,
        current_user_id=int(current_user.id),
        current_user_department_path=_current_user_department_path(session, current_user),
        is_admin=bool(current_user.is_admin),
    )
    if skill_result is None:
        raise ValueError("skill_not_found")

    existing_star = queries.get_skill_star(session, skill_id=skill_id, user_id=int(current_user.id))
    if existing_star is None:
        queries.create_skill_star(session, skill_id=skill_id, user_id=int(current_user.id))

    return SkillStarPayload(
        skill_id=skill_id,
        star_count=queries.count_skill_stars(session, skill_id=skill_id),
        is_starred=True,
    ).to_dict()


def delete_skill_star_payload(
    session: Session,
    *,
    skill_id: int,
    current_user: User,
) -> dict[str, Any]:
    """删除当前用户对指定 Skill 的收藏关系。"""
    _require_authenticated_skill_user(current_user)
    skill_result = queries.get_skill_by_id(
        session,
        skill_id=skill_id,
        current_user_id=int(current_user.id),
        current_user_department_path=_current_user_department_path(session, current_user),
        is_admin=bool(current_user.is_admin),
    )
    if skill_result is None:
        raise ValueError("skill_not_found")

    existing_star = queries.get_skill_star(session, skill_id=skill_id, user_id=int(current_user.id))
    if existing_star is not None:
        queries.delete_skill_star(session, star=existing_star)

    return SkillStarPayload(
        skill_id=skill_id,
        star_count=queries.count_skill_stars(session, skill_id=skill_id),
        is_starred=False,
    ).to_dict()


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

    _validate_visible_department_ids(session, payload.visible_department_ids)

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
    if payload.visible_department_ids:
        queries.set_skill_visible_departments(
            session, skill_id=int(skill.id), department_ids=payload.visible_department_ids
        )

    session.flush()
    session.refresh(skill)
    department_name_by_user_id = _build_department_name_by_user_id(session, [skill])
    return _serialize_skill_detail_from_skill(
        session,
        skill,
        department_name=department_name_by_user_id.get(int(skill.user_id), ""),
        current_user_id=int(current_user.id),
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
    skill = queries.get_skill_model_by_id(session, skill_id=skill_id)
    if skill is None:
        raise ValueError("skill_not_found")
    if int(skill.user_id) != int(current_user.id):
        raise PermissionError("skill_update_forbidden")

    skill.version = payload.version.strip()
    skill.description = payload.description.strip()
    skill.labels = _resolve_labels(session, payload.labels)
    if payload.visible_department_ids is not None:
        _validate_visible_department_ids(session, payload.visible_department_ids)
        queries.set_skill_visible_departments(
            session, skill_id=int(skill.id), department_ids=payload.visible_department_ids
        )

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
    return _serialize_skill_detail_from_skill(
        session,
        skill,
        department_name=department_name_by_user_id.get(int(skill.user_id), ""),
        current_user_id=int(current_user.id),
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


def should_allow_public_skill_read(*, method: str, path: str) -> bool:
    """判断 Skills 读取请求是否允许匿名访问。"""
    normalized_method = (method or "").upper()
    if normalized_method != "GET":
        return False
    if path in PUBLIC_SKILL_READ_PATHS:
        return True
    if any(path.startswith(prefix) for prefix in PUBLIC_SKILL_EXCLUDED_PREFIXES):
        return False
    return any(path.startswith(prefix) for prefix in PUBLIC_SKILL_READ_PREFIXES)


def map_skill_read_error(error: ValueError) -> tuple[int, str, str] | None:
    """将 Skills 读接口错误映射为统一 API 错误响应。"""
    if str(error) == "unauthorized":
        return 401, "UNAUTHORIZED", "请先登录。"
    if str(error) == "profile_incomplete":
        return 403, "PROFILE_INCOMPLETE", "请先绑定工号后再访问该功能。"
    if str(error) == "invalid_sort":
        return 400, "INVALID_SORT", "sort 仅支持 newest、download_count、star_count。"
    if str(error) == "invalid_owner_department_level":
        return 400, "INVALID_OWNER_DEPARTMENT_LEVEL", "owner_department_level 仅支持 2 或 3。"
    if str(error) == "invalid_ranking_scope":
        return 400, "INVALID_RANKING_SCOPE", "scope 仅支持 department_l2、department_l3、user。"
    if str(error) == "invalid_ranking_metric":
        return 400, "INVALID_RANKING_METRIC", "metric 仅支持 skill_count、download_count、star_count。"
    return None


def map_skill_star_error(error: ValueError) -> tuple[int, str, str] | None:
    """将 Skills 收藏接口错误映射为统一 API 错误响应。"""
    if str(error) == "skill_not_found":
        return 404, "SKILL_NOT_FOUND", "Skill 不存在。"
    return map_skill_read_error(error)


def ensure_skill_read_access(current_user: User | None, *, starred_only: bool) -> User | None:
    """统一处理 Skills 列表与详情的读权限。"""
    if current_user is None:
        if starred_only:
            raise ValueError("unauthorized")
        return None
    _require_authenticated_skill_user(current_user)
    return current_user


def _validate_visible_department_ids(session: Session, department_ids: list[int]) -> None:
    """确保可见部门 ID 均真实存在。"""
    if not department_ids:
        return
    found_ids = {int(department.id) for department in queries.find_departments_by_ids(session, department_ids=department_ids)}
    if any(department_id not in found_ids for department_id in department_ids):
        raise ValueError("invalid_visible_department_ids")


def _require_authenticated_skill_user(current_user: User | None) -> User:
    """要求当前用户已登录且绑定工号。"""
    if current_user is None or current_user.status != auth_service.ACTIVE_USER_STATUS:
        raise ValueError("unauthorized")
    if not current_user.worker_id:
        raise ValueError("profile_incomplete")
    return current_user


def _current_user_department_path(session: Session, current_user: User | None) -> str | None:
    """获取当前用户所属部门的 path，用于可见性过滤（向下继承）。"""
    if current_user is None or current_user.department_id is None:
        return None
    department = session.get(Department, current_user.department_id)
    return department.path if department is not None else None


def _normalize_skill_sort(sort: str | None) -> str:
    """规范化 Skills 排序参数。"""
    normalized_sort = (sort or "newest").strip()
    if normalized_sort not in VALID_SKILL_SORTS:
        raise ValueError("invalid_sort")
    return normalized_sort


def _serialize_skill_summary(skill_result: SkillQueryResult, *, department_name: str, visible_department_ids: list[int] | None = None) -> dict[str, Any]:
    """序列化 Skill 列表项。"""
    skill = skill_result.skill
    return {
        "id": int(skill.id),
        "name": skill.name,
        "version": skill.version or "",
        "description": skill.description or "",
        "labels": _serialize_labels(skill.labels),
        "download_count": int(skill.download_count or 0),
        "star_count": int(skill_result.star_count),
        "is_starred": bool(skill_result.is_starred),
        "user_id": int(skill.user_id),
        "user_name": _extract_user_name(skill.user),
        "department_name": department_name,
        "visible_department_ids": visible_department_ids or [],
        "created_at": skill.created_at.isoformat() if skill.created_at else None,
        "updated_at": skill.updated_at.isoformat() if skill.updated_at else None,
    }


def _serialize_skill_detail(skill_result: SkillQueryResult, *, department_name: str, visible_department_ids: list[int] | None = None) -> dict[str, Any]:
    """序列化 Skill 详情。"""
    skill = skill_result.skill
    return {
        "id": int(skill.id),
        "name": skill.name,
        "version": skill.version or "",
        "description": skill.description or "",
        "skill_md_content": skill.skill_md_content,
        "path": skill.path or "",
        "labels": _serialize_labels(skill.labels),
        "download_count": int(skill.download_count or 0),
        "star_count": int(skill_result.star_count),
        "is_starred": bool(skill_result.is_starred),
        "user_id": int(skill.user_id),
        "user_name": _extract_user_name(skill.user),
        "department_name": department_name,
        "visible_department_ids": visible_department_ids or [],
        "created_at": skill.created_at.isoformat() if skill.created_at else None,
        "updated_at": skill.updated_at.isoformat() if skill.updated_at else None,
    }


def _serialize_skill_detail_from_skill(
    session: Session,
    skill: Skill,
    *,
    department_name: str,
    current_user_id: int | None,
) -> dict[str, Any]:
    """基于 Skill 实体补齐星标信息后序列化详情。"""
    star_count = queries.count_skill_stars(session, skill_id=int(skill.id))
    is_starred = False
    if current_user_id is not None:
        is_starred = queries.get_skill_star(session, skill_id=int(skill.id), user_id=current_user_id) is not None
    visible_dept_ids_by_skill_id = queries.find_visible_department_ids_by_skill_ids(
        session, skill_ids=[int(skill.id)]
    )
    return _serialize_skill_detail(
        SkillQueryResult(skill=skill, star_count=star_count, is_starred=is_starred),
        department_name=department_name,
        visible_department_ids=visible_dept_ids_by_skill_id.get(int(skill.id)),
    )


def _serialize_skill_package_download(*, skill: Skill, package: SkillPackageDownloadResult) -> SkillPackageDownloadPayload:
    """组装下载接口使用的文件名和二进制内容。"""
    resolved_content_type = package.content_type or DEFAULT_ARCHIVE_CONTENT_TYPE
    return SkillPackageDownloadPayload(
        filename=_build_skill_package_filename(
            skill=skill,
            original_filename=package.filename,
            content_type=resolved_content_type,
        ),
        content=package.content,
        content_type=resolved_content_type,
    )


def _serialize_labels(labels: list[Label]) -> list[str]:
    """将标签对象列表序列化为名称列表。"""
    return [label.name for label in labels]


def _build_skill_package_filename(*, skill: Skill, original_filename: str, content_type: str | None) -> str:
    """优先保留原始压缩包文件名，缺失时根据 Skill 信息兜底生成。"""
    normalized_original_filename = (original_filename or "").strip()
    if normalized_original_filename:
        return normalized_original_filename

    normalized_name = re.sub(r"[^\w\u4e00-\u9fff.-]+", "-", (skill.name or "skill").strip()).strip("-")
    normalized_version = re.sub(r"[^\w.-]+", "-", (skill.version or "").strip()).strip("-")
    extension = _resolve_download_archive_extension(
        filename=original_filename,
        path=skill.path,
        content_type=content_type,
    )
    if normalized_version:
        return f"{normalized_name or 'skill'}-{normalized_version}{extension}"
    return f"{normalized_name or 'skill'}{extension}"


def _resolve_download_archive_extension(*, filename: str | None, path: str | None, content_type: str | None) -> str:
    """下载场景下按文件名、存储路径、内容类型综合推断压缩包后缀。"""
    for candidate in (filename, path):
        extension = Path(candidate or "").suffix.lower()
        if extension in SUPPORTED_ARCHIVE_EXTENSIONS:
            return extension

    normalized_content_type = (content_type or "").strip().lower()
    if normalized_content_type == "application/vnd.rar":
        return ".rar"
    if normalized_content_type == "application/zip":
        return ".zip"
    return ".zip"


def _extract_user_name(user: User | None) -> str:
    """优先返回用户姓名，缺失时回退到 git_name。"""
    if user is None:
        return ""
    if user.name:
        return user.name
    if user.git_name:
        return user.git_name
    return ""


def _build_department_name_by_user_id(session: Session, skills: list[Skill]) -> dict[int, str]:
    """按用户批量解析技能创建者对应的二级部门名称。"""
    users_by_id = {int(skill.user_id): skill.user for skill in skills if skill.user is not None}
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


def _extract_secondary_department_name(department: Department | None, departments_by_id: dict[int, Department]) -> str:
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


def _extract_skill_metadata(*, package_filename: str, package_content: bytes) -> ExtractedSkillMetadata:
    """从压缩包中提取元数据，解析失败时回退为空元数据。"""
    try:
        archive_content = _open_skill_archive(package_filename=package_filename, package_content=package_content)
        skill_md_path = _find_skill_md_path(archive_content.file_names)
        if skill_md_path is None:
            return ExtractedSkillMetadata(name="", description="", skill_md_content=None)
        skill_md_content = _read_skill_md_content(archive_content.reader, skill_md_path)
    except UnicodeDecodeError:
        return ExtractedSkillMetadata(name="", description="", skill_md_content=None)
    except Exception as exc:
        if _should_fallback_to_manual_metadata(exc, package_filename=package_filename):
            return ExtractedSkillMetadata(name="", description="", skill_md_content=None)
        raise

    front_matter, body = _split_front_matter(skill_md_content)
    parsed_metadata = _parse_front_matter(front_matter)
    return ExtractedSkillMetadata(
        name=_extract_skill_name(parsed_metadata, body, package_filename),
        description=_extract_skill_description(parsed_metadata, body),
        skill_md_content=skill_md_content,
    )


def _should_fallback_to_manual_metadata(error: Exception, *, package_filename: str) -> bool:
    """判断是否应回退到手动补录模式。"""
    if str(error) in {"rar_dependency_missing", "rar_runtime_unavailable"}:
        return False
    return _is_archive_encrypted_error(error) or _is_lenient_rar_parse_error(
        error,
        package_filename=package_filename,
    )


def _is_lenient_rar_parse_error(error: Exception, *, package_filename: str) -> bool:
    """对 .rar 包中的可恢复解析错误放宽处理，允许走手动补录。"""
    return _resolve_archive_extension(package_filename) == ".rar" and str(error) == "invalid_package_archive"


def _is_archive_encrypted_error(error: Exception) -> bool:
    """判断异常是否表示压缩包已加密且当前未提供密码。"""
    error_name = error.__class__.__name__.lower()
    error_message = str(error).lower()
    return "password" in error_name or "password" in error_message or "encrypted" in error_message


def _open_skill_archive(*, package_filename: str, package_content: bytes) -> SkillArchiveContent:
    """根据压缩包格式打开 zip/rar 并返回统一读取对象。"""
    archive_type = _detect_archive_type(package_filename=package_filename, package_content=package_content)
    if archive_type == ".zip":
        return _open_zip_archive(package_content)
    if archive_type == ".rar":
        return _open_rar_archive(package_content)
    raise ValueError("invalid_package_archive")


def _detect_archive_type(*, package_filename: str, package_content: bytes) -> str:
    """结合文件头和扩展名识别压缩包格式。"""
    if zipfile.is_zipfile(io.BytesIO(package_content)):
        return ".zip"
    if _looks_like_rar_archive(package_content):
        return ".rar"
    return _resolve_archive_extension(package_filename)


def _open_zip_archive(package_content: bytes) -> SkillArchiveContent:
    """打开 zip 压缩包。"""
    try:
        archive = zipfile.ZipFile(io.BytesIO(package_content))
        archive.testzip()
    except zipfile.BadZipFile as exc:
        raise ValueError("invalid_package_archive") from exc
    return SkillArchiveContent(file_names=archive.namelist(), reader=archive)


def _open_rar_archive(package_content: bytes) -> SkillArchiveContent:
    """打开 rar 压缩包。"""
    try:
        import rarfile
    except ImportError as exc:
        raise RuntimeError("rar_dependency_missing") from exc
    try:
        archive = rarfile.RarFile(io.BytesIO(package_content))
        archive.infolist()
        _validate_rar_runtime(archive, rarfile=rarfile)
    except RuntimeError:
        raise
    except rarfile.NeedFirstVolume as exc:
        raise ValueError("invalid_package_archive") from exc
    except rarfile.PasswordRequired as exc:
        raise RuntimeError("encrypted_archive_requires_password") from exc
    except rarfile.RarCannotExec as exc:
        raise RuntimeError("rar_runtime_unavailable") from exc
    except rarfile.Error as exc:
        if _is_rar_runtime_error(exc):
            raise RuntimeError("rar_runtime_unavailable") from exc
        raise ValueError("invalid_package_archive") from exc
    return SkillArchiveContent(file_names=archive.namelist(), reader=archive)


def _validate_rar_runtime(archive: SkillArchiveReader, *, rarfile: Any) -> None:
    """验证当前环境是否具备读取 RAR 文件内容的运行时能力。"""
    for file_name in archive.namelist():
        if file_name.endswith("/"):
            continue
        try:
            archive.read(file_name)
        except rarfile.PasswordRequired as exc:
            raise RuntimeError("encrypted_archive_requires_password") from exc
        except rarfile.RarCannotExec as exc:
            raise RuntimeError("rar_runtime_unavailable") from exc
        except rarfile.Error as exc:
            if _is_rar_runtime_error(exc):
                raise RuntimeError("rar_runtime_unavailable") from exc
            raise ValueError("invalid_package_archive") from exc
        break


def _is_rar_runtime_error(error: Exception) -> bool:
    """判断异常是否表示当前环境缺少可用的 RAR 运行时解析能力。"""
    error_name = error.__class__.__name__.lower()
    error_message = str(error).lower()
    runtime_markers = ("cannot exec", "no suitable extractor", "unrar", "unar", "bsdtar", "tool not found")
    return "cannotexec" in error_name or any(marker in error_message for marker in runtime_markers)


def _looks_like_rar_archive(package_content: bytes) -> bool:
    """基于文件头检测 rar 压缩包。"""
    return package_content.startswith(b"Rar!\x1a\x07\x00") or package_content.startswith(b"Rar!\x1a\x07\x01\x00")


def _resolve_archive_extension(filename: str | None) -> str:
    """从文件名提取支持的压缩包扩展名，默认回退到 .zip。"""
    extension = Path(filename or "").suffix.lower()
    if extension in SUPPORTED_ARCHIVE_EXTENSIONS:
        return extension
    return ".zip"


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


def _read_skill_md_content(archive: SkillArchiveReader, skill_md_path: str) -> str:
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
    """解析头部元数据，兼容简单 key:value 格式。"""
    metadata: dict[str, str] = {}
    for raw_line in front_matter.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        normalized_key = key.strip().lower()
        normalized_value = value.strip().strip('"').strip("'")
        if normalized_key:
            metadata[normalized_key] = normalized_value
    return metadata


def _extract_skill_name(metadata: dict[str, str], body: str, package_filename: str) -> str:
    """按优先级提取 Skill 名称。"""
    if metadata.get("name"):
        return metadata["name"].strip()
    first_heading_match = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
    if first_heading_match:
        return first_heading_match.group(1).strip()
    return Path(package_filename).stem.strip()


def _extract_skill_description(metadata: dict[str, str], body: str) -> str:
    """按优先级提取 Skill 描述。"""
    if metadata.get("description"):
        return metadata["description"].strip()
    for paragraph in re.split(r"\n\s*\n", body):
        normalized = paragraph.strip()
        if not normalized or normalized.startswith("#"):
            continue
        return normalized
    return ""
