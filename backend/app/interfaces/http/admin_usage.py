"""管理端用量与运行参数只读接口。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.application.usage_service import AdminUsageService
from app.domain.accounts import User
from app.domain.usage import DEFAULT_USAGE_WINDOW_DAYS, USAGE_WINDOWS
from app.interfaces.http.admin_usage_schemas import AdminUsageResponse
from app.interfaces.http.dependencies import get_admin_usage_service, require_admin
from app.interfaces.http.errors import ApiError

router = APIRouter(prefix="/admin", tags=["系统用量"])


@router.get("/usage", response_model=AdminUsageResponse)
async def get_usage(
    _user: Annotated[User, Depends(require_admin)],
    service: Annotated[AdminUsageService, Depends(get_admin_usage_service)],
    days: Annotated[int, Query(description="统计窗口天数，仅允许 30 或 90")] = (
        DEFAULT_USAGE_WINDOW_DAYS
    ),
) -> AdminUsageResponse:
    if days not in USAGE_WINDOWS:
        raise ApiError(422, "VALIDATION_ERROR", "请求参数无效")
    return AdminUsageResponse.from_view(await service.get_usage(days))
