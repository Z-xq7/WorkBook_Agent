"""用户自定义模型设置接口。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.application.model_settings_service import ModelSettingsService
from app.domain.accounts import User
from app.domain.model_settings import ModelScope
from app.interfaces.http.dependencies import (
    get_current_user,
    get_model_settings_service,
)
from app.interfaces.http.model_settings_schemas import ModelSettingUpdateRequest

router = APIRouter(prefix="/me/model-settings", tags=["模型设置"])


@router.get("")
async def get_model_settings(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ModelSettingsService, Depends(get_model_settings_service)],
) -> dict[str, object]:
    views = await service.list_views(user.id)
    return {
        "scopes": {
            scope.value: view.to_dict() for scope, view in views.items()
        }
    }


@router.put("/{scope}")
async def update_model_setting(
    scope: ModelScope,
    payload: ModelSettingUpdateRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ModelSettingsService, Depends(get_model_settings_service)],
) -> dict[str, object]:
    view = await service.update(
        user_id=user.id,
        scope=scope,
        enabled=payload.enabled,
        api_base=payload.api_base,
        model=payload.model,
        api_key=payload.api_key,
    )
    return view.to_dict()


@router.delete("/{scope}", status_code=204)
async def delete_model_setting(
    scope: ModelScope,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ModelSettingsService, Depends(get_model_settings_service)],
) -> Response:
    await service.delete(user.id, scope)
    return Response(status_code=204)


@router.post("/{scope}/test")
async def test_model_setting(
    scope: ModelScope,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ModelSettingsService, Depends(get_model_settings_service)],
) -> dict[str, object]:
    result = await service.test_connection(user.id, scope)
    return result.to_dict()
