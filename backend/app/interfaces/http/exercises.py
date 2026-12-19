"""只读练习详情 HTTP 接口。"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.application.exercise_query import ExerciseQueryService
from app.domain.accounts import User
from app.interfaces.http.dependencies import (
    get_current_user,
    get_exercise_query_service,
)
from app.interfaces.http.exercise_schemas import ExerciseDetailResponse

router = APIRouter(prefix="/exercises", tags=["练习"])


@router.get("/{exercise_id}", response_model=ExerciseDetailResponse)
async def get_exercise(
    exercise_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ExerciseQueryService, Depends(get_exercise_query_service)],
) -> ExerciseDetailResponse:
    value = await service.get(exercise_id, user.id)
    return ExerciseDetailResponse.from_view(value)
