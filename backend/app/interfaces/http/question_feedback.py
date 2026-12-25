"""题目反馈学生端与管理员端接口。"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import ValidationError

from app.application.question_feedback_ports import (
    FeedbackCreateCommand,
    FeedbackResolveCommand,
    KnowledgePointSelection,
)
from app.application.question_feedback_service import QuestionFeedbackService
from app.domain.accounts import User
from app.domain.question_feedback import FeedbackAdminAction
from app.domain.review import ReviewPatch, ReviewPatchInvalid
from app.interfaces.http.dependencies import (
    get_current_user,
    get_question_feedback_service,
    require_admin,
)
from app.interfaces.http.question_feedback_schemas import (
    AdminQuestionFeedbackResponse,
    FeedbackCreateRequest,
    FeedbackResolveRequest,
    FeedbackResolveResponse,
    FeedbackSubmitResponse,
    MarkAllReadResponse,
    MarkReadResponse,
    MyFeedbackListResponse,
)

router = APIRouter(tags=["题目反馈"])


@router.post(
    "/questions/{question_id}/feedback",
    response_model=FeedbackSubmitResponse,
    status_code=201,
)
async def create_question_feedback(
    question_id: UUID,
    payload: FeedbackCreateRequest,
    response: Response,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[
        QuestionFeedbackService, Depends(get_question_feedback_service)
    ],
) -> FeedbackSubmitResponse:
    result = await service.submit(
        FeedbackCreateCommand(
            question_id=question_id,
            user_id=user.id,
            exercise_id=payload.exercise_id,
            feedback_type=payload.feedback_type.value,
            description=payload.description,
        )
    )
    if result.already_submitted:
        response.status_code = 200
    return FeedbackSubmitResponse.from_view(result)


@router.get("/me/feedbacks", response_model=MyFeedbackListResponse)
async def list_my_feedbacks(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[
        QuestionFeedbackService, Depends(get_question_feedback_service)
    ],
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=50)] = 10,
    unread_only: bool = False,
    question_id: UUID | None = None,
    exercise_id: UUID | None = None,
) -> MyFeedbackListResponse:
    result = await service.list_mine(
        user_id=user.id,
        unread_only=unread_only,
        question_id=question_id,
        exercise_id=exercise_id,
        page=page,
        size=size,
    )
    return MyFeedbackListResponse.from_page(result)


@router.post("/me/feedbacks/read-all", response_model=MarkAllReadResponse)
async def mark_all_feedbacks_read(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[
        QuestionFeedbackService, Depends(get_question_feedback_service)
    ],
) -> MarkAllReadResponse:
    updated = await service.mark_all_read(user_id=user.id)
    return MarkAllReadResponse(updated=updated)


@router.post(
    "/me/feedbacks/{feedback_id}/read", response_model=MarkReadResponse
)
async def mark_feedback_read(
    feedback_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[
        QuestionFeedbackService, Depends(get_question_feedback_service)
    ],
) -> MarkReadResponse:
    result = await service.mark_read(
        user_id=user.id, feedback_id=feedback_id
    )
    return MarkReadResponse.from_view(result)


@router.get(
    "/admin/questions/{question_id}/feedbacks",
    response_model=AdminQuestionFeedbackResponse,
)
async def list_question_feedbacks(
    question_id: UUID,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[
        QuestionFeedbackService, Depends(get_question_feedback_service)
    ],
) -> AdminQuestionFeedbackResponse:
    del user
    result = await service.list_for_question(question_id=question_id)
    return AdminQuestionFeedbackResponse.from_view(result)


@router.post(
    "/admin/feedbacks/{feedback_id}/resolve",
    response_model=FeedbackResolveResponse,
)
async def resolve_question_feedback(
    feedback_id: UUID,
    payload: FeedbackResolveRequest,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[
        QuestionFeedbackService, Depends(get_question_feedback_service)
    ],
) -> FeedbackResolveResponse:
    action = FeedbackAdminAction(payload.action)
    patch: ReviewPatch | None = None
    if payload.patch is not None:
        try:
            patch = ReviewPatch.model_validate(payload.patch)
        except ValidationError as error:
            raise ReviewPatchInvalid("题目补丁字段无效") from error
    knowledge_patch: KnowledgePointSelection | None = None
    if payload.knowledge_patch is not None:
        knowledge_patch = KnowledgePointSelection(
            primary_knowledge_point_id=(
                payload.knowledge_patch.primary_knowledge_point_id
            ),
            knowledge_point_ids=tuple(
                payload.knowledge_patch.knowledge_point_ids
            ),
        )
    result = await service.resolve(
        FeedbackResolveCommand(
            feedback_id=feedback_id,
            actor_id=user.id,
            action=action,
            version=payload.version,
            patch=patch,
            knowledge_patch=knowledge_patch,
            note=payload.note,
        )
    )
    return FeedbackResolveResponse.from_view(result)
