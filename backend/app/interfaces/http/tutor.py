"""题内三级提示与追问接口。"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.application.question_tutor_service import QuestionTutorService
from app.domain.accounts import User
from app.interfaces.http.dependencies import (
    get_current_user,
    get_question_tutor_service,
)
from app.interfaces.http.tutor_schemas import (
    TutorAskRequest,
    TutorAskResponse,
    TutorHintRequest,
    TutorHintResponse,
    TutorStateResponse,
)

router = APIRouter(tags=["题内提示与追问"])


@router.get(
    "/exercises/{exercise_id}/tutor",
    response_model=TutorStateResponse,
)
async def get_tutor_state(
    exercise_id: UUID,
    question_id: Annotated[UUID, Query()],
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[
        QuestionTutorService, Depends(get_question_tutor_service)
    ],
) -> TutorStateResponse:
    view = await service.get_state(
        user_id=user.id, exercise_id=exercise_id, question_id=question_id
    )
    return TutorStateResponse.from_view(view)


@router.post(
    "/questions/{question_id}/hint",
    response_model=TutorHintResponse,
)
async def request_tutor_hint(
    question_id: UUID,
    payload: TutorHintRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[
        QuestionTutorService, Depends(get_question_tutor_service)
    ],
) -> TutorHintResponse:
    view = await service.request_hint(
        user_id=user.id,
        exercise_id=payload.exercise_id,
        question_id=question_id,
        requested_level=payload.level,
    )
    return TutorHintResponse.from_view(view)


@router.post(
    "/questions/{question_id}/ask",
    response_model=TutorAskResponse,
)
async def ask_tutor(
    question_id: UUID,
    payload: TutorAskRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[
        QuestionTutorService, Depends(get_question_tutor_service)
    ],
) -> TutorAskResponse:
    view = await service.ask(
        user_id=user.id,
        exercise_id=payload.exercise_id,
        question_id=question_id,
        content=payload.content,
    )
    return TutorAskResponse.from_view(view)
