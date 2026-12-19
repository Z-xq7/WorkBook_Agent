"""题目生成任务创建、查询与取消接口。"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import StreamingResponse

from app.application.generation_ports import CreateGenerationTaskCommand
from app.application.generation_stream import (
    GenerationEventCursor,
    GenerationStreamSnapshot,
    format_sse,
)
from app.application.generation_task_service import GenerationTaskService
from app.domain.accounts import User
from app.domain.generation import TaskStatus
from app.domain.knowledge import Difficulty
from app.infrastructure.generation_stream_reader import (
    SqlAlchemyGenerationStreamReader,
)
from app.interfaces.http.dependencies import (
    get_current_user,
    get_generation_task_service,
    get_stream_current_user,
)
from app.interfaces.http.errors import ApiError
from app.interfaces.http.generation_schemas import (
    GenerationTaskCreatedResponse,
    GenerationTaskCreateRequest,
    GenerationTaskResponse,
)

router = APIRouter(prefix="/generation-tasks", tags=["题目生成"])
IDEMPOTENCY_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
logger = logging.getLogger(__name__)
_TERMINAL_STATUSES = {
    TaskStatus.SUCCEEDED,
    TaskStatus.PARTIALLY_SUCCEEDED,
    TaskStatus.FAILED,
    TaskStatus.CANCELLED,
}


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


async def generation_event_stream(
    load_snapshot: Callable[[], Awaitable[GenerationStreamSnapshot]],
    *,
    poll_interval: float = 1.0,
    heartbeat_interval: float = 15.0,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> AsyncIterator[str]:
    """周期采样任务快照，发送增量事件与 SSE 心跳。"""

    cursor = GenerationEventCursor()
    loop = asyncio.get_running_loop()
    next_heartbeat = loop.time() + heartbeat_interval
    while True:
        try:
            snapshot = await load_snapshot()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.error(
                "generation_stream_read_failed error_type=%s",
                type(error).__name__,
            )
            yield ": stream unavailable\n\n"
            return
        events = cursor.advance(snapshot, clock())
        for event in events:
            yield format_sse(event)
        if events:
            next_heartbeat = loop.time() + heartbeat_interval
        elif loop.time() >= next_heartbeat:
            yield ": keep-alive\n\n"
            next_heartbeat = loop.time() + heartbeat_interval
        if snapshot.status in _TERMINAL_STATUSES:
            return
        await asyncio.sleep(poll_interval)


@router.get("/{task_id}/stream")
async def stream_generation_task(
    task_id: UUID,
    request: Request,
    user: Annotated[User, Depends(get_stream_current_user)],
) -> StreamingResponse:
    """返回仅所有者可读取的数据库驱动任务事件流。"""

    reader = SqlAlchemyGenerationStreamReader(request.app.state.session_factory)
    await reader.read(task_id, user.id)

    async def load() -> GenerationStreamSnapshot:
        return await reader.read(task_id, user.id)

    return StreamingResponse(
        generation_event_stream(load),
        media_type="text/event-stream; charset=utf-8",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
