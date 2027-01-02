from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.application.knowledge_base_ports import MAX_DOCUMENT_BYTES
from app.domain.accounts import User
from app.domain.assistant import MAX_ATTACHMENT_BYTES

LOGIN_BODY_LIMIT = 16_384
# multipart 边界、表单字段与文件头开销留 1 MiB 余量；超过此上限的请求在路由解析前直接拒绝。
MULTIPART_OVERHEAD_BYTES = 1024 * 1024
UPLOAD_BODY_LIMITS: dict[str, tuple[int, str, str]] = {
    "/api/v1/assistant/attachments": (
        MAX_ATTACHMENT_BYTES + MULTIPART_OVERHEAD_BYTES,
        "ASSISTANT_ATTACHMENT_TOO_LARGE",
        "单个附件不能超过 5 MiB",
    ),
    "/api/v1/admin/knowledge-base/documents": (
        MAX_DOCUMENT_BYTES + MULTIPART_OVERHEAD_BYTES,
        "DOCUMENT_TOO_LARGE",
        "资料文件不能超过 20 MiB",
    ),
}


class LoginRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=False)

    login: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class UserResponse(BaseModel):
    id: UUID
    login: str
    role: str

    @classmethod
    def from_user(cls, user: User) -> UserResponse:
        return cls(id=user.id, login=user.login, role=user.role.value)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class HealthResponse(BaseModel):
    status: str


class ErrorResponse(BaseModel):
    code: str
    message: str
    trace_id: str
    details: dict[str, object] | None = None
