"""只读练习详情的 HTTP 响应模型。"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.application.exercise_ports import (
    ExerciseCheckResultView,
    ExerciseDetailView,
    ExerciseHistoryPage,
    ExerciseResultView,
    PracticeCheckResultView,
    ReferenceGradeView,
    ReferencePointResultView,
    SubmittedAnswerView,
    WorkbookInfoView,
    WorkbookSupplementView,
)
from app.domain.exercise_mode import ExerciseMode
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import QuestionType


class ExerciseSubjectResponse(BaseModel):
    id: UUID
    code: str
    name: str


class ExerciseOptionResponse(BaseModel):
    key: str
    text: str


class PracticeCheckResultResponse(BaseModel):
    is_correct: bool
    score: float
    submitted_answer: SubmittedAnswerModel
    correct_answer: dict[str, object]
    analysis: str
    error_cause_hint: str
    duration_ms: int | None
    attribution: dict[str, object] | None = None

    @classmethod
    def from_view(cls, value: PracticeCheckResultView) -> PracticeCheckResultResponse:
        return cls(
            is_correct=value.is_correct,
            score=value.score,
            submitted_answer=SubmittedAnswerModel.from_view(value.submitted_answer),
            correct_answer=value.correct_answer,
            analysis=value.analysis,
            error_cause_hint=value.error_cause_hint,
            duration_ms=value.duration_ms,
            attribution=value.attribution,
        )


class PracticeCheckResponse(PracticeCheckResultResponse):
    item_id: UUID

    @classmethod
    def from_check_view(cls, value: ExerciseCheckResultView) -> PracticeCheckResponse:
        return cls(
            item_id=value.item_id,
            is_correct=value.is_correct,
            score=value.score,
            submitted_answer=SubmittedAnswerModel.from_view(value.submitted_answer),
            correct_answer=value.correct_answer,
            analysis=value.analysis,
            error_cause_hint=value.error_cause_hint,
            duration_ms=value.duration_ms,
            attribution=value.attribution,
        )


class ExerciseItemResponse(BaseModel):
    id: UUID
    seq: int
    question_id: UUID
    type: QuestionType
    stem: str
    options: list[ExerciseOptionResponse]
    difficulty: Difficulty
    bloom_level: BloomLevel
    knowledge_point_codes: list[str]
    primary_knowledge_point_code: str
    disclaimer: str
    draft_answer: SubmittedAnswerModel | None = None
    marked_for_review: bool = False
    draft_updated_at: datetime | None = None
    is_correct: bool | None = None
    duration_ms: int | None = None
    blank_count: int = 1
    paper_source: str | None = None
    check_result: PracticeCheckResultResponse | None = None


class WorkbookSupplementResponse(BaseModel):
    task_id: UUID
    status: str
    requested: int
    succeeded: int
    failed: int
    error_code: str | None
    error_message: str | None

    @classmethod
    def from_view(cls, value: WorkbookSupplementView) -> WorkbookSupplementResponse:
        return cls(
            task_id=value.task_id,
            status=value.status,
            requested=value.requested,
            succeeded=value.succeeded,
            failed=value.failed,
            error_code=value.error_code,
            error_message=value.error_message,
        )


class WorkbookInfoResponse(BaseModel):
    target_count: int
    shortfall: int
    active_supplement: WorkbookSupplementResponse | None
    last_supplement: WorkbookSupplementResponse | None

    @classmethod
    def from_view(cls, value: WorkbookInfoView) -> WorkbookInfoResponse:
        return cls(
            target_count=value.target_count,
            shortfall=value.shortfall,
            active_supplement=(
                None
                if value.active_supplement is None
                else WorkbookSupplementResponse.from_view(value.active_supplement)
            ),
            last_supplement=(
                None
                if value.last_supplement is None
                else WorkbookSupplementResponse.from_view(value.last_supplement)
            ),
        )


class ExerciseDetailResponse(BaseModel):
    id: UUID
    subject: ExerciseSubjectResponse
    source: str
    status: str
    total_count: int
    started_at: datetime
    submitted_at: datetime | None
    item_count: int
    items: list[ExerciseItemResponse]
    workbook: WorkbookInfoResponse | None = None
    mode: ExerciseMode = ExerciseMode.PRACTICE

    @classmethod
    def from_view(cls, value: ExerciseDetailView) -> ExerciseDetailResponse:
        return cls(
            id=value.id,
            subject=ExerciseSubjectResponse(
                id=value.subject.id,
                code=value.subject.code,
                name=value.subject.name,
            ),
            source=value.source,
            status=value.status,
            total_count=value.total_count,
            started_at=value.started_at,
            submitted_at=value.submitted_at,
            item_count=value.item_count,
            items=[
                ExerciseItemResponse(
                    id=item.id,
                    seq=item.seq,
                    question_id=item.question_id,
                    type=item.type,
                    stem=item.stem,
                    options=[
                        ExerciseOptionResponse(key=option.key, text=option.text)
                        for option in item.options
                    ],
                    difficulty=item.difficulty,
                    bloom_level=item.bloom_level,
                    knowledge_point_codes=list(item.knowledge_point_codes),
                    primary_knowledge_point_code=item.primary_knowledge_point_code,
                    disclaimer=item.disclaimer,
                    draft_answer=(
                        SubmittedAnswerModel.from_view(item.draft_answer)
                        if item.draft_answer is not None
                        else None
                    ),
                    marked_for_review=item.marked_for_review,
                    draft_updated_at=item.draft_updated_at,
                    is_correct=item.is_correct,
                    duration_ms=item.duration_ms,
                    blank_count=item.blank_count,
                    paper_source=item.paper_source,
                    check_result=(
                        PracticeCheckResultResponse.from_view(item.check_result)
                        if item.check_result is not None
                        else None
                    ),
                )
                for item in value.items
            ],
            workbook=(
                None if value.workbook is None else WorkbookInfoResponse.from_view(value.workbook)
            ),
            mode=value.mode,
        )


class SubmittedAnswerModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    keys: list[str] = Field(default_factory=list, max_length=20)
    judge_value: bool | None = None
    blanks: list[str] = Field(default_factory=list, max_length=20)
    text: str | None = Field(default=None, max_length=5000)

    @field_validator("keys")
    @classmethod
    def limit_key_length(cls, values: list[str]) -> list[str]:
        if any(len(value) > 8 for value in values):
            raise ValueError("选项键过长")
        return values

    @field_validator("blanks")
    @classmethod
    def limit_blank_length(cls, values: list[str]) -> list[str]:
        if any(len(value) > 1000 for value in values):
            raise ValueError("填空答案过长")
        return values

    @classmethod
    def from_view(cls, value: SubmittedAnswerView) -> SubmittedAnswerModel:
        return cls(
            keys=list(value.keys),
            judge_value=value.judge_value,
            blanks=list(value.blanks),
            text=value.text,
        )


class DraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: UUID
    answer: SubmittedAnswerModel
    marked_for_review: bool = False
    duration_ms: int | None = Field(default=None, ge=0)


class SubmitAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: UUID
    answer: SubmittedAnswerModel
    duration_ms: int | None = Field(default=None, ge=0)


class ExerciseModeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: ExerciseMode


class ExerciseModeResponse(BaseModel):
    exercise_id: UUID
    mode: ExerciseMode


class PracticeCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: SubmittedAnswerModel
    duration_ms: int | None = Field(default=None, ge=0)


class SubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: list[SubmitAnswerRequest] = Field(default_factory=list, max_length=100)


class DraftResponse(BaseModel):
    saved_at: datetime


class HistoryItemResponse(BaseModel):
    id: UUID
    subject: ExerciseSubjectResponse
    source: str
    status: str
    item_count: int
    answered_count: int
    correct_count: int | None
    started_at: datetime
    submitted_at: datetime | None


class HistoryResponse(BaseModel):
    items: list[HistoryItemResponse]
    total: int
    page: int
    size: int

    @classmethod
    def from_page(cls, value: ExerciseHistoryPage) -> HistoryResponse:
        return cls(
            items=[
                HistoryItemResponse(
                    id=item.id,
                    subject=ExerciseSubjectResponse(
                        id=item.subject.id,
                        code=item.subject.code,
                        name=item.subject.name,
                    ),
                    source=item.source,
                    status=item.status,
                    item_count=item.item_count,
                    answered_count=item.answered_count,
                    correct_count=item.correct_count,
                    started_at=item.started_at,
                    submitted_at=item.submitted_at,
                )
                for item in value.items
            ],
            total=value.total,
            page=value.page,
            size=value.size,
        )


class ReferencePointResultResponse(BaseModel):
    text: str
    hit: bool
    similarity: float

    @classmethod
    def from_view(cls, value: ReferencePointResultView) -> ReferencePointResultResponse:
        return cls(text=value.text, hit=value.hit, similarity=value.similarity)


class ReferenceGradeResponse(BaseModel):
    status: str
    score: int | None
    max_score: int
    pass_score: int
    points: list[ReferencePointResultResponse]
    reason: str | None
    error: str | None
    ai_notice: str

    @classmethod
    def from_view(cls, value: ReferenceGradeView) -> ReferenceGradeResponse:
        return cls(
            status=value.status,
            score=value.score,
            max_score=value.max_score,
            pass_score=value.pass_score,
            points=[ReferencePointResultResponse.from_view(point) for point in value.points],
            reason=value.reason,
            error=value.error,
            ai_notice=value.ai_notice,
        )


class ReferenceRetryResponse(BaseModel):
    retried: int
    reference_pending: int
    reference_failed: int


class ResultItemResponse(BaseModel):
    item_id: UUID
    question_id: UUID
    seq: int
    type: QuestionType
    stem: str
    options: list[ExerciseOptionResponse]
    submitted_answer: SubmittedAnswerModel
    is_correct: bool
    score: float
    correct_answer: dict[str, object]
    analysis: str
    error_cause_hint: str
    duration_ms: int | None
    attribution: dict[str, object] | None = None
    reference_grade: ReferenceGradeResponse | None = None


class ResultResponse(BaseModel):
    exercise_id: UUID
    subject: ExerciseSubjectResponse
    correct_count: int
    total: int
    started_at: datetime
    submitted_at: datetime
    items: list[ResultItemResponse]
    mastery_changes: list[dict[str, object]] = Field(default_factory=list)
    reference_pending: int = 0
    reference_failed: int = 0

    @classmethod
    def from_view(cls, value: ExerciseResultView) -> ResultResponse:
        return cls(
            exercise_id=value.exercise_id,
            subject=ExerciseSubjectResponse(
                id=value.subject.id,
                code=value.subject.code,
                name=value.subject.name,
            ),
            correct_count=value.correct_count,
            total=value.total,
            started_at=value.started_at,
            submitted_at=value.submitted_at,
            items=[
                ResultItemResponse(
                    item_id=item.item_id,
                    question_id=item.question_id,
                    seq=item.seq,
                    type=item.type,
                    stem=item.stem,
                    options=[
                        ExerciseOptionResponse(key=option.key, text=option.text)
                        for option in item.options
                    ],
                    submitted_answer=SubmittedAnswerModel(
                        keys=list(item.submitted_answer.keys),
                        judge_value=item.submitted_answer.judge_value,
                        blanks=list(item.submitted_answer.blanks),
                        text=item.submitted_answer.text,
                    ),
                    is_correct=item.is_correct,
                    score=item.score,
                    correct_answer=item.correct_answer,
                    analysis=item.analysis,
                    error_cause_hint=item.error_cause_hint,
                    duration_ms=item.duration_ms,
                    attribution=item.attribution,
                    reference_grade=(
                        None
                        if item.reference_grade is None
                        else ReferenceGradeResponse.from_view(item.reference_grade)
                    ),
                )
                for item in value.items
            ],
            mastery_changes=[
                {
                    "knowledge_point_id": str(change.knowledge_point_id),
                    "knowledge_point_code": change.knowledge_point_code,
                    "knowledge_point_name": change.knowledge_point_name,
                    "bloom_level": change.bloom_level.value,
                    "before_value": change.before_value,
                    "after_value": change.after_value,
                    "window_rate": change.window_rate,
                }
                for change in value.mastery_changes
            ],
            reference_pending=value.reference_pending,
            reference_failed=value.reference_failed,
        )


ExerciseItemResponse.model_rebuild()
