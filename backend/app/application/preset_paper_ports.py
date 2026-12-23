"""预置练习册应用层契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.preset import PresetKind, PresetStatus
from app.domain.questions import ChoiceOption, QuestionType


@dataclass(frozen=True, slots=True)
class PresetSubjectView:
    id: UUID
    code: str
    name: str


@dataclass(frozen=True, slots=True)
class PresetScopePointView:
    id: UUID
    code: str
    name: str


@dataclass(frozen=True, slots=True)
class PresetScopeView:
    chapter: PresetScopePointView | None
    knowledge_points: tuple[PresetScopePointView, ...]


@dataclass(frozen=True, slots=True)
class PresetLatestAttemptView:
    exercise_id: UUID
    mode: str
    exercise_status: str
    correct_count: int | None
    correct_rate: float | None
    submitted_at: datetime | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PresetLatestScoreView:
    correct_count: int
    item_count: int
    correct_rate: float
    submitted_at: datetime


@dataclass(frozen=True, slots=True)
class PresetShelfItemView:
    id: UUID
    subject: PresetSubjectView
    title: str
    kind: PresetKind
    intro: str | None
    target_count: int
    est_minutes: int
    difficulty_ratio: dict[str, int]
    dominant_difficulty: Difficulty
    sort_no: int
    attempt_count: int
    completed: bool
    latest_attempt: PresetLatestAttemptView | None
    latest_score: PresetLatestScoreView | None
    active_exercise_id: UUID | None


@dataclass(frozen=True, slots=True)
class PresetShelfPage:
    items: tuple[PresetShelfItemView, ...]
    total: int
    page: int
    size: int


@dataclass(frozen=True, slots=True)
class PresetDetailItemView:
    seq: int
    question_id: UUID
    type: QuestionType
    stem: str
    options: tuple[ChoiceOption, ...]
    difficulty: Difficulty
    bloom_level: BloomLevel
    knowledge_point_code: str
    knowledge_point_name: str


@dataclass(frozen=True, slots=True)
class PresetPaperDetailView:
    id: UUID
    subject: PresetSubjectView
    title: str
    kind: PresetKind
    intro: str | None
    target_count: int
    est_minutes: int
    difficulty_ratio: dict[str, int]
    dominant_difficulty: Difficulty
    sort_no: int
    attempt_count: int
    completed: bool
    latest_attempt: PresetLatestAttemptView | None
    latest_score: PresetLatestScoreView | None
    active_exercise_id: UUID | None
    items: tuple[PresetDetailItemView, ...]
    scope: PresetScopeView
    replaced_count: int
    last_validated_at: datetime | None


@dataclass(frozen=True, slots=True)
class PresetStartView:
    exercise_id: UUID
    source: str
    mode: str
    item_count: int
    append_requested: int
    appended_count: int
    replaced_count: int
    offline_mode: bool


@dataclass(frozen=True, slots=True)
class PresetValidationIssueView:
    code: str
    message: str
    question_ids: tuple[UUID, ...]
    details: dict[str, object] | None = None


@dataclass(frozen=True, slots=True)
class PresetValidationReportView:
    passed: bool
    issues: tuple[PresetValidationIssueView, ...]
    checks: dict[str, object]


@dataclass(frozen=True, slots=True)
class PresetAdminPointView:
    id: UUID
    code: str
    name: str


@dataclass(frozen=True, slots=True)
class PresetAdminItemView:
    seq: int
    question_id: UUID
    question_version: int
    add_way: str
    type: str | None
    stem: str
    options: tuple[ChoiceOption, ...]
    difficulty: Difficulty | None
    bloom_level: BloomLevel | None
    primary_knowledge_point: PresetAdminPointView | None
    current_status: str | None
    current_visibility: str | None
    current_version: int | None
    unavailable_reason: str | None


@dataclass(frozen=True, slots=True)
class PresetAdminSummaryView:
    id: UUID
    subject: PresetSubjectView
    title: str
    kind: PresetKind
    question_type: str | None
    target_count: int
    item_count: int
    difficulty_ratio: dict[str, int]
    status: PresetStatus
    version: int
    sort_no: int
    est_minutes: int
    last_validated_at: datetime | None
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class PresetAdminPage:
    items: tuple[PresetAdminSummaryView, ...]
    total: int
    page: int
    size: int


@dataclass(frozen=True, slots=True)
class PresetAdminDetailView:
    id: UUID
    subject: PresetSubjectView
    title: str
    kind: PresetKind
    question_type: str | None
    chapter: PresetAdminPointView | None
    knowledge_point_ids: tuple[UUID, ...]
    knowledge_points: tuple[PresetAdminPointView, ...]
    target_count: int
    difficulty_ratio: dict[str, int]
    dominant_difficulty: Difficulty
    est_minutes: int
    intro: str | None
    sort_no: int
    status: PresetStatus
    version: int
    last_validated_at: datetime | None
    created_at: datetime
    updated_at: datetime
    items: tuple[PresetAdminItemView, ...]
    validation: PresetValidationReportView
    validity: dict[str, int]
    replaced_count: int
    invalid_count: int


@dataclass(frozen=True, slots=True)
class PresetAdminQuestionView:
    question_id: UUID
    type: QuestionType
    stem: str
    options: tuple[ChoiceOption, ...]
    answer: dict[str, object]
    analysis: str
    error_cause_hint: str
    difficulty: Difficulty
    bloom_level: BloomLevel
    primary_knowledge_point: PresetAdminPointView
    version: int
    quality_score: float | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PresetAdminQuestionPage:
    items: tuple[PresetAdminQuestionView, ...]
    total: int
    page: int
    size: int


@dataclass(frozen=True, slots=True)
class PresetShelfFilters:
    subject_id: UUID | None = None
    kind: PresetKind | None = None
    difficulty: Difficulty | None = None
    search: str | None = None


@dataclass(frozen=True, slots=True)
class PresetAdminFilters:
    subject_id: UUID | None = None
    kind: PresetKind | None = None
    status: PresetStatus | None = None
    search: str | None = None


@dataclass(frozen=True, slots=True)
class PresetQuestionFilters:
    subject_id: UUID
    knowledge_point_id: UUID | None = None
    question_type: str | None = None
    difficulty: Difficulty | None = None
    search: str | None = None


@dataclass(frozen=True, slots=True)
class PresetPaperWrite:
    title: str
    subject_id: UUID
    kind: PresetKind
    intro: str | None
    target_count: int | None
    question_type: str | None
    chapter_id: UUID | None
    knowledge_point_ids: tuple[UUID, ...]
    difficulty_ratio: dict[Difficulty, int] | None
    est_minutes: int | None
    sort_no: int
    question_ids: tuple[UUID, ...]


class PresetPaperStore(Protocol):
    async def list_shelf(
        self,
        *,
        user_id: UUID,
        filters: PresetShelfFilters,
        page: int,
        size: int,
        now: datetime,
    ) -> PresetShelfPage: ...

    async def get_detail(
        self,
        *,
        user_id: UUID,
        paper_id: UUID,
        now: datetime,
    ) -> PresetPaperDetailView: ...

    async def start(
        self,
        *,
        user_id: UUID,
        paper_id: UUID,
        append_weak_count: int,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> PresetStartView: ...

    async def list_admin(
        self,
        *,
        filters: PresetAdminFilters,
        page: int,
        size: int,
        now: datetime,
    ) -> PresetAdminPage: ...

    async def get_admin(
        self,
        *,
        paper_id: UUID,
        now: datetime,
    ) -> PresetAdminDetailView: ...

    async def create(
        self,
        *,
        actor_id: UUID,
        payload: PresetPaperWrite,
        now: datetime,
    ) -> PresetAdminDetailView: ...

    async def update(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
        payload: PresetPaperWrite,
        expected_version: int,
        now: datetime,
    ) -> PresetAdminDetailView: ...

    async def delete(
        self, *, actor_id: UUID, paper_id: UUID, now: datetime
    ) -> None: ...

    async def copy(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
        title: str | None,
        now: datetime,
    ) -> PresetAdminDetailView: ...

    async def publish(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
        expected_version: int,
        now: datetime,
    ) -> PresetAdminDetailView: ...

    async def offline(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
        expected_version: int,
        now: datetime,
    ) -> PresetAdminDetailView: ...

    async def validate(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
        now: datetime,
    ) -> PresetAdminDetailView: ...

    async def list_questions(
        self,
        *,
        filters: PresetQuestionFilters,
        page: int,
        size: int,
    ) -> PresetAdminQuestionPage: ...
