"""题目审核队列查询契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import (
    ChoiceOption,
    QuestionAnswer,
    QuestionStatus,
    QuestionType,
    QuestionVisibility,
)
from app.domain.review import ReviewAction, ReviewPatch


class ReviewQueueKind(StrEnum):
    PENDING = "pending"
    REVISION = "revision"


class ReviewSort(StrEnum):
    QUALITY_DESC = "quality_desc"
    OLDEST = "oldest"
    NEWEST = "newest"


@dataclass(frozen=True, slots=True)
class ReviewFilter:
    subject_id: UUID | None = None
    knowledge_point_id: UUID | None = None
    question_type: QuestionType | None = None
    model: str | None = None
    task_id: UUID | None = None
    # 指定题目直达：提供时忽略队列状态与其余筛选，按题目 ID 精确返回。
    question_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class ReviewQueueQuery:
    queue: ReviewQueueKind
    filters: ReviewFilter
    page: int
    size: int
    sort: ReviewSort


@dataclass(frozen=True, slots=True)
class ReviewSubjectView:
    id: UUID
    code: str
    name: str


@dataclass(frozen=True, slots=True)
class ReviewPointView:
    id: UUID
    code: str
    name: str
    is_primary: bool


@dataclass(frozen=True, slots=True)
class ReviewQueueItemView:
    id: UUID
    type: QuestionType
    stem: str
    options: tuple[ChoiceOption, ...]
    answer: QuestionAnswer
    analysis: str
    error_cause_hint: str
    difficulty: Difficulty
    bloom_level: BloomLevel
    self_assessed_difficulty: Difficulty
    subject: ReviewSubjectView
    knowledge_points: tuple[ReviewPointView, ...]
    status: QuestionStatus
    visibility: QuestionVisibility
    version: int
    owner_id: UUID
    quality_score: float | None
    quality_detail: dict[str, object] | None
    source_model: str | None
    previous_status: str | None
    previous_visibility: str | None
    feedback_count: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class ReviewQueueCounts:
    pending: int
    revision: int


@dataclass(frozen=True, slots=True)
class ReviewQueuePage:
    items: tuple[ReviewQueueItemView, ...]
    total: int
    page: int
    size: int
    counts: ReviewQueueCounts


class QuestionNotFound(Exception):
    code = "QUESTION_NOT_FOUND"


@dataclass(frozen=True, slots=True)
class ReviewCommand:
    question_id: UUID
    actor_id: UUID
    expected_version: int
    action: ReviewAction
    patch: ReviewPatch | None
    reason: str | None


@dataclass(frozen=True, slots=True)
class ReviewResult:
    id: UUID
    status: QuestionStatus
    visibility: QuestionVisibility
    version: int
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class SuspendCommand:
    question_id: UUID
    actor_id: UUID
    expected_version: int
    reason: str | None


@dataclass(frozen=True, slots=True)
class BatchReviewItemCommand:
    id: UUID
    version: int


@dataclass(frozen=True, slots=True)
class BatchReviewIssue:
    id: UUID
    code: str
    current_version: int | None = None


@dataclass(frozen=True, slots=True)
class BatchReviewReceipt:
    resolved: tuple[ReviewResult, ...]
    conflicts: tuple[BatchReviewIssue, ...]
    unavailable: tuple[BatchReviewIssue, ...]


class ReviewStore(Protocol):
    async def list_queue(self, query: ReviewQueueQuery) -> ReviewQueuePage: ...

    async def resolve(self, command: ReviewCommand) -> ReviewResult: ...

    async def suspend(self, command: SuspendCommand) -> ReviewResult: ...

    async def resolve_batch(
        self,
        *,
        action: ReviewAction,
        items: tuple[BatchReviewItemCommand, ...],
        actor_id: UUID,
        reason: str | None,
    ) -> BatchReviewReceipt: ...
