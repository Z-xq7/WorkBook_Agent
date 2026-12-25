"""自动组卷预览、候选题与确认/补题接口。"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header

from app.application.workbook_ports import PaperCandidateFilter, PaperRequest
from app.application.workbook_service import WorkbookService
from app.application.workbook_supplement_service import WorkbookSupplementService
from app.domain.accounts import User
from app.interfaces.http.dependencies import (
    get_current_user,
    get_workbook_service,
    get_workbook_supplement_service,
)
from app.interfaces.http.idempotency import require_idempotency_key
from app.interfaces.http.workbook_schemas import (
    PaperCandidatePageResponse,
    PaperCandidateRequest,
    PaperPreviewRequest,
    PaperPreviewResponse,
    WorkbookCreatedResponse,
    WorkbookCreateRequest,
    WorkbookSupplementResponse,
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
    command = _command(payload)
    if payload.question_ids is not None:
        view = await service.preview_selection(
            user_id=user.id,
            command=command,
            question_ids=tuple(payload.question_ids),
        )
    else:
        view = await service.preview(user_id=user.id, command=command)
    return PaperPreviewResponse.from_view(view)


@router.post("/candidates", response_model=PaperCandidatePageResponse)
async def list_workbook_candidates(
    payload: PaperCandidateRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[WorkbookService, Depends(get_workbook_service)],
) -> PaperCandidatePageResponse:
    page = await service.list_candidates(
        user_id=user.id,
        command=_command(payload),
        exclude_question_ids=tuple(payload.question_ids),
        filters=PaperCandidateFilter(
            knowledge_point_id=payload.knowledge_point_id,
            difficulty=payload.difficulty,
            question_type=payload.type,
            keyword=payload.keyword,
            page=payload.page,
            size=payload.size,
        ),
    )
    return PaperCandidatePageResponse.from_view(page)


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


@router.post(
    "/{exercise_id}/supplement",
    response_model=WorkbookSupplementResponse,
    status_code=202,
)
async def supplement_workbook(
    exercise_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[
        WorkbookSupplementService, Depends(get_workbook_supplement_service)
    ],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> WorkbookSupplementResponse:
    key = require_idempotency_key(idempotency_key)
    view = await service.supplement(
        user_id=user.id,
        exercise_id=exercise_id,
        idempotency_key=key,
    )
    return WorkbookSupplementResponse.from_view(view)
