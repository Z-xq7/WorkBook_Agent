"""个人设置、数据导出与账号注销接口。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.application.user_settings_service import UserSettingsService
from app.domain.accounts import User
from app.interfaces.http.dependencies import (
    get_current_user,
    get_user_settings_service,
)
from app.interfaces.http.user_settings_schemas import (
    AccountDeletionRequest,
    PasswordChangeRequest,
    PreferencesUpdateRequest,
    ProfileUpdateRequest,
)

router = APIRouter(prefix="/me", tags=["个人设置"])


@router.get("/settings")
async def get_settings(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[UserSettingsService, Depends(get_user_settings_service)],
) -> dict[str, object]:
    return await service.get_settings(user)


@router.put("/profile")
async def update_profile(
    request: Request,
    payload: ProfileUpdateRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[UserSettingsService, Depends(get_user_settings_service)],
) -> dict[str, object]:
    return await service.update_profile(
        user,
        nickname=payload.nickname,
        gender=payload.gender,
        age=payload.age,
        email=payload.email,
        student_no=payload.student_no,
        trace_id=request.state.trace_id,
    )


@router.put("/preferences")
async def update_preferences(
    request: Request,
    payload: PreferencesUpdateRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[UserSettingsService, Depends(get_user_settings_service)],
) -> dict[str, object]:
    return await service.update_preferences(
        user,
        payload.model_dump(),
        request.state.trace_id,
    )


@router.post("/password", status_code=204)
async def change_password(
    request: Request,
    payload: PasswordChangeRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[UserSettingsService, Depends(get_user_settings_service)],
) -> Response:
    await service.change_password(
        user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        trace_id=request.state.trace_id,
    )
    return Response(status_code=204)


@router.get("/export")
async def export_user_data(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[UserSettingsService, Depends(get_user_settings_service)],
) -> Response:
    filename, content = await service.export_data(user, request.state.trace_id)
    return Response(
        content=content,
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/deletion")
async def request_account_deletion(
    request: Request,
    payload: AccountDeletionRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[UserSettingsService, Depends(get_user_settings_service)],
) -> dict[str, object]:
    return await service.request_deletion(
        user, password=payload.password, trace_id=request.state.trace_id
    )


@router.post("/deletion/cancel")
async def cancel_account_deletion(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[UserSettingsService, Depends(get_user_settings_service)],
) -> dict[str, object]:
    return await service.cancel_deletion(user, request.state.trace_id)
