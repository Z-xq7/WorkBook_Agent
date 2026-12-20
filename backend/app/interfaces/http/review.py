"""管理员题目审核与复核接口。"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import ValidationError

from app.application.review_ports import (
    ReviewCommand,
    ReviewFilter,
    ReviewQueueKind,
    ReviewQueueQuery,
    ReviewSort,
)
from app.application.review_service import ReviewService
from app.domain.accounts import User
from app.domain.questions import QuestionType
from app.domain.review import (
    QuestionStateInvalid,
    ReviewAction,
    ReviewPatch,
    ReviewPatchInvalid,
)
from app.interfaces.http.dependencies import (
    get_review_service,
    require_admin,
)
from app.interfaces.http.review_schemas import (
    ReviewQueueResponse,
    ReviewResolveRequest,
    ReviewResultResponse,
)

router = APIRouter(prefix="/admin", tags=["题目审核"])
_INITIAL_ACTIONS = {
    ReviewAction.PUBLISH,
    ReviewAction.EDIT_PUBLISH,
    ReviewAction.REJECT,
}


@router.get("/review-queue", response_model=ReviewQueueResponse)
async def list_review_queue(
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[ReviewService, Depends(get_review_service)],
    queue: ReviewQueueKind = ReviewQueueKind.PENDING,
    subject_id: UUID | None = None,
    knowledge_point_id: UUID | None = None,
    question_type: QuestionType | None = None,
    model: str | None = Query(default=None, max_length=128),
    task_id: UUID | None = None,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    sort: ReviewSort = ReviewSort.QUALITY_DESC,
) -> ReviewQueueResponse:
    del user
    result = await service.list_queue(
        ReviewQueueQuery(
            queue=queue,
            filters=ReviewFilter(
                subject_id=subject_id,
                knowledge_point_id=knowledge_point_id,
                question_type=question_type,
                model=model,
                task_id=task_id,
            ),
            page=page,
            size=size,
            sort=sort,
        )
    )
    return ReviewQueueResponse.from_page(result)


@router.post(
    "/review/{question_id}/resolve",
    response_model=ReviewResultResponse,
)
async def resolve_question(
    question_id: UUID,
    payload: ReviewResolveRequest,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[ReviewService, Depends(get_review_service)],
) -> ReviewResultResponse:
    action = payload.action
    if action not in _INITIAL_ACTIONS:
        raise QuestionStateInvalid("当前接口只处理首次公共化动作")
    is_edit = action in {ReviewAction.EDIT_PUBLISH, ReviewAction.EDIT_RESTORE}
    if is_edit != (payload.patch is not None):
        raise ReviewPatchInvalid("编辑动作必须且只能携带题目补丁")
    patch: ReviewPatch | None = None
    if payload.patch is not None:
        try:
            patch = ReviewPatch.model_validate(payload.patch)
        except ValidationError as error:
            raise ReviewPatchInvalid("题目补丁字段无效") from error
    result = await service.resolve(
        ReviewCommand(
            question_id=question_id,
            actor_id=user.id,
            expected_version=payload.version,
            action=action,
            patch=patch,
            reason=payload.reason.strip() if payload.reason else None,
        )
    )
    return ReviewResultResponse(
        id=result.id,
        status=result.status,
        visibility=result.visibility,
        version=result.version,
        updated_at=result.updated_at,
    )
