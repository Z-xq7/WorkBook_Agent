"""当前用户的学情看板只读接口。"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.application.learning_report_service import LearningReportService
from app.domain.accounts import User
from app.domain.learning_report import ALLOWED_WINDOWS
from app.interfaces.http.dependencies import get_current_user, get_learning_report_service
from app.interfaces.http.errors import ApiError
from app.interfaces.http.learning_report_schemas import (
    LearningActivityResponse,
    LearningReportResponse,
)

router = APIRouter(prefix="/mastery", tags=["学情看板"])


@router.get("/report", response_model=LearningReportResponse)
async def learning_report(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[LearningReportService, Depends(get_learning_report_service)],
    days: Annotated[int, Query(description="统计时间范围（天），仅允许 7 或 30")] = 30,
    subject_id: Annotated[UUID | None, Query(description="课程 ID，可选")] = None,
) -> LearningReportResponse:
    if days not in ALLOWED_WINDOWS:
        raise ApiError(422, "VALIDATION_ERROR", "请求参数无效")
    view = await service.get_report(user.id, subject_id, days)
    return LearningReportResponse.from_view(view)


@router.get("/activity", response_model=LearningActivityResponse)
async def learning_activity(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[LearningReportService, Depends(get_learning_report_service)],
    subject_id: Annotated[UUID | None, Query(description="课程 ID，可选")] = None,
) -> LearningActivityResponse:
    view = await service.get_activity(user.id, subject_id)
    return LearningActivityResponse.from_view(view)
