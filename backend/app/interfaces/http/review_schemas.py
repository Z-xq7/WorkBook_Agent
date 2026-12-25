"""管理员题目审核 HTTP 请求与响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.application.review_ports import (
    ReviewPointView,
    ReviewQueueItemView,
    ReviewQueuePage,
    ReviewSubjectView,
)
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import (
    ChoiceOption,
    QuestionAnswer,
    QuestionStatus,
    QuestionType,
    QuestionVisibility,
)
from app.domain.review import ReviewAction


class ReviewQueueResponse(BaseModel):
    items: list[ReviewItemResponse]
    total: int
    page: int
    size: int
    counts: dict[str, int]

    @classmethod
    def from_page(cls, page: ReviewQueuePage) -> ReviewQueueResponse:
        return cls(
            items=[ReviewItemResponse.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            size=page.size,
            counts={
                "pending": page.counts.pending,
                "revision": page.counts.revision,
            },
        )


class ReviewSubjectResponse(BaseModel):
    id: UUID
    code: str
    name: str

    @classmethod
    def from_view(cls, value: ReviewSubjectView) -> ReviewSubjectResponse:
        return cls(id=value.id, code=value.code, name=value.name)


class ReviewPointResponse(BaseModel):
    id: UUID
    code: str
    name: str
    is_primary: bool

    @classmethod
    def from_view(cls, value: ReviewPointView) -> ReviewPointResponse:
        return cls(
            id=value.id,
            code=value.code,
            name=value.name,
            is_primary=value.is_primary,
        )


class ReviewItemResponse(BaseModel):
    id: UUID
    type: QuestionType
    stem: str
    options: list[ChoiceOption]
    answer: QuestionAnswer
    analysis: str
    error_cause_hint: str
    difficulty: Difficulty
    bloom_level: BloomLevel
    self_assessed_difficulty: Difficulty
    subject: ReviewSubjectResponse
    knowledge_points: list[ReviewPointResponse]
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

    @classmethod
    def from_view(cls, value: ReviewQueueItemView) -> ReviewItemResponse:
        return cls(
            id=value.id,
            type=value.type,
            stem=value.stem,
            options=list(value.options),
            answer=value.answer,
            analysis=value.analysis,
            error_cause_hint=value.error_cause_hint,
            difficulty=value.difficulty,
            bloom_level=value.bloom_level,
            self_assessed_difficulty=value.self_assessed_difficulty,
            subject=ReviewSubjectResponse.from_view(value.subject),
            knowledge_points=[
                ReviewPointResponse.from_view(point)
                for point in value.knowledge_points
            ],
            status=value.status,
            visibility=value.visibility,
            version=value.version,
            owner_id=value.owner_id,
            quality_score=value.quality_score,
            quality_detail=value.quality_detail,
            source_model=value.source_model,
            previous_status=value.previous_status,
            previous_visibility=value.previous_visibility,
            feedback_count=value.feedback_count,
            created_at=value.created_at,
            updated_at=value.updated_at,
        )


class StrictSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReviewResolveRequest(StrictSchema):
    version: int = Field(ge=1)
    action: ReviewAction
    patch: dict[str, object] | None = None
    reason: str | None = Field(default=None, max_length=500)


class ReviewResultResponse(BaseModel):
    id: UUID
    status: QuestionStatus
    visibility: QuestionVisibility
    version: int
    updated_at: datetime


class SuspendRequest(StrictSchema):
    version: int = Field(ge=1)
    reason: str | None = Field(default=None, max_length=500)


class BatchReviewItemRequest(BaseModel):
    id: UUID
    version: int = Field(ge=1)


class BatchReviewRequest(StrictSchema):
    action: Literal["publish", "reject"]
    items: list[BatchReviewItemRequest] = Field(min_length=1, max_length=100)
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("items")
    @classmethod
    def unique_items(
        cls,
        values: list[BatchReviewItemRequest],
    ) -> list[BatchReviewItemRequest]:
        if len({item.id for item in values}) != len(values):
            raise ValueError("批量审核题目不能重复")
        return values


class BatchReviewIssueResponse(BaseModel):
    id: UUID
    code: str
    current_version: int | None = None


class BatchReviewResponse(BaseModel):
    resolved: list[ReviewResultResponse]
    conflicts: list[BatchReviewIssueResponse]
    unavailable: list[BatchReviewIssueResponse]
