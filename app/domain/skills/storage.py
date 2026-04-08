from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from app.core.config import MinioSettings


@dataclass(frozen=True)
class SkillPackageUploadResult:
    """Skill 压缩包上传结果。"""

    path: str


@dataclass(frozen=True)
class SkillPackageDownloadResult:
    """Skill 压缩包下载结果，统一封装文件名、内容与类型。"""

    filename: str
    content: bytes
    content_type: str = "application/zip"


class SkillPackageStorage(Protocol):
    """Skill 压缩包存储抽象。"""

    def upload_package(
        self,
        *,
        skill_id: int,
        filename: str,
        content: bytes,
    ) -> SkillPackageUploadResult:
        """上传 Skill 压缩包并返回对象路径。"""

    def download_package(self, *, path: str) -> SkillPackageDownloadResult:
        """下载 Skill 压缩包并返回文件内容。"""


class MinioSkillPackageStorage:
    """基于 MinIO 的 Skill 压缩包存储实现。"""

    def __init__(self, settings: MinioSettings) -> None:
        """使用 MinIO 配置初始化存储客户端。"""
        self._settings = settings

    def upload_package(
        self,
        *,
        skill_id: int,
        filename: str,
        content: bytes,
    ) -> SkillPackageUploadResult:
        """上传 Skill 压缩包到 MinIO，并返回对象路径。"""
        object_path = f"skills/{skill_id}/{Path(filename).name}"

        try:
            from io import BytesIO

            from minio import Minio
        except ImportError as exc:
            raise RuntimeError("minio_dependency_missing") from exc

        client = Minio(
            self._settings.endpoint,
            access_key=self._settings.access_key,
            secret_key=self._settings.secret_key,
            secure=self._settings.secure,
        )

        bucket_name = self._settings.bucket
        if not client.bucket_exists(bucket_name):
            client.make_bucket(bucket_name)

        client.put_object(
            bucket_name=bucket_name,
            object_name=object_path,
            data=BytesIO(content),
            length=len(content),
            content_type="application/zip",
        )
        return SkillPackageUploadResult(path=object_path)

    def download_package(self, *, path: str) -> SkillPackageDownloadResult:
        """从 MinIO 读取 Skill 压缩包内容，供接口直接返回下载。"""
        try:
            from minio import Minio
            from minio.error import S3Error
        except ImportError as exc:
            raise RuntimeError("minio_dependency_missing") from exc

        client = Minio(
            self._settings.endpoint,
            access_key=self._settings.access_key,
            secret_key=self._settings.secret_key,
            secure=self._settings.secure,
        )

        response = None
        try:
            response = client.get_object(self._settings.bucket, path)
            content = response.read()
        except S3Error as exc:
            if exc.code in {"NoSuchKey", "NoSuchObject", "NoSuchVersion"}:
                raise FileNotFoundError(path) from exc
            raise RuntimeError("skill_package_download_failed") from exc
        finally:
            if response is not None:
                response.close()
                response.release_conn()

        return SkillPackageDownloadResult(
            filename=Path(path).name or "skill-package.zip",
            content=content,
        )
