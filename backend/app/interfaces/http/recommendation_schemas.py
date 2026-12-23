"""薄弱点推荐 HTTP 请求与响应模型。"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.application.recommendation_ports import RecommendationOverview
from app.domain.knowledge import BloomLevel
from app.domain.recommendation import (
    RecommendationItem,
    RecommendationPath,
    RecommendationPathOption,
)
from app.interfaces.http.generation_schemas import StrictSchema


class RecommendationStartRequest(StrictSchema):
    path: RecommendationPath


class RecommendationPathResponse(BaseModel):
    path: RecommendationPath
    applicable: bool
    recommended: bool
    reason: str
    scope_kp_id: UUID | None
    scope_kp_name: str | None
    bloom_level: BloomLevel | None
    count: int

    @classmethod
    def from_domain(
        cls,
        option: RecommendationPathOption,
    ) -> RecommendationPathResponse:
        return cls(
            path=option.path,
            applicable=option.applicable,
            recommended=option.recommended,
            reason=option.reason,
            scope_kp_id=option.scope_kp_id,
            scope_kp_name=option.scope_kp_name,
            bloom_level=option.bloom_level,
            count=option.count,
        )


class RecommendationItemResponse(BaseModel):
    kp_id: UUID
    kp_code: str
    kp_name: str
    subject_id: UUID
    subject_name: str
    chapter_id: UUID
    chapter_name: str
    bloom_level: BloomLevel
    mastery: float
    overall: float
    recent_accuracy: float | None
    recent_sample_count: int
    score: float
    recommended_path: RecommendationPath
    reason: str
    paths: list[RecommendationPathResponse]

    @classmethod
    def from_domain(cls, item: RecommendationItem) -> RecommendationItemResponse:
        return cls(
            kp_id=item.kp_id,
            kp_code=item.kp_code,
            kp_name=item.kp_name,
            subject_id=item.subject_id,
            subject_name=item.subject_name,
            chapter_id=item.chapter_id,
            chapter_name=item.chapter_name,
            bloom_level=item.bloom_level,
            mastery=item.mastery,
            overall=item.overall,
            recent_accuracy=item.recent_accuracy,
            recent_sample_count=item.recent_sample_count,
            score=item.score,
            recommended_path=item.recommended_path,
            reason=item.reason,
            paths=[RecommendationPathResponse.from_domain(option) for option in item.paths],
        )


class RecommendationOverviewResponse(BaseModel):
    generated_at: datetime
    items: list[RecommendationItemResponse]

    @classmethod
    def from_overview(
        cls,
        overview: RecommendationOverview,
    ) -> RecommendationOverviewResponse:
        return cls(
            generated_at=overview.generated_at,
            items=[RecommendationItemResponse.from_domain(item) for item in overview.items],
        )
