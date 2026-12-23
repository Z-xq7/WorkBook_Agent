"""薄弱点推荐查询与一键生成接口。"""

from __future__ import annotations

import re
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query

from app.application.recommendation_ports import CreateRecommendationTaskCommand
from app.application.recommendation_service import RecommendationService
from app.domain.accounts import User
from app.interfaces.http.dependencies import (
    get_current_user,
    get_recommendation_service,
)
from app.interfaces.http.errors import ApiError
from app.interfaces.http.generation_schemas import GenerationTaskCreatedResponse
from app.interfaces.http.recommendation_schemas import (
    RecommendationOverviewResponse,
    RecommendationStartRequest,
)

router = APIRouter(prefix="/recommendations", tags=["薄弱点推荐"])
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


@router.get("", response_model=RecommendationOverviewResponse)
async def get_recommendations(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[RecommendationService, Depends(get_recommendation_service)],
    subject_id: Annotated[UUID | None, Query()] = None,
) -> RecommendationOverviewResponse:
    overview = await service.overview(user_id=user.id, subject_id=subject_id)
    return RecommendationOverviewResponse.from_overview(overview)


@router.post(
    "/{kp_id}/start",
    response_model=GenerationTaskCreatedResponse,
    status_code=202,
)
async def start_recommendation(
    kp_id: UUID,
    payload: RecommendationStartRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[RecommendationService, Depends(get_recommendation_service)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> GenerationTaskCreatedResponse:
    key = _require_idempotency_key(idempotency_key)
    created = await service.start(
        user_id=user.id,
        idempotency_key=key,
        command=CreateRecommendationTaskCommand(kp_id=kp_id, path=payload.path),
    )
    return GenerationTaskCreatedResponse(
        task_id=created.task_id,
        exercise_id=created.exercise_id,
        status=created.status,
        queued=created.queued,
        queue_position=created.queue_position,
    )
