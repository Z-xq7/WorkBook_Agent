"""管理员题库质量统计接口。"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.application.question_stats_service import QuestionStatsService
from app.domain.accounts import User
from app.interfaces.http.dependencies import (
    get_question_stats_service,
    require_admin,
)
from app.interfaces.http.question_stats_schemas import QuestionStatsResponse

router = APIRouter(prefix="/admin", tags=["题库统计"])


@router.get("/question-stats", response_model=QuestionStatsResponse)
async def get_question_stats(
    _user: Annotated[User, Depends(require_admin)],
    service: Annotated[QuestionStatsService, Depends(get_question_stats_service)],
    subject_id: Annotated[UUID, Query(description="课程 ID")],
) -> QuestionStatsResponse:
    return QuestionStatsResponse.from_view(
        await service.get_stats(subject_id)
    )
