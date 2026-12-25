"""题内三级提示与追问 HTTP 请求与响应模型。"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, StrictInt, StrictStr, field_validator

from app.application.tutor_ports import (
    TutorAskResultView,
    TutorEvidenceView,
    TutorExplainView,
    TutorFollowupUsageView,
    TutorFollowupView,
    TutorHintResultView,
    TutorHintView,
    TutorStateView,
    TutorUsageView,
)
from app.interfaces.http.generation_schemas import StrictSchema


class TutorHintRequest(StrictSchema):
    exercise_id: UUID
    level: StrictInt | None = Field(default=None, ge=1, le=3)


class TutorAskRequest(StrictSchema):
    exercise_id: UUID
    content: StrictStr

    @field_validator("content")
    @classmethod
    def require_non_blank(cls, value: str) -> str:
        clean = value.strip()
        if not clean:
            raise ValueError("追问内容不能为空")
        if len(clean) > 200:
            raise ValueError("追问内容不能超过 200 字")
        return clean


class TutorEvidenceResponse(BaseModel):
    document_title: str
    page: int | None
    snippet: str

    @classmethod
    def from_view(cls, value: TutorEvidenceView) -> TutorEvidenceResponse:
        return cls(
            document_title=value.document_title,
            page=value.page,
            snippet=value.snippet,
        )


class TutorUsageResponse(BaseModel):
    used: int
    limit: int
    remaining: int

    @classmethod
    def from_view(cls, value: TutorUsageView) -> TutorUsageResponse:
        return cls(used=value.used, limit=value.limit, remaining=value.remaining)


class TutorFollowupUsageResponse(BaseModel):
    used: int
    limit: int
    remaining: int

    @classmethod
    def from_view(
        cls, value: TutorFollowupUsageView
    ) -> TutorFollowupUsageResponse:
        return cls(used=value.used, limit=value.limit, remaining=value.remaining)


class TutorHintItemResponse(BaseModel):
    level: int
    level_name: str
    content: str
    evidence: list[TutorEvidenceResponse]
    cached: bool
    created_at: datetime

    @classmethod
    def from_view(cls, value: TutorHintView) -> TutorHintItemResponse:
        return cls(
            level=value.level,
            level_name=value.level_name,
            content=value.content,
            evidence=[TutorEvidenceResponse.from_view(item) for item in value.evidence],
            cached=value.cached,
            created_at=value.created_at,
        )


class TutorExplainResponse(BaseModel):
    content: str
    evidence: list[TutorEvidenceResponse]
    created_at: datetime

    @classmethod
    def from_view(cls, value: TutorExplainView) -> TutorExplainResponse:
        return cls(
            content=value.content,
            evidence=[TutorEvidenceResponse.from_view(item) for item in value.evidence],
            created_at=value.created_at,
        )


class TutorFollowupItemResponse(BaseModel):
    turn: int
    mode: str
    question: str
    answer: str
    evidence: list[TutorEvidenceResponse]
    created_at: datetime

    @classmethod
    def from_view(cls, value: TutorFollowupView) -> TutorFollowupItemResponse:
        return cls(
            turn=value.turn,
            mode=value.mode,
            question=value.question,
            answer=value.answer,
            evidence=[TutorEvidenceResponse.from_view(item) for item in value.evidence],
            created_at=value.created_at,
        )


class TutorStateResponse(BaseModel):
    exercise_id: UUID
    question_id: UUID
    mode: str
    mode_label: str
    unlocked_level: int
    max_level: int
    next_hint_level: int | None
    can_request_hint: bool
    can_request_explain: bool
    hints: list[TutorHintItemResponse]
    explain: TutorExplainResponse | None
    followups: list[TutorFollowupItemResponse]
    followup_used: int
    followup_limit: int
    usage: TutorUsageResponse
    can_ask: bool
    ai_notice: str

    @classmethod
    def from_view(cls, value: TutorStateView) -> TutorStateResponse:
        return cls(
            exercise_id=value.exercise_id,
            question_id=value.question_id,
            mode=value.mode,
            mode_label=value.mode_label,
            unlocked_level=value.unlocked_level,
            max_level=value.max_level,
            next_hint_level=value.next_hint_level,
            can_request_hint=value.can_request_hint,
            can_request_explain=value.can_request_explain,
            hints=[TutorHintItemResponse.from_view(item) for item in value.hints],
            explain=(
                None
                if value.explain is None
                else TutorExplainResponse.from_view(value.explain)
            ),
            followups=[
                TutorFollowupItemResponse.from_view(item) for item in value.followups
            ],
            followup_used=value.followup_used,
            followup_limit=value.followup_limit,
            usage=TutorUsageResponse.from_view(value.usage),
            can_ask=value.can_ask,
            ai_notice=value.ai_notice,
        )


class TutorHintResponse(BaseModel):
    exercise_id: UUID
    question_id: UUID
    mode: str
    kind: str
    level: int
    level_name: str
    content: str
    cached: bool
    evidence: list[TutorEvidenceResponse]
    usage: TutorUsageResponse
    followup: TutorFollowupUsageResponse
    ai_notice: str

    @classmethod
    def from_view(cls, value: TutorHintResultView) -> TutorHintResponse:
        return cls(
            exercise_id=value.exercise_id,
            question_id=value.question_id,
            mode=value.mode,
            kind=value.kind,
            level=value.level,
            level_name=value.level_name,
            content=value.content,
            cached=value.cached,
            evidence=[TutorEvidenceResponse.from_view(item) for item in value.evidence],
            usage=TutorUsageResponse.from_view(value.usage),
            followup=TutorFollowupUsageResponse.from_view(value.followup),
            ai_notice=value.ai_notice,
        )


class TutorAskResponse(BaseModel):
    exercise_id: UUID
    question_id: UUID
    mode: str
    turn: int
    content: str
    cached: bool
    evidence: list[TutorEvidenceResponse]
    usage: TutorUsageResponse
    followup: TutorFollowupUsageResponse
    ai_notice: str

    @classmethod
    def from_view(cls, value: TutorAskResultView) -> TutorAskResponse:
        return cls(
            exercise_id=value.exercise_id,
            question_id=value.question_id,
            mode=value.mode,
            turn=value.turn,
            content=value.content,
            cached=value.cached,
            evidence=[TutorEvidenceResponse.from_view(item) for item in value.evidence],
            usage=TutorUsageResponse.from_view(value.usage),
            followup=TutorFollowupUsageResponse.from_view(value.followup),
            ai_notice=value.ai_notice,
        )
