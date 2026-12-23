"""自动组卷预览与确认创建接口。"""

from __future__ import annotations

import re
from typing import Annotated

from fastapi import APIRouter, Depends, Header

from app.application.workbook_ports import PaperRequest
from app.application.workbook_service import WorkbookService
from app.domain.accounts import User
from app.interfaces.http.dependencies import get_current_user, get_workbook_service
from app.interfaces.http.errors import ApiError
from app.interfaces.http.workbook_schemas import (
    PaperPreviewRequest,
    PaperPreviewResponse,
    WorkbookCreatedResponse,
    WorkbookCreateRequest,
)

router = APIRouter(prefix="/exercises", tags=["自动组卷"])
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


def _command(payload: PaperPreviewRequest) -> PaperRequest:
    return PaperRequest(
        subject_id=payload.subject_id,
        strategy=payload.strategy,
        total_count=payload.total_count,
        chapter_ids=tuple(payload.chapter_ids),
        knowledge_point_ids=tuple(payload.knowledge_point_ids),
    )


@router.post("/preview", response_model=PaperPreviewResponse)
async def preview_workbook(
    payload: PaperPreviewRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[WorkbookService, Depends(get_workbook_service)],
) -> PaperPreviewResponse:
    view = await service.preview(user_id=user.id, command=_command(payload))
    return PaperPreviewResponse.from_view(view)


@router.post(
    "",
    response_model=WorkbookCreatedResponse,
    status_code=201,
)
async def create_workbook(
    payload: WorkbookCreateRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[WorkbookService, Depends(get_workbook_service)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> WorkbookCreatedResponse:
    key = _require_idempotency_key(idempotency_key)
    view = await service.create(
        user_id=user.id,
        idempotency_key=key,
        command=_command(payload),
        question_ids=tuple(payload.question_ids),
    )
    return WorkbookCreatedResponse.from_view(view)
