"""AI 学习助手 HTTP 请求模型。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr, field_validator


class AssistantStrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AssistantMessageRequest(AssistantStrictRequest):
    content: StrictStr = Field(min_length=1, max_length=1000)

    @field_validator("content")
    @classmethod
    def require_non_blank(cls, value: str) -> str:
        clean = value.strip()
        if not clean:
            raise ValueError("消息内容不能为空")
        return clean


class ToolConfirmRequest(AssistantStrictRequest):
    confirm: StrictBool
