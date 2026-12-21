"""错因变式任务创建的应用层契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.application.generation_ports import GenerationTaskCreated
from app.domain.variant import VariantCause


class VariantCauseRequired(Exception):
    code = "VARIANT_CAUSE_REQUIRED"


class VariantSourceUnavailable(Exception):
    code = "VARIANT_SOURCE_UNAVAILABLE"

    def __init__(self, message: str = "原题已不可用") -> None:
        super().__init__(message)
        self.message = message


class VariantSourceTypeUnsupported(Exception):
    code = "VARIANT_SOURCE_TYPE_UNSUPPORTED"

    def __init__(self, message: str = "当前不支持该题型的变式生成") -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True, slots=True)
class CreateVariantTaskCommand:
    wrong_id: UUID
    error_cause: VariantCause | None
    count: int | None


class VariantTaskStore(Protocol):
    async def create_variant_task(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        request_hash: str,
        command: CreateVariantTaskCommand,
        global_limit: int,
    ) -> GenerationTaskCreated: ...
