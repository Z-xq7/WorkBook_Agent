"""题目反馈用例编排。"""

from __future__ import annotations

from uuid import UUID

from app.application.question_feedback_ports import (
    AdminQuestionFeedbackView,
    FeedbackCreateCommand,
    FeedbackResolveCommand,
    FeedbackResolveResult,
    FeedbackSubmitView,
    MarkReadResult,
    MyFeedbackPage,
    QuestionFeedbackStore,
)


class QuestionFeedbackService:
    def __init__(
        self, *, store: QuestionFeedbackStore, suspend_threshold: int
    ) -> None:
        self._store = store
        self._suspend_threshold = suspend_threshold

    async def submit(
        self, command: FeedbackCreateCommand
    ) -> FeedbackSubmitView:
        return await self._store.submit(
            command, threshold=self._suspend_threshold
        )

    async def list_mine(
        self,
        *,
        user_id: UUID,
        unread_only: bool,
        question_id: UUID | None,
        exercise_id: UUID | None,
        page: int,
        size: int,
    ) -> MyFeedbackPage:
        return await self._store.list_mine(
            user_id=user_id,
            unread_only=unread_only,
            question_id=question_id,
            exercise_id=exercise_id,
            page=page,
            size=size,
        )

    async def mark_read(
        self, *, user_id: UUID, feedback_id: UUID
    ) -> MarkReadResult:
        return await self._store.mark_read(
            user_id=user_id, feedback_id=feedback_id
        )

    async def mark_all_read(self, *, user_id: UUID) -> int:
        return await self._store.mark_all_read(user_id=user_id)

    async def list_for_question(
        self, *, question_id: UUID
    ) -> AdminQuestionFeedbackView:
        return await self._store.list_for_question(question_id=question_id)

    async def resolve(
        self, command: FeedbackResolveCommand
    ) -> FeedbackResolveResult:
        return await self._store.resolve(command)
