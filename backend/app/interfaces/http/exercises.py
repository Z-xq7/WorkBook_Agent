"""只读练习详情 HTTP 接口。"""

from __future__ import annotations

import re
from datetime import date as Date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query

from app.application.exercise_ports import (
    PracticeCheckCommand,
    SaveDraftCommand,
    SubmitAnswerCommand,
    SubmittedAnswerView,
)
from app.application.exercise_query import ExerciseQueryService
from app.domain.accounts import User
from app.interfaces.http.dependencies import (
    get_current_user,
    get_exercise_query_service,
)
from app.interfaces.http.errors import ApiError
from app.interfaces.http.exercise_schemas import (
    DraftRequest,
    DraftResponse,
    ExerciseDetailResponse,
    ExerciseModeRequest,
    ExerciseModeResponse,
    HistoryResponse,
    PracticeCheckRequest,
    PracticeCheckResponse,
    ReferenceRetryResponse,
    ResultResponse,
    SubmitRequest,
    SubmittedAnswerModel,
)

router = APIRouter(prefix="/exercises", tags=["练习"])
IDEMPOTENCY_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


def _answer(value: SubmittedAnswerModel) -> SubmittedAnswerView:
    return SubmittedAnswerView(
        keys=tuple(key.strip().upper() for key in value.keys if key.strip()),
        judge_value=value.judge_value,
        blanks=tuple(part.strip() for part in value.blanks),
        text=value.text.strip() if value.text else None,
    )


def _idempotency_key(value: str | None) -> str:
    if value is None:
        raise ApiError(400, "IDEMPOTENCY_KEY_REQUIRED", "请求必须提供 Idempotency-Key")
    if not IDEMPOTENCY_PATTERN.fullmatch(value):
        raise ApiError(400, "IDEMPOTENCY_KEY_INVALID", "Idempotency-Key 格式无效")
    return value


@router.get("", response_model=HistoryResponse)
async def list_exercises(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExerciseQueryService, Depends(get_exercise_query_service)],
    status: Literal["preparing", "ongoing", "submitted", "abandoned"] | None = None,
    date: Date | None = None,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> HistoryResponse:
    result = await service.history(
        user_id=user.id,
        status=status,
        page=page,
        size=size,
        day=date,
    )
    return HistoryResponse.from_page(result)


@router.get("/{exercise_id}", response_model=ExerciseDetailResponse)
async def get_exercise(
    exercise_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExerciseQueryService, Depends(get_exercise_query_service)],
) -> ExerciseDetailResponse:
    value = await service.get(exercise_id, user.id)
    return ExerciseDetailResponse.from_view(value)


@router.put("/{exercise_id}/mode", response_model=ExerciseModeResponse)
async def set_exercise_mode(
    exercise_id: UUID,
    payload: ExerciseModeRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExerciseQueryService, Depends(get_exercise_query_service)],
) -> ExerciseModeResponse:
    mode = await service.set_mode(exercise_id, user.id, payload.mode)
    return ExerciseModeResponse(exercise_id=exercise_id, mode=mode)


@router.post("/{exercise_id}/draft", response_model=DraftResponse)
async def save_draft(
    exercise_id: UUID,
    payload: DraftRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExerciseQueryService, Depends(get_exercise_query_service)],
) -> DraftResponse:
    saved_at = await service.save_draft(
        SaveDraftCommand(
            exercise_id=exercise_id,
            item_id=payload.item_id,
            user_id=user.id,
            answer=_answer(payload.answer),
            marked_for_review=payload.marked_for_review,
            duration_ms=payload.duration_ms,
        )
    )
    return DraftResponse(saved_at=saved_at)


@router.post(
    "/{exercise_id}/items/{item_id}/check",
    response_model=PracticeCheckResponse,
)
async def check_exercise_item(
    exercise_id: UUID,
    item_id: UUID,
    payload: PracticeCheckRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExerciseQueryService, Depends(get_exercise_query_service)],
) -> PracticeCheckResponse:
    value = await service.check_item(
        PracticeCheckCommand(
            exercise_id=exercise_id,
            item_id=item_id,
            user_id=user.id,
            answer=_answer(payload.answer),
            duration_ms=payload.duration_ms,
        )
    )
    return PracticeCheckResponse.from_check_view(value)


@router.post("/{exercise_id}/submit", response_model=ResultResponse)
async def submit_exercise(
    exercise_id: UUID,
    payload: SubmitRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExerciseQueryService, Depends(get_exercise_query_service)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ResultResponse:
    value = await service.submit(
        exercise_id=exercise_id,
        user_id=user.id,
        idempotency_key=_idempotency_key(idempotency_key),
        answers=tuple(
            SubmitAnswerCommand(
                item_id=item.item_id,
                answer=_answer(item.answer),
                duration_ms=item.duration_ms,
            )
            for item in payload.answers
        ),
    )
    return ResultResponse.from_view(value)


@router.post("/{exercise_id}/abandon", response_model=ExerciseDetailResponse)
async def abandon_exercise(
    exercise_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExerciseQueryService, Depends(get_exercise_query_service)],
) -> ExerciseDetailResponse:
    return ExerciseDetailResponse.from_view(await service.abandon(exercise_id, user.id))


@router.get("/{exercise_id}/result", response_model=ResultResponse)
async def exercise_result(
    exercise_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExerciseQueryService, Depends(get_exercise_query_service)],
) -> ResultResponse:
    return ResultResponse.from_view(await service.result(exercise_id, user.id))


@router.post(
    "/{exercise_id}/reference-grades/retry",
    response_model=ReferenceRetryResponse,
)
async def retry_reference_grades(
    exercise_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExerciseQueryService, Depends(get_exercise_query_service)],
) -> ReferenceRetryResponse:
    retried, pending, failed = await service.retry_reference_grades(exercise_id, user.id)
    return ReferenceRetryResponse(
        retried=retried,
        reference_pending=pending,
        reference_failed=failed,
    )
