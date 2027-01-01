"""当前用户的今日学习计划只读接口。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.application.today_plan_service import TodayPlanService
from app.domain.accounts import User
from app.interfaces.http.dependencies import get_current_user, get_today_plan_service
from app.interfaces.http.today_plan_schemas import TodayPlanResponse

router = APIRouter(prefix="/me", tags=["今日计划"])


@router.get("/today-plan", response_model=TodayPlanResponse)
async def today_plan(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[TodayPlanService, Depends(get_today_plan_service)],
) -> TodayPlanResponse:
    view = await service.get_plan(user.id)
    return TodayPlanResponse.from_view(view)
