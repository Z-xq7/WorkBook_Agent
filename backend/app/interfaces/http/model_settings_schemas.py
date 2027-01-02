"""用户自定义模型配置与用途分配的 HTTP 请求模型。"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator


class ModelSettingStrict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ModelConfigCreateRequest(ModelSettingStrict):
    name: StrictStr = Field(max_length=40)
    api_base: StrictStr = Field(max_length=255)
    model: StrictStr = Field(max_length=64)
    api_key: StrictStr = Field(max_length=512)

    @field_validator("name", "api_base", "model")
    @classmethod
    def reject_control(cls, value: str) -> str:
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("包含无效字符")
        return value

    @field_validator("api_key")
    @classmethod
    def reject_control_key(cls, value: str) -> str:
        if any(ord(char) < 32 for char in value):
            raise ValueError("API Key 包含无效字符")
        return value


class ModelConfigUpdateRequest(ModelSettingStrict):
    name: StrictStr | None = Field(default=None, max_length=40)
    api_base: StrictStr | None = Field(default=None, max_length=255)
    model: StrictStr | None = Field(default=None, max_length=64)
    api_key: StrictStr | None = Field(default=None, max_length=512)

    @field_validator("name", "api_base", "model")
    @classmethod
    def reject_control(cls, value: str | None) -> str | None:
        if value is not None and any(
            ord(char) < 32 or ord(char) == 127 for char in value
        ):
            raise ValueError("包含无效字符")
        return value

    @field_validator("api_key")
    @classmethod
    def reject_control_key(cls, value: str | None) -> str | None:
        if value is not None and any(ord(char) < 32 for char in value):
            raise ValueError("API Key 包含无效字符")
        return value


class ModelAssignmentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: UUID | None
