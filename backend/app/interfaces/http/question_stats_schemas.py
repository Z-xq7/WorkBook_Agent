"""管理员题库质量统计 HTTP 响应模型。"""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel

from app.application.question_stats_ports import (
    FeedbackHotQuestionView,
    GenerationGateCountView,
    KnowledgePointCountView,
    QuestionDifficultyCountView,
    QuestionSourceCountView,
    QuestionStatsOverview,
    QuestionStatsSubjectView,
    QuestionStatsTrend,
    QuestionStatsTrendPoint,
    QuestionStatsView,
    QuestionStatusCountView,
)
from app.domain.knowledge import Difficulty
from app.domain.questions import (
    QuestionSource,
    QuestionStatus,
    QuestionType,
    QuestionVisibility,
)


class QuestionStatsSubjectResponse(BaseModel):
    id: UUID
    code: str
    name: str
    is_active: bool

    @classmethod
    def from_view(
        cls, value: QuestionStatsSubjectView
    ) -> QuestionStatsSubjectResponse:
        return cls(
            id=value.id,
            code=value.code,
            name=value.name,
            is_active=value.is_active,
        )


class QuestionStatsOverviewResponse(BaseModel):
    pool_total: int
    pending_public: int
    revision_backlog: int
    pending_feedback: int

    @classmethod
    def from_view(
        cls, value: QuestionStatsOverview
    ) -> QuestionStatsOverviewResponse:
        return cls(
            pool_total=value.pool_total,
            pending_public=value.pending_public,
            revision_backlog=value.revision_backlog,
            pending_feedback=value.pending_feedback,
        )


class QuestionStatusCountResponse(BaseModel):
    status: QuestionStatus
    label: str
    count: int

    @classmethod
    def from_view(
        cls, value: QuestionStatusCountView
    ) -> QuestionStatusCountResponse:
        return cls(status=value.status, label=value.label, count=value.count)


class QuestionDifficultyCountResponse(BaseModel):
    difficulty: Difficulty
    label: str
    count: int

    @classmethod
    def from_view(
        cls, value: QuestionDifficultyCountView
    ) -> QuestionDifficultyCountResponse:
        return cls(
            difficulty=value.difficulty,
            label=value.label,
            count=value.count,
        )


class QuestionSourceCountResponse(BaseModel):
    source: QuestionSource
    label: str
    count: int

    @classmethod
    def from_view(
        cls, value: QuestionSourceCountView
    ) -> QuestionSourceCountResponse:
        return cls(source=value.source, label=value.label, count=value.count)


class KnowledgePointCountResponse(BaseModel):
    id: UUID
    code: str
    name: str
    chapter_id: UUID
    chapter_name: str
    is_active: bool
    count: int

    @classmethod
    def from_view(
        cls, value: KnowledgePointCountView
    ) -> KnowledgePointCountResponse:
        return cls(
            id=value.id,
            code=value.code,
            name=value.name,
            chapter_id=value.chapter_id,
            chapter_name=value.chapter_name,
            is_active=value.is_active,
            count=value.count,
        )


class FeedbackHotQuestionResponse(BaseModel):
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

    @classmethod
    def from_view(
        cls, value: FeedbackHotQuestionView
    ) -> FeedbackHotQuestionResponse:
        return cls(
            question_id=value.question_id,
            stem_preview=value.stem_preview,
            type=value.type,
            type_label=value.type_label,
            status=value.status,
            status_label=value.status_label,
            visibility=value.visibility,
            feedback_count=value.feedback_count,
            pending_feedback_count=value.pending_feedback_count,
            top_feedback_type=value.top_feedback_type,
            top_feedback_type_label=value.top_feedback_type_label,
            latest_feedback_at=value.latest_feedback_at,
        )


class QuestionStatsTrendPointResponse(BaseModel):
    date: date
    new_questions: int
    review_passed: int
    review_rejected: int
    new_feedback: int
    resolved_feedback: int

    @classmethod
    def from_view(
        cls, value: QuestionStatsTrendPoint
    ) -> QuestionStatsTrendPointResponse:
        return cls(
            date=value.date,
            new_questions=value.new_questions,
            review_passed=value.review_passed,
            review_rejected=value.review_rejected,
            new_feedback=value.new_feedback,
            resolved_feedback=value.resolved_feedback,
        )


class QuestionStatsTrendResponse(BaseModel):
    days: int
    points: list[QuestionStatsTrendPointResponse]

    @classmethod
    def from_view(cls, value: QuestionStatsTrend) -> QuestionStatsTrendResponse:
        return cls(
            days=value.days,
            points=[
                QuestionStatsTrendPointResponse.from_view(point)
                for point in value.points
            ],
        )


class GenerationGateCountResponse(BaseModel):
    gate: str
    label: str
    count: int

    @classmethod
    def from_view(
        cls, value: GenerationGateCountView
    ) -> GenerationGateCountResponse:
        return cls(gate=value.gate, label=value.label, count=value.count)


class QuestionStatsResponse(BaseModel):
    subject: QuestionStatsSubjectResponse
    overview: QuestionStatsOverviewResponse
    status_distribution: list[QuestionStatusCountResponse]
    difficulty_distribution: list[QuestionDifficultyCountResponse]
    source_distribution: list[QuestionSourceCountResponse]
    knowledge_points: list[KnowledgePointCountResponse]
    feedback_top: list[FeedbackHotQuestionResponse]
    trend: QuestionStatsTrendResponse
    generation_gates: list[GenerationGateCountResponse]

    @classmethod
    def from_view(cls, value: QuestionStatsView) -> QuestionStatsResponse:
        return cls(
            subject=QuestionStatsSubjectResponse.from_view(value.subject),
            overview=QuestionStatsOverviewResponse.from_view(value.overview),
            status_distribution=[
                QuestionStatusCountResponse.from_view(item)
                for item in value.status_distribution
            ],
            difficulty_distribution=[
                QuestionDifficultyCountResponse.from_view(item)
                for item in value.difficulty_distribution
            ],
            source_distribution=[
                QuestionSourceCountResponse.from_view(item)
                for item in value.source_distribution
            ],
            knowledge_points=[
                KnowledgePointCountResponse.from_view(item)
                for item in value.knowledge_points
            ],
            feedback_top=[
                FeedbackHotQuestionResponse.from_view(item)
                for item in value.feedback_top
            ],
            trend=QuestionStatsTrendResponse.from_view(value.trend),
            generation_gates=[
                GenerationGateCountResponse.from_view(item)
                for item in value.generation_gates
            ],
        )
