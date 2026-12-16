from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.accounts import User

LOGIN_BODY_LIMIT = 16_384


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
