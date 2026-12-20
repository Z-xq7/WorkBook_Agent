"""错题本与今日复习接口。"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, ConfigDict, Field

from app.domain.accounts import User
from app.domain.grading import SubmittedAnswer
from app.infrastructure.wrong_review_store import WrongReviewStore
from app.interfaces.http.dependencies import get_current_user, get_wrong_review_store
from app.interfaces.http.errors import ApiError
from app.interfaces.http.exercise_schemas import SubmittedAnswerModel

router = APIRouter(tags=["错题与复习"])
KEY = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


class FavoriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    favorite: bool


class FinishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: SubmittedAnswerModel
    duration_ms: int | None = Field(default=None, ge=0)


@router.get("/wrong-questions")
async def wrong_questions(
    user: Annotated[User, Depends(get_current_user)],
    store: Annotated[WrongReviewStore, Depends(get_wrong_review_store)],
    knowledge_point_id: UUID | None = None,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> dict[str, object]:
    return await store.list_wrong(user.id, page, size, knowledge_point_id)


@router.put("/wrong-questions/{wrong_id}/favorite")
async def favorite(
    wrong_id: UUID,
    payload: FavoriteRequest,
    user: Annotated[User, Depends(get_current_user)],
    store: Annotated[WrongReviewStore, Depends(get_wrong_review_store)],
) -> dict[str, object]:
    try:
        return await store.set_favorite(wrong_id, user.id, payload.favorite)
    except LookupError as error:
        raise ApiError(404, "WRONG_QUESTION_NOT_FOUND", "错题不存在") from error


@router.put("/wrong-questions/{wrong_id}/remove")
async def remove(
    wrong_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    store: Annotated[WrongReviewStore, Depends(get_wrong_review_store)],
) -> dict[str, object]:
    try:
        return await store.remove(wrong_id, user.id)
    except LookupError as error:
        raise ApiError(404, "WRONG_QUESTION_NOT_FOUND", "错题不存在") from error


@router.get("/review/today")
async def today(
    user: Annotated[User, Depends(get_current_user)],
    store: Annotated[WrongReviewStore, Depends(get_wrong_review_store)],
) -> dict[str, object]:
    return await store.today(user.id, datetime.now(UTC).date())


@router.post("/review/{plan_id}/finish")
async def finish(
    plan_id: UUID,
    payload: FinishRequest,
    user: Annotated[User, Depends(get_current_user)],
    store: Annotated[WrongReviewStore, Depends(get_wrong_review_store)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, object]:
    if idempotency_key is None:
        raise ApiError(400, "IDEMPOTENCY_KEY_REQUIRED", "请求必须提供 Idempotency-Key")
    if not KEY.fullmatch(idempotency_key):
        raise ApiError(400, "IDEMPOTENCY_KEY_INVALID", "Idempotency-Key 格式无效")
    submitted = SubmittedAnswer(
        keys=tuple(payload.answer.keys),
        judge_value=payload.answer.judge_value,
        blanks=tuple(payload.answer.blanks),
        text=payload.answer.text,
    )
    digest = hashlib.sha256(
        json.dumps(
            {
                "plan": str(plan_id),
                "keys": sorted(submitted.keys),
                "judge": submitted.judge_value,
                "blanks": list(submitted.blanks),
                "text": submitted.text,
            },
            ensure_ascii=False,
            sort_keys=True,
        ).encode()
    ).hexdigest()
    try:
        return await store.finish_review(
            plan_id=plan_id,
            user_id=user.id,
            submitted=submitted,
            duration_ms=payload.duration_ms,
            idempotency_key=idempotency_key,
            request_hash=digest,
            today=datetime.now(UTC).date(),
        )
    except LookupError as error:
        raise ApiError(404, "REVIEW_PLAN_NOT_FOUND", "复习计划不存在") from error
