"""AI 学习助手 HTTP 请求模型。"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StrictStr,
    field_validator,
)


def _to_uuid(value: object) -> object:
    """严格模式下仍需接受 JSON 中的 UUID 字符串。"""

    return UUID(value) if isinstance(value, str) else value


AttachmentId = Annotated[UUID, BeforeValidator(_to_uuid)]


class AssistantStrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AssistantMessageRequest(AssistantStrictRequest):
    content: StrictStr = Field(min_length=1, max_length=1000)
    attachment_ids: list[AttachmentId] = Field(default_factory=list, max_length=3)
    model_source: Literal["official", "custom"] | None = None

    @field_validator("content")
    @classmethod
    def require_non_blank(cls, value: str) -> str:
        clean = value.strip()
        if not clean:
            raise ValueError("消息内容不能为空")
        return clean


class AssistantRegenerateRequest(AssistantStrictRequest):
    model_source: Literal["official", "custom"] | None = None


class ToolConfirmRequest(AssistantStrictRequest):
    confirm: StrictBool
