"""题目反馈的应用端口数据契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.question_feedback import FeedbackAdminAction
from app.domain.review import ReviewPatch


@dataclass(frozen=True, slots=True)
class FeedbackCreateCommand:
    question_id: UUID
    user_id: UUID
    exercise_id: UUID
    feedback_type: str
    description: str | None


@dataclass(frozen=True, slots=True)
class FeedbackSubmitView:
    id: UUID
    question_id: UUID
    exercise_id: UUID | None
    feedback_type: str
    feedback_type_label: str
    description: str | None
    status: str
    status_label: str
    already_submitted: bool
    auto_suspended: bool
    created_at: datetime


@dataclass(frozen=True, slots=True)
class MyFeedbackItemView:
    id: UUID
    question_id: UUID
    question_stem_preview: str
    exercise_id: UUID | None
    feedback_type: str
    feedback_type_label: str
    description: str | None
    status: str
    status_label: str
    resolution_kind: str | None
    resolution_label: str | None
    resolution_note: str | None
    created_at: datetime
    resolved_at: datetime | None
    read_at: datetime | None
    unread: bool


@dataclass(frozen=True, slots=True)
class MyFeedbackPage:
    items: tuple[MyFeedbackItemView, ...]
    total: int
    page: int
    size: int
    unread_count: int


@dataclass(frozen=True, slots=True)
class MarkReadResult:
    id: UUID
    read_at: datetime


@dataclass(frozen=True, slots=True)
class AdminFeedbackItemView:
    id: UUID
    feedback_type: str
    feedback_type_label: str
    description: str | None
    status: str
    status_label: str
    resolution_kind: str | None
    resolution_label: str | None
    resolution_note: str | None
    student_id: UUID
    student_login: str
    resolved_by_login: str | None
    created_at: datetime
    resolved_at: datetime | None
    read_at: datetime | None


@dataclass(frozen=True, slots=True)
class FeedbackTypeSummary:
    feedback_type: str
    feedback_type_label: str
    pending: int
    adopted: int
    rejected: int


@dataclass(frozen=True, slots=True)
class AdminFeedbackSummary:
    pending: int
    adopted: int
    rejected: int
    by_type: tuple[FeedbackTypeSummary, ...]


@dataclass(frozen=True, slots=True)
class AdminQuestionFeedbackView:
    question_id: UUID
    items: tuple[AdminFeedbackItemView, ...]
    summary: AdminFeedbackSummary


@dataclass(frozen=True, slots=True)
class KnowledgePointSelection:
    primary_knowledge_point_id: UUID
    knowledge_point_ids: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class FeedbackResolveCommand:
    feedback_id: UUID
    actor_id: UUID
    action: FeedbackAdminAction
    version: int | None
    patch: ReviewPatch | None
    knowledge_patch: KnowledgePointSelection | None
    note: str | None


@dataclass(frozen=True, slots=True)
class FeedbackResolveResult:
    id: UUID
    question_id: UUID
    status: str
    status_label: str
    resolution_kind: str | None
    resolution_label: str | None
    resolution_note: str | None
    resolved_at: datetime
    question_version: int
    question_status: str
    question_visibility: str
    pending_count: int


class QuestionFeedbackStore(Protocol):
    async def submit(
        self, command: FeedbackCreateCommand, *, threshold: int
    ) -> FeedbackSubmitView: ...

    async def list_mine(
        self,
        *,
        user_id: UUID,
        unread_only: bool,
        question_id: UUID | None,
        exercise_id: UUID | None,
        page: int,
        size: int,
    ) -> MyFeedbackPage: ...

    async def mark_read(
        self, *, user_id: UUID, feedback_id: UUID
    ) -> MarkReadResult: ...

    async def mark_all_read(self, *, user_id: UUID) -> int: ...

    async def list_for_question(
        self, *, question_id: UUID
    ) -> AdminQuestionFeedbackView: ...

    async def resolve(
        self, command: FeedbackResolveCommand
    ) -> FeedbackResolveResult: ...
