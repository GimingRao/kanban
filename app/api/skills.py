from __future__ import annotations

from io import BytesIO
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user, get_db_session, get_skill_package_storage
from app.api.errors import raise_api_error
from app.core.models import User
from app.domain.skills import (
    create_skill_payload,
    create_skill_star_payload,
    delete_skill_star_payload,
    get_skill_detail_payload,
    get_skill_package_download_payload,
    list_skill_rankings_payload,
    list_skills_payload,
    map_skill_read_error,
    map_skill_star_error,
    update_skill_payload,
)
from app.domain.skills.schemas import SkillCreateRequest, SkillUpdateRequest
from app.domain.skills.storage import SkillPackageStorage

router = APIRouter(prefix="/api/v1/skills", tags=["skills"])

SUPPORTED_ARCHIVE_EXTENSIONS = (".zip", ".rar")


def _is_supported_archive_filename(filename: str) -> bool:
    normalized_filename = (filename or "").strip().lower()
    return normalized_filename.endswith(SUPPORTED_ARCHIVE_EXTENSIONS)


def _supported_archive_label() -> str:
    return "zip/rar"


def _invalid_package_file_message() -> str:
    return f"Skill 压缩包必须是 {_supported_archive_label()} 文件。"


def _invalid_package_archive_message() -> str:
    return f"Skill 压缩包不是有效的 {_supported_archive_label()} 文件。"


def _package_required_for_parse_message() -> str:
    return f"勾选解析压缩包时，必须重新上传 {_supported_archive_label()} 文件。"


@router.get("")
def get_skills_endpoint(
    keyword: str | None = Query(None, description="按名称和描述搜索的关键字"),
    tag: str | None = Query(None, description="按标签过滤"),
    starred_only: bool = Query(False, description="只查看当前用户已收藏的 Skill"),
    sort: str | None = Query("newest", description="排序方式：newest、download_count、star_count"),
    owner_user_id: int | None = Query(None, ge=1, description="只查看指定用户创建的 Skills"),
    owner_department_id: int | None = Query(None, ge=1, description="只查看指定部门口径下用户创建的 Skills"),
    owner_department_level: int | None = Query(None, ge=2, le=3, description="部门筛选层级：2 或 3"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_active_user),
) -> dict[str, Any]:
    try:
        return list_skills_payload(
            session,
            keyword=keyword,
            tag=tag,
            page=page,
            page_size=page_size,
            current_user=current_user,
            starred_only=starred_only,
            sort=sort or "newest",
            owner_user_id=owner_user_id,
            owner_department_id=owner_department_id,
            owner_department_level=owner_department_level,
        )
    except ValueError as exc:
        mapped = map_skill_read_error(exc)
        if mapped is not None:
            status_code, code, message = mapped
            raise_api_error(status_code=status_code, code=code, message=message)
        raise


@router.get("/rankings")
def get_skill_rankings_endpoint(
    scope: str = Query("department_l2", description="排行榜维度：department_l2、department_l3、user"),
    metric: str = Query("skill_count", description="排行指标：skill_count、download_count、star_count"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(10, ge=1, le=50, description="每页数量"),
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_active_user),
) -> dict[str, Any]:
    del current_user
    try:
        return list_skill_rankings_payload(
            session,
            scope=scope,
            metric=metric,
            page=page,
            page_size=page_size,
        )
    except ValueError as exc:
        mapped = map_skill_read_error(exc)
        if mapped is not None:
            status_code, code, message = mapped
            raise_api_error(status_code=status_code, code=code, message=message)
        raise


@router.get("/{skill_id}")
def get_skill_detail_endpoint(
    skill_id: int = Path(..., ge=1, description="Skill 主键"),
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_active_user),
) -> dict[str, Any]:
    try:
        return get_skill_detail_payload(session, skill_id=skill_id, current_user=current_user)
    except ValueError as exc:
        mapped = map_skill_read_error(exc)
        if mapped is not None:
            status_code, code, message = mapped
            raise_api_error(status_code=status_code, code=code, message=message)
        if str(exc) == "skill_not_found":
            raise HTTPException(status_code=404, detail="Skill not found") from exc
        raise


@router.post("/{skill_id}/star")
def star_skill_endpoint(
    skill_id: int = Path(..., ge=1, description="Skill 主键"),
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_active_user),
) -> dict[str, Any]:
    try:
        payload = create_skill_star_payload(session, skill_id=skill_id, current_user=current_user)
    except ValueError as exc:
        mapped = map_skill_star_error(exc)
        if mapped is not None:
            status_code, code, message = mapped
            raise_api_error(status_code=status_code, code=code, message=message)
        raise

    session.commit()
    return payload


