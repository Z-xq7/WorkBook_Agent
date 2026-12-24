"""AI 学习助手会话、消息流与工具确认接口。"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import StreamingResponse

from app.application.assistant_service import AssistantService
from app.domain.accounts import User
from app.interfaces.http.assistant_schemas import (
    AssistantMessageRequest,
    ToolConfirmRequest,
)
from app.interfaces.http.dependencies import get_assistant_service, get_current_user

router = APIRouter(prefix="/assistant", tags=["AI 学习助手"])


@router.post("/conversations", status_code=201)
async def create_conversation(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[AssistantService, Depends(get_assistant_service)],
) -> dict[str, object]:
    return await service.create_conversation(user.id)


@router.get("/conversations")
async def list_conversations(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[AssistantService, Depends(get_assistant_service)],
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> dict[str, object]:
    return await service.list_conversations(user.id, page=page, size=size)


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[AssistantService, Depends(get_assistant_service)],
) -> dict[str, object]:
    return await service.get_conversation(user.id, conversation_id)


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[AssistantService, Depends(get_assistant_service)],
) -> Response:
    await service.delete_conversation(user.id, conversation_id)
    return Response(status_code=204)


@router.post("/conversations/{conversation_id}/messages")
async def send_message(
    conversation_id: UUID,
    payload: AssistantMessageRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[AssistantService, Depends(get_assistant_service)],
) -> StreamingResponse:
    events = await service.send_message(
        user_id=user.id,
        conversation_id=conversation_id,
        content=payload.content,
    )

    async def stream_events() -> AsyncIterator[str]:
        for event in events:
            data = json.dumps(event["data"], ensure_ascii=False, separators=(",", ":"))
            yield f"event: {event['event']}\ndata: {data}\n\n"

    return StreamingResponse(
        stream_events(),
        media_type="text/event-stream; charset=utf-8",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/tool-calls/{tool_call_id}/confirm")
async def confirm_tool_call(
    tool_call_id: UUID,
    payload: ToolConfirmRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[AssistantService, Depends(get_assistant_service)],
) -> dict[str, object]:
    return await service.confirm_tool_call(
        user_id=user.id,
        tool_call_id=tool_call_id,
        confirm=payload.confirm,
    )
