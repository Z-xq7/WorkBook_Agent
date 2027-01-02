"""用户自定义模型配置与用途分配接口。"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.application.model_settings_service import ModelSettingsService
from app.domain.accounts import User
from app.domain.model_settings import ModelScope
from app.interfaces.http.dependencies import (
    get_current_user,
    get_model_settings_service,
)
from app.interfaces.http.model_settings_schemas import (
    ModelAssignmentUpdateRequest,
    ModelConfigCreateRequest,
    ModelConfigUpdateRequest,
)

router = APIRouter(prefix="/me", tags=["模型设置"])


@router.get("/models")
async def get_model_settings(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ModelSettingsService, Depends(get_model_settings_service)],
) -> dict[str, object]:
    view = await service.get_settings(user.id)
    return view.to_dict()


@router.post("/models", status_code=201)
async def create_model_config(
    payload: ModelConfigCreateRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ModelSettingsService, Depends(get_model_settings_service)],
) -> dict[str, object]:
    view = await service.create_model(
        user_id=user.id,
        name=payload.name,
        api_base=payload.api_base,
        model=payload.model,
        api_key=payload.api_key,
    )
    return view.to_dict()


@router.put("/models/{model_id}")
async def update_model_config(
    model_id: UUID,
    payload: ModelConfigUpdateRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ModelSettingsService, Depends(get_model_settings_service)],
) -> dict[str, object]:
    view = await service.update_model(
        user_id=user.id,
        model_id=model_id,
        name=payload.name,
        api_base=payload.api_base,
        model=payload.model,
        api_key=payload.api_key,
    )
    return view.to_dict()


@router.delete("/models/{model_id}", status_code=204)
async def delete_model_config(
    model_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ModelSettingsService, Depends(get_model_settings_service)],
) -> Response:
    await service.delete_model(user.id, model_id)
    return Response(status_code=204)


@router.post("/models/{model_id}/test")
async def test_model_config(
    model_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ModelSettingsService, Depends(get_model_settings_service)],
) -> dict[str, object]:
    result = await service.test_connection(user.id, model_id)
    return result.to_dict()


@router.put("/model-assignments/{scope}")
async def update_model_assignment(
    scope: ModelScope,
    payload: ModelAssignmentUpdateRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[ModelSettingsService, Depends(get_model_settings_service)],
) -> dict[str, object]:
    view = await service.set_assignment(
        user_id=user.id,
        scope=scope,
        model_id=payload.model_id,
    )
    return view.to_dict()