@router.delete("/{skill_id}/star")
def unstar_skill_endpoint(
    skill_id: int = Path(..., ge=1, description="Skill 主键"),
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_active_user),
) -> dict[str, Any]:
    try:
        payload = delete_skill_star_payload(session, skill_id=skill_id, current_user=current_user)
    except ValueError as exc:
        mapped = map_skill_star_error(exc)
        if mapped is not None:
            status_code, code, message = mapped
            raise_api_error(status_code=status_code, code=code, message=message)
        raise

    session.commit()
    return payload


@router.get("/download/{skill_name}")
def download_skill_package_endpoint(
    skill_name: str = Path(..., min_length=1, description="Skill 名称"),
    session: Session = Depends(get_db_session),
    package_storage: SkillPackageStorage = Depends(get_skill_package_storage),
) -> StreamingResponse:
    try:
        package = get_skill_package_download_payload(
            session,
            skill_name=skill_name,
            package_storage=package_storage,
        )
    except ValueError as exc:
        if str(exc) == "skill_not_found":
            raise HTTPException(status_code=404, detail="Skill not found") from exc
        if str(exc) == "skill_package_path_missing":
            raise_api_error(status_code=404, code="SKILL_PACKAGE_NOT_FOUND", message="Skill 压缩包不存在。")
        raise
    except FileNotFoundError:
        raise_api_error(status_code=404, code="SKILL_PACKAGE_NOT_FOUND", message="Skill 压缩包不存在。")
    except RuntimeError as exc:
        if str(exc) == "minio_dependency_missing":
            raise_api_error(status_code=500, code="MINIO_DEPENDENCY_MISSING", message="MinIO 依赖未安装。")
        if str(exc) == "skill_package_download_failed":
            raise_api_error(status_code=502, code="SKILL_PACKAGE_DOWNLOAD_FAILED", message="Skill 压缩包下载失败。")
        raise

    return StreamingResponse(
        BytesIO(package.content),
        media_type=package.content_type,
        headers={"Content-Disposition": _build_download_content_disposition(package.filename)},
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_skill_endpoint(
    name: str | None = Form(default=""),
    description: str | None = Form(default=""),
    version: str | None = Form(default=""),
    labels: str | None = Form(default="[]"),
    visible_department_ids: str | None = Form(default="[]"),
    package_file: UploadFile = File(...),
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_active_user),
    package_storage: SkillPackageStorage = Depends(get_skill_package_storage),
) -> dict[str, Any]:
    if not package_file.filename:
        raise_api_error(status_code=400, code="INVALID_PACKAGE_FILE", message="Skill 压缩包文件名不能为空。")

    if not _is_supported_archive_filename(package_file.filename):
        raise_api_error(status_code=400, code="INVALID_PACKAGE_FILE", message=_invalid_package_file_message())

    try:
        payload = SkillCreateRequest.from_form_data(
            name=name,
            description=description,
            version=version,
            labels=labels,
            visible_department_ids=visible_department_ids,
        )
    except ValueError as exc:
        if str(exc) == "invalid_labels":
            raise_api_error(status_code=400, code="INVALID_LABELS", message="labels 必须是 JSON 数组字符串。")
        if str(exc) == "invalid_visible_department_ids":
            raise_api_error(status_code=400, code="INVALID_VISIBLE_DEPARTMENT_IDS", message="visible_department_ids 必须是 JSON 数组字符串。")
        raise

    package_content = await package_file.read()
    try:
        skill = create_skill_payload(
            session,
            payload=payload,
            current_user=current_user,
            package_filename=package_file.filename,
            package_content=package_content,
            package_storage=package_storage,
        )
    except ValueError as exc:
        message = str(exc)
        if message == "empty_package_file":
            raise_api_error(status_code=400, code="EMPTY_PACKAGE_FILE", message="Skill 压缩包内容不能为空。")
        if message == "invalid_package_archive":
            raise_api_error(status_code=400, code="INVALID_PACKAGE_ARCHIVE", message=_invalid_package_archive_message())
        if message == "skill_metadata_required":
            raise_api_error(
                status_code=400,
                code="SKILL_METADATA_REQUIRED",
                message="无法从压缩包解析 Skill 信息，请手动填写名称和描述后重新提交。",
            )
        if message == "skill_name_already_exists":
            raise_api_error(status_code=409, code="SKILL_NAME_ALREADY_EXISTS", message="Skill 名称已存在。")
        if message == "invalid_visible_department_ids":
            raise_api_error(status_code=400, code="INVALID_VISIBLE_DEPARTMENT_IDS", message="visible_department_ids 包含不存在的部门。")
        raise
    except RuntimeError as exc:
        if str(exc) == "minio_dependency_missing":
            raise_api_error(status_code=500, code="MINIO_DEPENDENCY_MISSING", message="MinIO 依赖未安装。")
        if str(exc) == "minio_settings_missing":
            raise_api_error(status_code=500, code="MINIO_SETTINGS_MISSING", message="MinIO 配置缺失。")
        if str(exc) == "rar_dependency_missing":
            raise_api_error(status_code=500, code="RAR_DEPENDENCY_MISSING", message="RAR 解析依赖未安装。")
        if str(exc) == "rar_runtime_unavailable":
            raise_api_error(status_code=500, code="RAR_RUNTIME_UNAVAILABLE", message="RAR 解析运行时不可用，请检查服务端是否安装 unrar/unar/bsdtar。")
        raise

    session.commit()
    return skill


