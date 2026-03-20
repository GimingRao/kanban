from __future__ import annotations

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    """邮箱登录请求。"""

    email: str = Field(..., description="登录邮箱")
    password: str = Field(..., min_length=6, description="登录密码")


class PasswordChangeRequest(BaseModel):
    """修改密码请求。"""

    old_password: str = Field(..., min_length=6, description="旧密码")
    new_password: str = Field(..., min_length=6, description="新密码")


class WorkerProfileBindRequest(BaseModel):
    """当前用户绑定工号请求。"""

    worker_id: str = Field(..., min_length=1, description="工号")
