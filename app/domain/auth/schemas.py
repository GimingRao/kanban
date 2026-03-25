from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    """工号登录请求。"""

    worker_id: str = Field(..., min_length=1, description="登录工号")
    password: str = Field(..., min_length=6, description="登录密码")


class LoginResolveRequest(BaseModel):
    """登录分流确认请求。"""

    worker_id: str = Field(..., min_length=1, description="待绑定工号")
    password: str = Field(..., min_length=6, description="登录密码")
    action: Literal["claim_existing", "create_new"] = Field(..., description="分流动作")
    candidate_user_id: int | None = Field(None, ge=1, description="待认领的历史账号 ID")


class PasswordChangeRequest(BaseModel):
    """修改密码请求。"""

    old_password: str = Field(..., min_length=6, description="旧密码")
    new_password: str = Field(..., min_length=6, description="新密码")


class WorkerProfileBindRequest(BaseModel):
    """当前用户绑定工号请求。"""

    worker_id: str = Field(..., min_length=1, description="工号")
