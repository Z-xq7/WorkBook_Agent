"""自动组卷 HTTP 请求与响应模型。"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field, StrictInt, field_validator

from app.application.workbook_ports import (
    PaperCandidateItemView,
    PaperCandidatePageView,
    PaperPreviewItemView,
    PaperPreviewView,
    WorkbookCreatedView,
    WorkbookSupplementCreatedView,
)
from app.domain.generation import TaskStatus
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.paper import (
    DEFAULT_TOTAL_COUNT,
    TOTAL_COUNT_MAX,
    TOTAL_COUNT_MIN,
    BloomSubstitution,
    CandidateSource,
    DifficultyReport,
    KpAllocation,
    PaperReport,
    PaperStrategy,
    PoolStats,
    UncoveredPoint,
)
from app.domain.questions import QuestionType
from app.interfaces.http.generation_schemas import StrictSchema

_OBJECTIVE_TYPES: frozenset[QuestionType] = frozenset(
    {
        QuestionType.SINGLE_CHOICE,
        QuestionType.MULTIPLE_CHOICE,
        QuestionType.JUDGE,
        QuestionType.FILL_BLANK,
        QuestionType.CODE_FILL,
    }
)

_DIFFICULTY_ORDER: tuple[Difficulty, ...] = (
    Difficulty.BASIC,
    Difficulty.INTERMEDIATE,
    Difficulty.ADVANCED,
)


class PaperPreviewRequest(StrictSchema):
    subject_id: UUID
    strategy: PaperStrategy = PaperStrategy.MASTERY_DRIVEN
    total_count: StrictInt = Field(
        default=DEFAULT_TOTAL_COUNT,
        ge=TOTAL_COUNT_MIN,
        le=TOTAL_COUNT_MAX,
    )
    chapter_ids: list[UUID] = Field(default_factory=list, max_length=200)
    knowledge_point_ids: list[UUID] = Field(default_factory=list, max_length=200)
    question_ids: list[UUID] | None = Field(
        default=None,
        min_length=1,
        max_length=30,
    )


class WorkbookCreateRequest(PaperPreviewRequest):
    question_ids: list[UUID] = Field(min_length=1, max_length=30)


class PaperCandidateRequest(PaperPreviewRequest):
    question_ids: list[UUID] = Field(default_factory=list, max_length=30)
    knowledge_point_id: UUID | None = None
    difficulty: Difficulty | None = None
    type: QuestionType | None = None
    keyword: str | None = Field(default=None, max_length=100)
    page: StrictInt = Field(default=1, ge=1)
    size: StrictInt = Field(default=20, ge=1, le=50)

    @field_validator("type")
    @classmethod
    def objective_type_only(
        cls, value: QuestionType | None
    ) -> QuestionType | None:
        if value is not None and value not in _OBJECTIVE_TYPES:
            raise ValueError("仅支持五种客观题")
        return value


class PaperSubjectResponse(BaseModel):
    id: UUID
    code: str
    name: str


class PaperScopeResponse(BaseModel):
    chapter_ids: list[UUID]
    knowledge_point_ids: list[UUID]
    knowledge_point_count: int


class PaperOptionResponse(BaseModel):
    key: str
    text: str


class PaperPreviewItemResponse(BaseModel):
    question_id: UUID
    seq: int
    type: QuestionType
    stem: str
    options: list[PaperOptionResponse]
    difficulty: Difficulty
    bloom_level: BloomLevel
    knowledge_point_id: UUID
    knowledge_point_code: str
    knowledge_point_name: str
    source: CandidateSource

    @classmethod
    def from_view(cls, item: PaperPreviewItemView) -> PaperPreviewItemResponse:
        return cls(
            question_id=item.question_id,
            seq=item.seq,
            type=item.type,
            stem=item.stem,
            options=[
                PaperOptionResponse(key=option.key, text=option.text)
                for option in item.options
            ],
            difficulty=item.difficulty,
            bloom_level=item.bloom_level,
            knowledge_point_id=item.knowledge_point_id,
            knowledge_point_code=item.knowledge_point_code,
            knowledge_point_name=item.knowledge_point_name,
            source=item.source,
        )


class KpAllocationResponse(BaseModel):
    knowledge_point_id: UUID
    kp_code: str
    kp_name: str
    in_scope: bool
    quota: int
    actual: int
    gap: int
    weight: float
    prerequisite_boosted: bool

    @classmethod
    def from_domain(cls, value: KpAllocation) -> KpAllocationResponse:
        return cls(
            knowledge_point_id=value.kp_id,
            kp_code=value.kp_code,
            kp_name=value.kp_name,
            in_scope=value.in_scope,
            quota=value.quota,
            actual=value.actual,
            gap=value.gap,
            weight=value.weight,
            prerequisite_boosted=value.prerequisite_boosted,
        )


class UncoveredPointResponse(BaseModel):
    knowledge_point_id: UUID
    kp_code: str
    kp_name: str

    @classmethod
    def from_domain(cls, value: UncoveredPoint) -> UncoveredPointResponse:
        return cls(
            knowledge_point_id=value.kp_id,
            kp_code=value.kp_code,
            kp_name=value.kp_name,
        )


class DifficultyReportResponse(BaseModel):
    enforced: bool
    target: dict[str, int] | None
    actual: dict[str, int]
    satisfied: bool | None

    @classmethod
    def from_domain(cls, value: DifficultyReport) -> DifficultyReportResponse:
        target = (
            None
            if value.target is None
            else {
                difficulty.value: value.target[difficulty]
                for difficulty in _DIFFICULTY_ORDER
            }
        )
        return cls(
            enforced=value.enforced,
            target=target,
            actual={
                difficulty.value: value.actual[difficulty]
                for difficulty in _DIFFICULTY_ORDER
            },
            satisfied=value.satisfied,
        )


class BloomSubstitutionResponse(BaseModel):
    knowledge_point_id: UUID
    kp_code: str
    kp_name: str
    target_level: BloomLevel
    fallback_count: int

    @classmethod
    def from_domain(cls, value: BloomSubstitution) -> BloomSubstitutionResponse:
        return cls(
            knowledge_point_id=value.kp_id,
            kp_code=value.kp_code,
            kp_name=value.kp_name,
            target_level=value.target_level,
            fallback_count=value.fallback_count,
        )


class PoolStatsResponse(BaseModel):
    available: int
    shared: int
    personal: int
    excluded_recent: int

    @classmethod
    def from_domain(cls, value: PoolStats) -> PoolStatsResponse:
        return cls(
            available=value.available,
            shared=value.shared,
            personal=value.personal,
            excluded_recent=value.excluded_recent,
        )


class PaperReportResponse(BaseModel):
    strategy: PaperStrategy
    target_count: int
    actual_count: int
    shortfall: int
    offline_mode: bool
    kp_allocations: list[KpAllocationResponse]
    uncovered_kps: list[UncoveredPointResponse]
    difficulty: DifficultyReportResponse
    bloom_substitutions: list[BloomSubstitutionResponse]
    dedup_skipped: int
    pool: PoolStatsResponse
    warnings: list[str]

    @classmethod
    def from_domain(cls, report: PaperReport) -> PaperReportResponse:
        return cls(
            strategy=report.strategy,
            target_count=report.target_count,
            actual_count=report.actual_count,
            shortfall=report.shortfall,
            offline_mode=report.offline_mode,
            kp_allocations=[
                KpAllocationResponse.from_domain(item)
                for item in report.kp_allocations
            ],
            uncovered_kps=[
                UncoveredPointResponse.from_domain(item)
                for item in report.uncovered_kps
            ],
            difficulty=DifficultyReportResponse.from_domain(report.difficulty),
            bloom_substitutions=[
                BloomSubstitutionResponse.from_domain(item)
                for item in report.bloom_substitutions
            ],
            dedup_skipped=report.dedup_skipped,
            pool=PoolStatsResponse.from_domain(report.pool),
            warnings=list(report.warnings),
        )


class PaperPreviewResponse(BaseModel):
    subject: PaperSubjectResponse
    strategy: PaperStrategy
    total_count: int
    scope: PaperScopeResponse
    items: list[PaperPreviewItemResponse]
    report: PaperReportResponse

    @classmethod
    def from_view(cls, view: PaperPreviewView) -> PaperPreviewResponse:
        return cls(
            subject=PaperSubjectResponse(
                id=view.subject.id,
                code=view.subject.code,
                name=view.subject.name,
            ),
            strategy=view.strategy,
            total_count=view.total_count,
            scope=PaperScopeResponse(
                chapter_ids=list(view.scope.chapter_ids),
                knowledge_point_ids=list(view.scope.knowledge_point_ids),
                knowledge_point_count=view.scope.knowledge_point_count,
            ),
            items=[PaperPreviewItemResponse.from_view(item) for item in view.items],
            report=PaperReportResponse.from_domain(view.report),
        )


class WorkbookCreatedResponse(BaseModel):
    exercise_id: UUID
    source: str
    total_count: int
    item_count: int
    offline_mode: bool
    report: PaperReportResponse

    @classmethod
    def from_view(cls, view: WorkbookCreatedView) -> WorkbookCreatedResponse:
        return cls(
            exercise_id=view.exercise_id,
            source=view.source,
            total_count=view.total_count,
            item_count=view.item_count,
            offline_mode=view.offline_mode,
            report=PaperReportResponse.from_domain(view.report),
        )


class PaperCandidateItemResponse(BaseModel):
    question_id: UUID
    type: QuestionType
    stem: str
    options: list[PaperOptionResponse]
    difficulty: Difficulty
    bloom_level: BloomLevel
    knowledge_point_id: UUID
    knowledge_point_code: str
    knowledge_point_name: str
    source: CandidateSource

    @classmethod
    def from_view(
        cls, item: PaperCandidateItemView
    ) -> PaperCandidateItemResponse:
        return cls(
            question_id=item.question_id,
            type=item.type,
            stem=item.stem,
            options=[
                PaperOptionResponse(key=option.key, text=option.text)
                for option in item.options
            ],
            difficulty=item.difficulty,
            bloom_level=item.bloom_level,
            knowledge_point_id=item.knowledge_point_id,
            knowledge_point_code=item.knowledge_point_code,
            knowledge_point_name=item.knowledge_point_name,
            source=item.source,
        )


class PaperCandidatePageResponse(BaseModel):
    total: int
    page: int
    size: int
    items: list[PaperCandidateItemResponse]

    @classmethod
    def from_view(
        cls, page: PaperCandidatePageView
    ) -> PaperCandidatePageResponse:
        return cls(
            total=page.total,
            page=page.page,
            size=page.size,
            items=[
                PaperCandidateItemResponse.from_view(item)
                for item in page.items
            ],
        )


class SupplementPointCountResponse(BaseModel):
    knowledge_point_id: UUID
    kp_code: str
    kp_name: str
    count: int


class WorkbookSupplementResponse(BaseModel):
    task_id: UUID
    exercise_id: UUID
    requested_count: int
    status: TaskStatus
    queued: bool
    queue_position: int | None
    knowledge_points: list[SupplementPointCountResponse]
    difficulty: Difficulty
    question_counts: dict[str, int]

    @classmethod
    def from_view(
        cls, view: WorkbookSupplementCreatedView
    ) -> WorkbookSupplementResponse:
        return cls(
            task_id=view.task_id,
            exercise_id=view.exercise_id,
            requested_count=view.requested_count,
            status=view.status,
            queued=view.queued,
            queue_position=view.queue_position,
            knowledge_points=[
                SupplementPointCountResponse(
                    knowledge_point_id=item.knowledge_point_id,
                    kp_code=item.kp_code,
                    kp_name=item.kp_name,
                    count=item.count,
                )
                for item in view.knowledge_points
            ],
            difficulty=view.difficulty,
            question_counts=dict(view.question_counts),
        )
