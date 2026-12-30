"""题库质量统计的应用层契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from app.domain.knowledge import Difficulty
from app.domain.question_stats import DEFAULT_TREND_WINDOW_DAYS
from app.domain.questions import (
    QuestionSource,
    QuestionStatus,
    QuestionType,
    QuestionVisibility,
)


class QuestionStatsSubjectNotFound(Exception):
    code = "SUBJECT_NOT_FOUND"

    def __init__(self, message: str = "课程不存在") -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True, slots=True)
class QuestionStatsSubjectView:
    id: UUID
    code: str
    name: str
    is_active: bool


@dataclass(frozen=True, slots=True)
class QuestionStatsOverview:
    pool_total: int
    pending_public: int
    revision_backlog: int
    pending_feedback: int


@dataclass(frozen=True, slots=True)
class QuestionStatusCountView:
    status: QuestionStatus
    label: str
    count: int


@dataclass(frozen=True, slots=True)
class QuestionDifficultyCountView:
    difficulty: Difficulty
    label: str
    count: int


@dataclass(frozen=True, slots=True)
class QuestionSourceCountView:
    source: QuestionSource
    label: str
    count: int


@dataclass(frozen=True, slots=True)
class KnowledgePointCountView:
    id: UUID
    code: str
    name: str
    chapter_id: UUID
    chapter_name: str
    is_active: bool
    count: int


@dataclass(frozen=True, slots=True)
class FeedbackHotQuestionView:
    question_id: UUID
    stem_preview: str
    type: QuestionType
    type_label: str
    status: QuestionStatus
    status_label: str
    visibility: QuestionVisibility
    feedback_count: int
    pending_feedback_count: int
    top_feedback_type: str | None
    top_feedback_type_label: str | None
    latest_feedback_at: datetime


@dataclass(frozen=True, slots=True)
class QuestionStatsTrendPoint:
    date: date
    new_questions: int
    review_passed: int
    review_rejected: int
    new_feedback: int
    resolved_feedback: int


@dataclass(frozen=True, slots=True)
class QuestionStatsTrend:
    days: int
    points: tuple[QuestionStatsTrendPoint, ...]


@dataclass(frozen=True, slots=True)
class GenerationGateCountView:
    gate: str
    label: str
    count: int


@dataclass(frozen=True, slots=True)
class QuestionStatsView:
    subject: QuestionStatsSubjectView
    overview: QuestionStatsOverview
    status_distribution: tuple[QuestionStatusCountView, ...]
    difficulty_distribution: tuple[QuestionDifficultyCountView, ...]
    source_distribution: tuple[QuestionSourceCountView, ...]
    knowledge_points: tuple[KnowledgePointCountView, ...]
    feedback_top: tuple[FeedbackHotQuestionView, ...]
    trend: QuestionStatsTrend
    generation_gates: tuple[GenerationGateCountView, ...]


class QuestionStatsStore(Protocol):
    async def stats_for_subject(
        self,
        subject_id: UUID,
        *,
        days: int = DEFAULT_TREND_WINDOW_DAYS,
    ) -> QuestionStatsView: ...
