"""当前用户的分层掌握度只读接口。"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.domain.accounts import User
from app.infrastructure.mastery_store import SqlAlchemyMasteryStore
from app.interfaces.http.dependencies import get_current_user, get_mastery_store
from app.interfaces.http.errors import ApiError

router = APIRouter(prefix="/mastery", tags=["掌握度"])


@router.get("")
async def mastery_overview(
    user: Annotated[User, Depends(get_current_user)],
    store: Annotated[SqlAlchemyMasteryStore, Depends(get_mastery_store)],
) -> dict[str, object]:
    return await store.overview(user.id)


@router.get("/{knowledge_point_id}/history")
async def mastery_history(
    knowledge_point_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    store: Annotated[SqlAlchemyMasteryStore, Depends(get_mastery_store)],
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> dict[str, object]:
    try:
        return await store.history(user.id, knowledge_point_id, page, size)
    except ValueError as error:
        raise ApiError(404, "KNOWLEDGE_POINT_NOT_FOUND", "知识点不存在") from error
