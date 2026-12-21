"""错因驱动变式任务创建接口。"""

from __future__ import annotations

import re
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, ConfigDict, Field

from app.application.variant_ports import CreateVariantTaskCommand
from app.application.variant_task_service import VariantTaskService
from app.domain.accounts import User
from app.domain.variant import VariantCause
from app.interfaces.http.dependencies import (
    get_current_user,
    get_variant_task_service,
)
from app.interfaces.http.errors import ApiError
from app.interfaces.http.generation_schemas import GenerationTaskCreatedResponse

router = APIRouter(tags=["错题变式"])
IDEMPOTENCY_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


class VariantCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error_cause: VariantCause | None = None
    count: int | None = Field(default=None, ge=1, le=3)


def _require_idempotency_key(value: str | None) -> str:
    if value is None:
        raise ApiError(400, "IDEMPOTENCY_KEY_REQUIRED", "请求必须提供 Idempotency-Key")
    if not IDEMPOTENCY_PATTERN.fullmatch(value):
        raise ApiError(
            400,
            "IDEMPOTENCY_KEY_INVALID",
            "Idempotency-Key 必须是 16 到 64 位字母、数字、下划线或连字符",
        )
    return value


@router.post(
    "/wrong-questions/{wrong_id}/variants",
    response_model=GenerationTaskCreatedResponse,
    status_code=202,
)
async def create_variant_task(
    wrong_id: UUID,
    payload: VariantCreateRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[VariantTaskService, Depends(get_variant_task_service)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> GenerationTaskCreatedResponse:
    key = _require_idempotency_key(idempotency_key)
    try:
        created = await service.create(
            user_id=user.id,
            idempotency_key=key,
            command=CreateVariantTaskCommand(
                wrong_id=wrong_id,
                error_cause=payload.error_cause,
                count=payload.count,
            ),
        )
    except LookupError as error:
        raise ApiError(
            404,
            "WRONG_QUESTION_NOT_FOUND",
            "错题不存在",
        ) from error
    return GenerationTaskCreatedResponse(
        task_id=created.task_id,
        exercise_id=created.exercise_id,
        status=created.status,
        queued=created.queued,
        queue_position=created.queue_position,
    )
