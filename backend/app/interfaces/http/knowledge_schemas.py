"""知识体系 HTTP 请求与响应模型。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.application.knowledge_ports import (
    AuditView,
    ChapterView,
    KnowledgePointView,
    RelationView,
    SubjectView,
)
from app.domain.knowledge import BloomLevel, Difficulty


class StrictSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SubjectCreate(StrictSchema):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    sort_order: int = Field(default=0, ge=0)


class SubjectPatch(StrictSchema):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    sort_order: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class ChapterCreate(StrictSchema):
    subject_id: UUID
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    sort_order: int = Field(default=0, ge=0)


class ChapterPatch(StrictSchema):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    sort_order: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class KnowledgePointCreate(StrictSchema):
    subject_id: UUID
    chapter_id: UUID
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    reference_difficulty: Difficulty
    bloom_levels: list[BloomLevel] = Field(min_length=1, max_length=2)
    sort_order: int = Field(default=0, ge=0)


class KnowledgePointPatch(StrictSchema):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    reference_difficulty: Difficulty | None = None
    bloom_levels: list[BloomLevel] | None = Field(default=None, min_length=1, max_length=2)
    sort_order: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class RelationCreate(StrictSchema):
    subject_id: UUID
    prerequisite_id: UUID
    knowledge_point_id: UUID
    strength: Decimal = Field(ge=Decimal("0.01"), le=Decimal("1.00"), decimal_places=2)


class RelationPatch(StrictSchema):
    strength: Decimal = Field(ge=Decimal("0.01"), le=Decimal("1.00"), decimal_places=2)


class SubjectResponse(BaseModel):
    id: UUID
    code: str
    name: str
    description: str | None
    sort_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, value: SubjectView) -> SubjectResponse:
        return cls.model_validate(value, from_attributes=True)


class ChapterResponse(BaseModel):
    id: UUID
    subject_id: UUID
    code: str
    name: str
    description: str | None
    sort_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, value: ChapterView) -> ChapterResponse:
        return cls.model_validate(value, from_attributes=True)


class KnowledgePointResponse(BaseModel):
    id: UUID
    subject_id: UUID
    chapter_id: UUID
    code: str
    name: str
    description: str | None
    reference_difficulty: Difficulty
    bloom_levels: list[BloomLevel]
    sort_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, value: KnowledgePointView) -> KnowledgePointResponse:
        return cls(
            id=value.id,
            subject_id=value.subject_id,
            chapter_id=value.chapter_id,
            code=value.code,
            name=value.name,
            description=value.description,
            reference_difficulty=value.reference_difficulty,
            bloom_levels=list(value.bloom_levels),
            sort_order=value.sort_order,
            is_active=value.is_active,
            created_at=value.created_at,
            updated_at=value.updated_at,
        )


class RelationResponse(BaseModel):
    id: UUID
    subject_id: UUID
    prerequisite_id: UUID
    knowledge_point_id: UUID
    prerequisite_code: str
    knowledge_point_code: str
    strength: Decimal
    created_by: UUID
    created_at: datetime

    @classmethod
    def from_view(cls, value: RelationView) -> RelationResponse:
        return cls.model_validate(value, from_attributes=True)


class KnowledgePointTreeNode(KnowledgePointResponse):
    prerequisites: list[RelationResponse] = Field(default_factory=list)
    dependents: list[RelationResponse] = Field(default_factory=list)


class ChapterTreeNode(ChapterResponse):
    knowledge_points: list[KnowledgePointTreeNode]


class SubjectTreeNode(SubjectResponse):
    chapters: list[ChapterTreeNode]


class KnowledgeTreeResponse(BaseModel):
    subjects: list[SubjectTreeNode]
    relations: list[RelationResponse]


class SubjectBrief(BaseModel):
    id: UUID
    code: str
    name: str


class ChapterBrief(BaseModel):
    id: UUID
    code: str
    name: str


class KnowledgePointDetailResponse(KnowledgePointResponse):
    subject: SubjectBrief
    chapter: ChapterBrief
    prerequisites: list[RelationResponse]
    dependents: list[RelationResponse]


class AuditResponse(BaseModel):
    id: UUID
    actor_id: UUID | None
    action: str
    target_type: str
    target_id: UUID
    before: dict[str, object] | None
    after: dict[str, object] | None
    created_at: datetime

    @classmethod
    def from_view(cls, value: AuditView) -> AuditResponse:
        return cls.model_validate(value, from_attributes=True)


class AuditListResponse(BaseModel):
    items: list[AuditResponse]


class ImportIssueResponse(BaseModel):
    path: str
    code: str
    message: str


class ImportPreviewResponse(BaseModel):
    valid: bool
    format: str
    course_code: str | None
    course_name: str | None
    counts: dict[str, int]
    issues: list[ImportIssueResponse]


class ImportCommitResponse(BaseModel):
    subject_id: UUID
    code: str
    counts: dict[str, int]


ImportMode = Literal["preview", "commit"]