@router.put("/{skill_id}")
async def update_skill_endpoint(
    skill_id: int = Path(..., ge=1, description="Skill 主键"),
    description: str | None = Form(default=""),
    version: str | None = Form(default=""),
    labels: str | None = Form(default="[]"),
    parse_package_metadata: str | None = Form(default="false"),
    visible_department_ids: str | None = Form(default=None),
    package_file: UploadFile | None = File(default=None),
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_active_user),
    package_storage: SkillPackageStorage = Depends(get_skill_package_storage),
) -> dict[str, Any]:
    if package_file is not None:
        if not package_file.filename:
            raise_api_error(status_code=400, code="INVALID_PACKAGE_FILE", message="Skill 压缩包文件名不能为空。")
        if not _is_supported_archive_filename(package_file.filename):
            raise_api_error(status_code=400, code="INVALID_PACKAGE_FILE", message=_invalid_package_file_message())

    try:
        payload = SkillUpdateRequest.from_form_data(
            description=description,
            version=version,
            labels=labels,
            parse_package_metadata=parse_package_metadata,
            visible_department_ids=visible_department_ids,
        )
    except ValueError as exc:
        if str(exc) == "invalid_labels":
            raise_api_error(status_code=400, code="INVALID_LABELS", message="labels 必须是 JSON 数组字符串。")
        if str(exc) == "invalid_visible_department_ids":
            raise_api_error(status_code=400, code="INVALID_VISIBLE_DEPARTMENT_IDS", message="visible_department_ids 必须是 JSON 数组字符串。")
        raise

    if payload.parse_package_metadata and package_file is None:
        raise_api_error(
            status_code=400,
            code="SKILL_PACKAGE_REQUIRED_FOR_PARSE",
            message=_package_required_for_parse_message(),
        )

    package_content = await package_file.read() if package_file is not None else None
    package_filename = package_file.filename if package_file is not None else None

    try:
        skill = update_skill_payload(
            session,
            skill_id=skill_id,
            payload=payload,
            current_user=current_user,
            package_filename=package_filename,
            package_content=package_content,
            package_storage=package_storage,
        )
    except ValueError as exc:
        message = str(exc)
        if message == "skill_not_found":
            raise HTTPException(status_code=404, detail="Skill not found") from exc
        if message == "empty_package_file":
            raise_api_error(status_code=400, code="EMPTY_PACKAGE_FILE", message="Skill 压缩包内容不能为空。")
        if message == "invalid_package_archive":
            raise_api_error(status_code=400, code="INVALID_PACKAGE_ARCHIVE", message=_invalid_package_archive_message())
        if message == "skill_package_parse_failed":
            raise_api_error(
                status_code=400,
                code="SKILL_PACKAGE_PARSE_FAILED",
                message="无法解析压缩包中的 SKILL.md 和描述，请检查 zip/rar 内容后重试。",
            )
        if message == "invalid_visible_department_ids":
            raise_api_error(status_code=400, code="INVALID_VISIBLE_DEPARTMENT_IDS", message="visible_department_ids 包含不存在的部门。")
        raise
    except PermissionError as exc:
        if str(exc) == "skill_update_forbidden":
            raise_api_error(status_code=403, code="SKILL_UPDATE_FORBIDDEN", message="只有 Skill owner 才能更新自己的 Skill。")
        raise
    except RuntimeError as exc:
        if str(exc) == "minio_dependency_missing":
            raise_api_error(status_code=500, code="MINIO_DEPENDENCY_MISSING", message="MinIO 依赖未安装。")
        if str(exc) == "minio_settings_missing":
            raise_api_error(status_code=500, code="MINIO_SETTINGS_MISSING", message="MinIO 配置缺失。")
        if str(exc) == "rar_dependency_missing":
            raise_api_error(status_code=500, code="RAR_DEPENDENCY_MISSING", message="RAR 解析依赖未安装。")
        if str(exc) == "rar_runtime_unavailable":
            raise_api_error(status_code=500, code="RAR_RUNTIME_UNAVAILABLE", message="RAR 解析运行时不可用，请检查服务端是否安装 unrar/unar/bsdtar。")
        raise

    session.commit()
    return skill


def _build_download_content_disposition(filename: str) -> str:
    fallback_filename = "".join(char if char.isascii() and char not in {'"', "\\"} else "_" for char in filename)
    fallback_filename = fallback_filename or "skill-package.zip"
    quoted_filename = quote(filename)
    return f"attachment; filename=\"{fallback_filename}\"; filename*=UTF-8''{quoted_filename}"
