"""题目生成任务创建、查询与取消接口。"""

from __future__ import annotations

import re
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header

from app.application.generation_ports import CreateGenerationTaskCommand
from app.application.generation_task_service import GenerationTaskService
from app.domain.accounts import User
from app.domain.knowledge import Difficulty
from app.interfaces.http.dependencies import (
    get_current_user,
    get_generation_task_service,
)
from app.interfaces.http.errors import ApiError
from app.interfaces.http.generation_schemas import (
    GenerationTaskCreatedResponse,
    GenerationTaskCreateRequest,
    GenerationTaskResponse,
)

router = APIRouter(prefix="/generation-tasks", tags=["题目生成"])
IDEMPOTENCY_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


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


@router.post("", response_model=GenerationTaskCreatedResponse, status_code=202)
async def create_generation_task(
    payload: GenerationTaskCreateRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[GenerationTaskService, Depends(get_generation_task_service)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> GenerationTaskCreatedResponse:
    key = _require_idempotency_key(idempotency_key)
    command = CreateGenerationTaskCommand(
        subject_id=payload.subject_id,
        knowledge_point_ids=tuple(payload.knowledge_point_ids),
        question_counts=dict(payload.question_counts),
        difficulty=(
            None
            if payload.difficulty == "auto"
            else Difficulty(payload.difficulty)
        ),
        bloom_levels=tuple(payload.bloom_levels),
    )
    created = await service.create(
        user_id=user.id,
        idempotency_key=key,
        command=command,
    )
    return GenerationTaskCreatedResponse(
        task_id=created.task_id,
        exercise_id=created.exercise_id,
        status=created.status,
        queued=created.queued,
        queue_position=created.queue_position,
    )


@router.get("/{task_id}", response_model=GenerationTaskResponse)
async def get_generation_task(
    task_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[GenerationTaskService, Depends(get_generation_task_service)],
) -> GenerationTaskResponse:
    task = await service.get(task_id, user.id)
    return GenerationTaskResponse.from_view(task)


@router.delete("/{task_id}", response_model=GenerationTaskResponse)
async def cancel_generation_task(
    task_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[GenerationTaskService, Depends(get_generation_task_service)],
) -> GenerationTaskResponse:
    task = await service.cancel(task_id, user.id)
    return GenerationTaskResponse.from_view(task)
