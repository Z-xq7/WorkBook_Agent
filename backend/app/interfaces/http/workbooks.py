"""自动组卷预览与确认创建接口。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header

from app.application.workbook_ports import PaperRequest
from app.application.workbook_service import WorkbookService
from app.domain.accounts import User
from app.interfaces.http.dependencies import get_current_user, get_workbook_service
from app.interfaces.http.idempotency import require_idempotency_key
from app.interfaces.http.workbook_schemas import (
    PaperPreviewRequest,
    PaperPreviewResponse,
    WorkbookCreatedResponse,
    WorkbookCreateRequest,
)

router = APIRouter(prefix="/exercises", tags=["自动组卷"])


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
    key = require_idempotency_key(idempotency_key)
    view = await service.create(
        user_id=user.id,
        idempotency_key=key,
        command=_command(payload),
        question_ids=tuple(payload.question_ids),
    )
    return WorkbookCreatedResponse.from_view(view)
