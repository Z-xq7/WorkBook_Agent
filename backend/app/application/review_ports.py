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


class ReviewStore(Protocol):
    async def list_queue(self, query: ReviewQueueQuery) -> ReviewQueuePage: ...
