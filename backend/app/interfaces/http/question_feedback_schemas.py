"""题目反馈 HTTP 请求与响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, StrictInt, StrictStr, field_validator, model_validator

from app.application.question_feedback_ports import (
    AdminFeedbackItemView,
    AdminFeedbackSummary,
    AdminQuestionFeedbackView,
    FeedbackResolveResult,
    FeedbackSubmitView,
    FeedbackTypeSummary,
    MarkReadResult,
    MyFeedbackItemView,
    MyFeedbackPage,
)
from app.domain.question_feedback import (
    MAX_DESCRIPTION_LENGTH,
    MAX_RESOLUTION_NOTE_LENGTH,
    FeedbackType,
)
from app.interfaces.http.generation_schemas import StrictSchema


class FeedbackCreateRequest(StrictSchema):
    exercise_id: UUID
    feedback_type: FeedbackType
    description: StrictStr | None = None

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            return None
        if len(clean) > MAX_DESCRIPTION_LENGTH:
            raise ValueError("补充说明不能超过 500 字")
        return clean

    @model_validator(mode="after")
    def require_other_description(self) -> FeedbackCreateRequest:
        if (
            self.feedback_type is FeedbackType.OTHER
            and self.description is None
        ):
            raise ValueError("选择“其他”时必须填写补充说明")
        return self


class FeedbackKnowledgePatchSchema(StrictSchema):
    primary_knowledge_point_id: UUID
    knowledge_point_ids: list[UUID]


class FeedbackResolveRequest(StrictSchema):
    action: Literal["adopt_edit", "adopt_knowledge", "reject"]
    version: StrictInt | None = Field(default=None, ge=1)
    patch: dict[str, object] | None = None
    knowledge_patch: FeedbackKnowledgePatchSchema | None = None
    note: StrictStr | None = None

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            return None
        if len(clean) > MAX_RESOLUTION_NOTE_LENGTH:
            raise ValueError("处理说明不能超过 500 字")
        return clean

    @model_validator(mode="after")
    def validate_action_fields(self) -> FeedbackResolveRequest:
        if self.action == "reject":
            if (
                self.version is not None
                or self.patch is not None
                or self.knowledge_patch is not None
            ):
                raise ValueError("不采纳动作不接受版本、题目补丁或考点补丁")
        elif self.action == "adopt_edit":
            if self.version is None or self.patch is None:
                raise ValueError("采纳改题必须提供版本与完整题目补丁")
            if self.knowledge_patch is not None:
                raise ValueError("采纳改题不能携带考点补丁")
        else:
            if self.version is None or self.knowledge_patch is None:
                raise ValueError("采纳改知识体系必须提供版本与考点补丁")
            if self.patch is not None:
                raise ValueError("采纳改知识体系不能携带题目补丁")
        return self


class FeedbackSubmitResponse(BaseModel):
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

    @classmethod
    def from_view(cls, value: FeedbackSubmitView) -> FeedbackSubmitResponse:
        return cls(
            id=value.id,
            question_id=value.question_id,
            exercise_id=value.exercise_id,
            feedback_type=value.feedback_type,
            feedback_type_label=value.feedback_type_label,
            description=value.description,
            status=value.status,
            status_label=value.status_label,
            already_submitted=value.already_submitted,
            auto_suspended=value.auto_suspended,
            created_at=value.created_at,
        )


class MyFeedbackItemResponse(BaseModel):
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

    @classmethod
    def from_view(cls, value: MyFeedbackItemView) -> MyFeedbackItemResponse:
        return cls(
            id=value.id,
            question_id=value.question_id,
            question_stem_preview=value.question_stem_preview,
            exercise_id=value.exercise_id,
            feedback_type=value.feedback_type,
            feedback_type_label=value.feedback_type_label,
            description=value.description,
            status=value.status,
            status_label=value.status_label,
            resolution_kind=value.resolution_kind,
            resolution_label=value.resolution_label,
            resolution_note=value.resolution_note,
            created_at=value.created_at,
            resolved_at=value.resolved_at,
            read_at=value.read_at,
            unread=value.unread,
        )


class MyFeedbackListResponse(BaseModel):
    items: list[MyFeedbackItemResponse]
    total: int
    page: int
    size: int
    unread_count: int

    @classmethod
    def from_page(cls, page: MyFeedbackPage) -> MyFeedbackListResponse:
        return cls(
            items=[
                MyFeedbackItemResponse.from_view(item) for item in page.items
            ],
            total=page.total,
            page=page.page,
            size=page.size,
            unread_count=page.unread_count,
        )


class MarkReadResponse(BaseModel):
    id: UUID
    read_at: datetime

    @classmethod
    def from_view(cls, value: MarkReadResult) -> MarkReadResponse:
        return cls(id=value.id, read_at=value.read_at)


class MarkAllReadResponse(BaseModel):
    updated: int


class AdminFeedbackItemResponse(BaseModel):
    id: UUID
    feedback_type: str
    feedback_type_label: str
    description: str | None
    status: str
    status_label: str
    resolution_kind: str | None
    resolution_label: str | None
    resolution_note: str | None
    student: dict[str, str]
    resolved_by_login: str | None
    created_at: datetime
    resolved_at: datetime | None
    read_at: datetime | None

    @classmethod
    def from_view(
        cls, value: AdminFeedbackItemView
    ) -> AdminFeedbackItemResponse:
        return cls(
            id=value.id,
            feedback_type=value.feedback_type,
            feedback_type_label=value.feedback_type_label,
            description=value.description,
            status=value.status,
            status_label=value.status_label,
            resolution_kind=value.resolution_kind,
            resolution_label=value.resolution_label,
            resolution_note=value.resolution_note,
            student={
                "id": str(value.student_id),
                "login": value.student_login,
            },
            resolved_by_login=value.resolved_by_login,
            created_at=value.created_at,
            resolved_at=value.resolved_at,
            read_at=value.read_at,
        )


class FeedbackTypeSummaryResponse(BaseModel):
    feedback_type: str
    feedback_type_label: str
    pending: int
    adopted: int
    rejected: int

    @classmethod
    def from_view(cls, value: FeedbackTypeSummary) -> FeedbackTypeSummaryResponse:
        return cls(
            feedback_type=value.feedback_type,
            feedback_type_label=value.feedback_type_label,
            pending=value.pending,
            adopted=value.adopted,
            rejected=value.rejected,
        )


class AdminFeedbackSummaryResponse(BaseModel):
    pending: int
    adopted: int
    rejected: int
    by_type: list[FeedbackTypeSummaryResponse]

    @classmethod
    def from_view(cls, value: AdminFeedbackSummary) -> AdminFeedbackSummaryResponse:
        return cls(
            pending=value.pending,
            adopted=value.adopted,
            rejected=value.rejected,
            by_type=[
                FeedbackTypeSummaryResponse.from_view(item)
                for item in value.by_type
            ],
        )


class AdminQuestionFeedbackResponse(BaseModel):
    question_id: UUID
    items: list[AdminFeedbackItemResponse]
    summary: AdminFeedbackSummaryResponse

    @classmethod
    def from_view(
        cls, value: AdminQuestionFeedbackView
    ) -> AdminQuestionFeedbackResponse:
        return cls(
            question_id=value.question_id,
            items=[
                AdminFeedbackItemResponse.from_view(item)
                for item in value.items
            ],
            summary=AdminFeedbackSummaryResponse.from_view(value.summary),
        )


class FeedbackResolveResponse(BaseModel):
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

    @classmethod
    def from_view(
        cls, value: FeedbackResolveResult
    ) -> FeedbackResolveResponse:
        return cls(
            id=value.id,
            question_id=value.question_id,
            status=value.status,
            status_label=value.status_label,
            resolution_kind=value.resolution_kind,
            resolution_label=value.resolution_label,
            resolution_note=value.resolution_note,
            resolved_at=value.resolved_at,
            question_version=value.question_version,
            question_status=value.question_status,
            question_visibility=value.question_visibility,
            pending_count=value.pending_count,
        )
