"""用户自定义模型设置 HTTP 请求模型。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr, field_validator


class ModelSettingStrict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ModelSettingUpdateRequest(ModelSettingStrict):
    enabled: StrictBool
    api_base: StrictStr | None = Field(default=None, max_length=255)
    model: StrictStr | None = Field(default=None, max_length=64)
    api_key: StrictStr | None = Field(default=None, max_length=512)

    @field_validator("api_base", "model")
    @classmethod
    def reject_control(cls, value: str | None) -> str | None:
        if value is not None and any(ord(char) < 32 for char in value):
            raise ValueError("包含无效字符")
        return value

    @field_validator("api_key")
    @classmethod
    def reject_control_key(cls, value: str | None) -> str | None:
        if value is not None and any(ord(char) < 32 for char in value):
            raise ValueError("API Key 包含无效字符")
        return value
