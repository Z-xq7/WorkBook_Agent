"""预置练习册 HTTP 请求与响应模型。"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, StrictInt, field_validator

from app.application.preset_paper_ports import (
    PresetAdminDetailView,
    PresetAdminItemView,
    PresetAdminPage,
    PresetAdminPointView,
    PresetAdminQuestionPage,
    PresetAdminQuestionView,
    PresetAdminSummaryView,
    PresetDetailItemView,
    PresetLatestAttemptView,
    PresetLatestScoreView,
    PresetPaperDetailView,
    PresetShelfItemView,
    PresetShelfPage,
    PresetStartView,
    PresetValidationIssueView,
    PresetValidationReportView,
)
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.preset import (
    APPEND_WEAK_MAX,
    APPEND_WEAK_MIN,
    DEFAULT_APPEND_WEAK,
    PRESET_EST_MAX,
    PRESET_EST_MIN,
    PRESET_INTRO_MAX,
    PRESET_SORT_MAX,
    PRESET_TARGET_MAX,
    PRESET_TARGET_MIN,
    PRESET_TITLE_MAX,
    PresetKind,
    PresetStatus,
)
from app.domain.questions import QuestionType
from app.interfaces.http.generation_schemas import StrictSchema

_PRESET_MAX_ITEMS = 50


class PresetDifficultyRatioRequest(StrictSchema):
    basic: StrictInt = Field(ge=0, le=100)
    intermediate: StrictInt = Field(ge=0, le=100)
    advanced: StrictInt = Field(ge=0, le=100)


class PresetPaperItemRequest(StrictSchema):
    question_id: UUID


class _PresetPaperWriteFields(StrictSchema):
    title: str = Field(min_length=1, max_length=PRESET_TITLE_MAX)
    subject_id: UUID
    kind: PresetKind
    intro: str | None = Field(default=None, max_length=PRESET_INTRO_MAX)
    target_count: StrictInt | None = Field(
        default=None, ge=PRESET_TARGET_MIN, le=PRESET_TARGET_MAX
    )
    question_type: str | None = Field(default=None, max_length=24)
    chapter_id: UUID | None = None
    knowledge_point_ids: list[UUID] = Field(default_factory=list, max_length=50)
    difficulty_ratio: PresetDifficultyRatioRequest | None = None
    est_minutes: StrictInt | None = Field(
        default=None, ge=PRESET_EST_MIN, le=PRESET_EST_MAX
    )
    sort_no: StrictInt = Field(default=0, ge=0, le=PRESET_SORT_MAX)

    @field_validator("title", "intro", mode="before")
    @classmethod
    def _strip_text(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped if stripped else None
        return value


class PresetPaperCreateRequest(_PresetPaperWriteFields):
    items: list[PresetPaperItemRequest] = Field(
        default_factory=list, max_length=_PRESET_MAX_ITEMS
    )


class PresetPaperUpdateRequest(_PresetPaperWriteFields):
    items: list[PresetPaperItemRequest] = Field(max_length=_PRESET_MAX_ITEMS)
    expected_version: StrictInt = Field(ge=1)


class PresetPaperCopyRequest(StrictSchema):
    title: str | None = Field(
        default=None, min_length=1, max_length=PRESET_TITLE_MAX
    )

    @field_validator("title", mode="before")
    @classmethod
    def _strip_title(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class PresetVersionRequest(StrictSchema):
    expected_version: StrictInt = Field(ge=1)


class PresetPaperStartRequest(StrictSchema):
    append_weak_count: StrictInt = Field(
        default=DEFAULT_APPEND_WEAK, ge=APPEND_WEAK_MIN, le=APPEND_WEAK_MAX
    )


class PresetSubjectResponse(BaseModel):
    id: UUID
    code: str
    name: str


class PresetScopePointResponse(BaseModel):
    id: UUID
    code: str
    name: str


class PresetOptionResponse(BaseModel):
    key: str
    text: str


class PresetLatestAttemptResponse(BaseModel):
    exercise_id: UUID
    mode: str
    exercise_status: str
    correct_count: int | None
    correct_rate: float | None
    submitted_at: datetime | None
    created_at: datetime

    @classmethod
    def from_view(cls, view: PresetLatestAttemptView) -> PresetLatestAttemptResponse:
        return cls(
            exercise_id=view.exercise_id,
            mode=view.mode,
            exercise_status=view.exercise_status,
            correct_count=view.correct_count,
            correct_rate=view.correct_rate,
            submitted_at=view.submitted_at,
            created_at=view.created_at,
        )


class PresetLatestScoreResponse(BaseModel):
    correct_count: int
    item_count: int
    correct_rate: float
    submitted_at: datetime

    @classmethod
    def from_view(cls, view: PresetLatestScoreView) -> PresetLatestScoreResponse:
        return cls(
            correct_count=view.correct_count,
            item_count=view.item_count,
            correct_rate=view.correct_rate,
            submitted_at=view.submitted_at,
        )


class _PresetCardFields(BaseModel):
    id: UUID
    subject: PresetSubjectResponse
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
    latest_attempt: PresetLatestAttemptResponse | None
    latest_score: PresetLatestScoreResponse | None
    active_exercise_id: UUID | None


class PresetShelfItemResponse(_PresetCardFields):
    @classmethod
    def from_view(cls, view: PresetShelfItemView) -> PresetShelfItemResponse:
        return cls(
            id=view.id,
            subject=PresetSubjectResponse(
                id=view.subject.id,
                code=view.subject.code,
                name=view.subject.name,
            ),
            title=view.title,
            kind=view.kind,
            intro=view.intro,
            target_count=view.target_count,
            est_minutes=view.est_minutes,
            difficulty_ratio=dict(view.difficulty_ratio),
            dominant_difficulty=view.dominant_difficulty,
            sort_no=view.sort_no,
            attempt_count=view.attempt_count,
            completed=view.completed,
            latest_attempt=(
                None
                if view.latest_attempt is None
                else PresetLatestAttemptResponse.from_view(view.latest_attempt)
            ),
            latest_score=(
                None
                if view.latest_score is None
                else PresetLatestScoreResponse.from_view(view.latest_score)
            ),
            active_exercise_id=view.active_exercise_id,
        )


class PresetShelfResponse(BaseModel):
    items: list[PresetShelfItemResponse]
    total: int
    page: int
    size: int

    @classmethod
    def from_page(cls, page: PresetShelfPage) -> PresetShelfResponse:
        return cls(
            items=[
                PresetShelfItemResponse.from_view(item) for item in page.items
            ],
            total=page.total,
            page=page.page,
            size=page.size,
        )


class PresetDetailItemResponse(BaseModel):
    seq: int
    question_id: UUID
    type: QuestionType
    stem: str
    options: list[PresetOptionResponse]
    difficulty: Difficulty
    bloom_level: BloomLevel
    knowledge_point_code: str
    knowledge_point_name: str

    @classmethod
    def from_view(cls, view: PresetDetailItemView) -> PresetDetailItemResponse:
        return cls(
            seq=view.seq,
            question_id=view.question_id,
            type=view.type,
            stem=view.stem,
            options=[
                PresetOptionResponse(key=option.key, text=option.text)
                for option in view.options
            ],
            difficulty=view.difficulty,
            bloom_level=view.bloom_level,
            knowledge_point_code=view.knowledge_point_code,
            knowledge_point_name=view.knowledge_point_name,
        )


class PresetScopeResponse(BaseModel):
    chapter: PresetScopePointResponse | None
    knowledge_points: list[PresetScopePointResponse]


class PresetPaperDetailResponse(_PresetCardFields):
    items: list[PresetDetailItemResponse]
    scope: PresetScopeResponse
    replaced_count: int
    last_validated_at: datetime | None

    @classmethod
    def from_view(cls, view: PresetPaperDetailView) -> PresetPaperDetailResponse:
        return cls(
            id=view.id,
            subject=PresetSubjectResponse(
                id=view.subject.id,
                code=view.subject.code,
                name=view.subject.name,
            ),
            title=view.title,
            kind=view.kind,
            intro=view.intro,
            target_count=view.target_count,
            est_minutes=view.est_minutes,
            difficulty_ratio=dict(view.difficulty_ratio),
            dominant_difficulty=view.dominant_difficulty,
            sort_no=view.sort_no,
            attempt_count=view.attempt_count,
            completed=view.completed,
            latest_attempt=(
                None
                if view.latest_attempt is None
                else PresetLatestAttemptResponse.from_view(view.latest_attempt)
            ),
            latest_score=(
                None
                if view.latest_score is None
                else PresetLatestScoreResponse.from_view(view.latest_score)
            ),
            active_exercise_id=view.active_exercise_id,
            items=[
                PresetDetailItemResponse.from_view(item) for item in view.items
            ],
            scope=PresetScopeResponse(
                chapter=(
                    None
                    if view.scope.chapter is None
                    else PresetScopePointResponse(
                        id=view.scope.chapter.id,
                        code=view.scope.chapter.code,
                        name=view.scope.chapter.name,
                    )
                ),
                knowledge_points=[
                    PresetScopePointResponse(
                        id=point.id, code=point.code, name=point.name
                    )
                    for point in view.scope.knowledge_points
                ],
            ),
            replaced_count=view.replaced_count,
            last_validated_at=view.last_validated_at,
        )


class PresetStartResponse(BaseModel):
    exercise_id: UUID
    source: str
    mode: str
    item_count: int
    append_requested: int
    appended_count: int
    replaced_count: int
    offline_mode: bool

    @classmethod
    def from_view(cls, view: PresetStartView) -> PresetStartResponse:
        return cls(
            exercise_id=view.exercise_id,
            source=view.source,
            mode=view.mode,
            item_count=view.item_count,
            append_requested=view.append_requested,
            appended_count=view.appended_count,
            replaced_count=view.replaced_count,
            offline_mode=view.offline_mode,
        )


class PresetAdminPointResponse(BaseModel):
    id: UUID
    code: str
    name: str

    @classmethod
    def from_view(
        cls, view: PresetAdminPointView
    ) -> PresetAdminPointResponse:
        return cls(id=view.id, code=view.code, name=view.name)


class PresetValidationIssueResponse(BaseModel):
    code: str
    message: str
    question_ids: list[UUID]
    details: dict[str, object] | None = None

    @classmethod
    def from_view(
        cls, view: PresetValidationIssueView
    ) -> PresetValidationIssueResponse:
        return cls(
            code=view.code,
            message=view.message,
            question_ids=list(view.question_ids),
            details=None if view.details is None else dict(view.details),
        )


class PresetValidationReportResponse(BaseModel):
    passed: bool
    issues: list[PresetValidationIssueResponse]
    checks: dict[str, object]

    @classmethod
    def from_view(
        cls, view: PresetValidationReportView
    ) -> PresetValidationReportResponse:
        return cls(
            passed=view.passed,
            issues=[
                PresetValidationIssueResponse.from_view(issue)
                for issue in view.issues
            ],
            checks=dict(view.checks),
        )


class PresetValidityResponse(BaseModel):
    replaced_count: int
    invalid_count: int


class PresetAdminItemResponse(BaseModel):
    seq: int
    question_id: UUID
    question_version: int
    add_way: str
    type: str | None
    stem: str
    options: list[PresetOptionResponse]
    difficulty: Difficulty | None
    bloom_level: BloomLevel | None
    primary_knowledge_point: PresetAdminPointResponse | None
    current_status: str | None
    current_visibility: str | None
    current_version: int | None
    unavailable_reason: str | None

    @classmethod
    def from_view(cls, view: PresetAdminItemView) -> PresetAdminItemResponse:
        return cls(
            seq=view.seq,
            question_id=view.question_id,
            question_version=view.question_version,
            add_way=view.add_way,
            type=view.type,
            stem=view.stem,
            options=[
                PresetOptionResponse(key=option.key, text=option.text)
                for option in view.options
            ],
            difficulty=view.difficulty,
            bloom_level=view.bloom_level,
            primary_knowledge_point=(
                None
                if view.primary_knowledge_point is None
                else PresetAdminPointResponse.from_view(
                    view.primary_knowledge_point
                )
            ),
            current_status=view.current_status,
            current_visibility=view.current_visibility,
            current_version=view.current_version,
            unavailable_reason=view.unavailable_reason,
        )


class PresetAdminSummaryResponse(BaseModel):
    id: UUID
    subject: PresetSubjectResponse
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

    @classmethod
    def from_view(
        cls, view: PresetAdminSummaryView
    ) -> PresetAdminSummaryResponse:
        return cls(
            id=view.id,
            subject=PresetSubjectResponse(
                id=view.subject.id,
                code=view.subject.code,
                name=view.subject.name,
            ),
            title=view.title,
            kind=view.kind,
            question_type=view.question_type,
            target_count=view.target_count,
            item_count=view.item_count,
            difficulty_ratio=dict(view.difficulty_ratio),
            status=view.status,
            version=view.version,
            sort_no=view.sort_no,
            est_minutes=view.est_minutes,
            last_validated_at=view.last_validated_at,
            updated_at=view.updated_at,
        )


class PresetAdminPageResponse(BaseModel):
    items: list[PresetAdminSummaryResponse]
    total: int
    page: int
    size: int

    @classmethod
    def from_page(cls, page: PresetAdminPage) -> PresetAdminPageResponse:
        return cls(
            items=[
                PresetAdminSummaryResponse.from_view(item)
                for item in page.items
            ],
            total=page.total,
            page=page.page,
            size=page.size,
        )


class PresetAdminDetailResponse(BaseModel):
    id: UUID
    subject: PresetSubjectResponse
    title: str
    kind: PresetKind
    question_type: str | None
    chapter: PresetAdminPointResponse | None
    knowledge_point_ids: list[UUID]
    knowledge_points: list[PresetAdminPointResponse]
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
    items: list[PresetAdminItemResponse]
    validation: PresetValidationReportResponse
    validity: PresetValidityResponse
    replaced_count: int
    invalid_count: int

    @classmethod
    def from_view(
        cls, view: PresetAdminDetailView
    ) -> PresetAdminDetailResponse:
        return cls(
            id=view.id,
            subject=PresetSubjectResponse(
                id=view.subject.id,
                code=view.subject.code,
                name=view.subject.name,
            ),
            title=view.title,
            kind=view.kind,
            question_type=view.question_type,
            chapter=(
                None
                if view.chapter is None
                else PresetAdminPointResponse.from_view(view.chapter)
            ),
            knowledge_point_ids=list(view.knowledge_point_ids),
            knowledge_points=[
                PresetAdminPointResponse.from_view(point)
                for point in view.knowledge_points
            ],
            target_count=view.target_count,
            difficulty_ratio=dict(view.difficulty_ratio),
            dominant_difficulty=view.dominant_difficulty,
            est_minutes=view.est_minutes,
            intro=view.intro,
            sort_no=view.sort_no,
            status=view.status,
            version=view.version,
            last_validated_at=view.last_validated_at,
            created_at=view.created_at,
            updated_at=view.updated_at,
            items=[
                PresetAdminItemResponse.from_view(item) for item in view.items
            ],
            validation=PresetValidationReportResponse.from_view(
                view.validation
            ),
            validity=PresetValidityResponse(
                replaced_count=view.replaced_count,
                invalid_count=view.invalid_count,
            ),
            replaced_count=view.replaced_count,
            invalid_count=view.invalid_count,
        )


class PresetAdminQuestionResponse(BaseModel):
    question_id: UUID
    type: QuestionType
    stem: str
    options: list[PresetOptionResponse]
    answer: dict[str, object]
    analysis: str
    error_cause_hint: str
    difficulty: Difficulty
    bloom_level: BloomLevel
    primary_knowledge_point: PresetAdminPointResponse
    version: int
    quality_score: float | None
    created_at: datetime

    @classmethod
    def from_view(
        cls, view: PresetAdminQuestionView
    ) -> PresetAdminQuestionResponse:
        return cls(
            question_id=view.question_id,
            type=view.type,
            stem=view.stem,
            options=[
                PresetOptionResponse(key=option.key, text=option.text)
                for option in view.options
            ],
            answer=dict(view.answer),
            analysis=view.analysis,
            error_cause_hint=view.error_cause_hint,
            difficulty=view.difficulty,
            bloom_level=view.bloom_level,
            primary_knowledge_point=PresetAdminPointResponse.from_view(
                view.primary_knowledge_point
            ),
            version=view.version,
            quality_score=view.quality_score,
            created_at=view.created_at,
        )


class PresetAdminQuestionPageResponse(BaseModel):
    items: list[PresetAdminQuestionResponse]
    total: int
    page: int
    size: int

    @classmethod
    def from_page(
        cls, page: PresetAdminQuestionPage
    ) -> PresetAdminQuestionPageResponse:
        return cls(
            items=[
                PresetAdminQuestionResponse.from_view(item)
                for item in page.items
            ],
            total=page.total,
            page=page.page,
            size=page.size,
        )
