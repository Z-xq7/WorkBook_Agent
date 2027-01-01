"""只读练习查询契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from app.domain.exercise_mode import ExerciseMode
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import ChoiceOption, QuestionType


class ExerciseNotFound(Exception):
    """练习不存在或不属于当前用户。"""

    code = "EXERCISE_NOT_FOUND"


class ExerciseStateInvalid(Exception):
    code = "EXERCISE_STATE_INVALID"


class ExerciseNotSubmitted(Exception):
    code = "EXERCISE_NOT_SUBMITTED"


class ExerciseInvalidAnswer(Exception):
    code = "EXERCISE_INVALID_ANSWER"


class PracticeCheckUnsupported(Exception):
    code = "EXERCISE_CHECK_UNSUPPORTED"
    message = "主观题不支持单题判定，请整卷提交后查看 AI 参考评分"

    def __init__(self, message: str | None = None) -> None:
        text = message or self.message
        super().__init__(text)
        self.message = text


@dataclass(frozen=True, slots=True)
class SubmittedAnswerView:
    keys: tuple[str, ...] = ()
    judge_value: bool | None = None
    blanks: tuple[str, ...] = ()
    text: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "keys": list(self.keys),
            "judge_value": self.judge_value,
            "blanks": list(self.blanks),
            "text": self.text,
        }

    def is_empty(self) -> bool:
        return (
            not any(key.strip() for key in self.keys)
            and self.judge_value is None
            and not any(value.strip() for value in self.blanks)
            and not (self.text or "").strip()
        )


@dataclass(frozen=True, slots=True)
class ExerciseSubjectView:
    id: UUID
    code: str
    name: str


@dataclass(frozen=True, slots=True)
class PracticeCheckResultView:
    is_correct: bool
    score: float
    submitted_answer: SubmittedAnswerView
    correct_answer: dict[str, object]
    analysis: str
    error_cause_hint: str
    duration_ms: int | None
    attribution: dict[str, object] | None = None


@dataclass(frozen=True, slots=True)
class ExerciseItemView:
    id: UUID
    seq: int
    question_id: UUID
    type: QuestionType
    stem: str
    options: tuple[ChoiceOption, ...]
    difficulty: Difficulty
    bloom_level: BloomLevel
    knowledge_point_codes: tuple[str, ...]
    primary_knowledge_point_code: str
    disclaimer: str
    draft_answer: SubmittedAnswerView | None = None
    marked_for_review: bool = False
    draft_updated_at: datetime | None = None
    is_correct: bool | None = None
    duration_ms: int | None = None
    blank_count: int = 1
    paper_source: str | None = None
    check_result: PracticeCheckResultView | None = None


@dataclass(frozen=True, slots=True)
class WorkbookSupplementView:
    task_id: UUID
    status: str
    requested: int
    succeeded: int
    failed: int
    error_code: str | None
    error_message: str | None


@dataclass(frozen=True, slots=True)
class WorkbookInfoView:
    target_count: int
    shortfall: int
    active_supplement: WorkbookSupplementView | None
    last_supplement: WorkbookSupplementView | None


@dataclass(frozen=True, slots=True)
class ExerciseDetailView:
    id: UUID
    subject: ExerciseSubjectView
    source: str
    status: str
    total_count: int
    started_at: datetime
    submitted_at: datetime | None
    item_count: int
    items: tuple[ExerciseItemView, ...]
    workbook: WorkbookInfoView | None = None
    mode: ExerciseMode = ExerciseMode.PRACTICE


@dataclass(frozen=True, slots=True)
class SaveDraftCommand:
    exercise_id: UUID
    item_id: UUID
    user_id: UUID
    answer: SubmittedAnswerView
    marked_for_review: bool
    duration_ms: int | None


@dataclass(frozen=True, slots=True)
class SubmitAnswerCommand:
    item_id: UUID
    answer: SubmittedAnswerView
    duration_ms: int | None


@dataclass(frozen=True, slots=True)
class SubmitExerciseCommand:
    exercise_id: UUID
    user_id: UUID
    idempotency_key: str
    request_hash: str
    answers: tuple[SubmitAnswerCommand, ...]


@dataclass(frozen=True, slots=True)
class PracticeCheckCommand:
    exercise_id: UUID
    item_id: UUID
    user_id: UUID
    answer: SubmittedAnswerView
    duration_ms: int | None


@dataclass(frozen=True, slots=True)
class ExerciseCheckResultView:
    item_id: UUID
    is_correct: bool
    score: float
    submitted_answer: SubmittedAnswerView
    correct_answer: dict[str, object]
    analysis: str
    error_cause_hint: str
    duration_ms: int | None
    attribution: dict[str, object] | None = None


@dataclass(frozen=True, slots=True)
class ExerciseHistoryItemView:
    id: UUID
    subject: ExerciseSubjectView
    source: str
    status: str
    item_count: int
    answered_count: int
    correct_count: int | None
    started_at: datetime
    submitted_at: datetime | None


@dataclass(frozen=True, slots=True)
class ExerciseHistoryPage:
    items: tuple[ExerciseHistoryItemView, ...]
    total: int
    page: int
    size: int


@dataclass(frozen=True, slots=True)
class ReferencePointResultView:
    text: str
    hit: bool
    similarity: float


@dataclass(frozen=True, slots=True)
class ReferenceGradeView:
    status: str
    score: int | None
    max_score: int
    pass_score: int
    points: tuple[ReferencePointResultView, ...]
    reason: str | None
    error: str | None
    ai_notice: str


@dataclass(frozen=True, slots=True)
class ExerciseResultItemView:
    item_id: UUID
    question_id: UUID
    seq: int
    type: QuestionType
    stem: str
    options: tuple[ChoiceOption, ...]
    submitted_answer: SubmittedAnswerView
    is_correct: bool
    score: float
    correct_answer: dict[str, object]
    analysis: str
    error_cause_hint: str
    duration_ms: int | None
    attribution: dict[str, object] | None = None
    reference_grade: ReferenceGradeView | None = None


@dataclass(frozen=True, slots=True)
class ExerciseResultView:
    exercise_id: UUID
    subject: ExerciseSubjectView
    correct_count: int
    total: int
    started_at: datetime
    submitted_at: datetime
    items: tuple[ExerciseResultItemView, ...]
    mastery_changes: tuple[MasteryChangeView, ...] = ()
    reference_pending: int = 0
    reference_failed: int = 0


@dataclass(frozen=True, slots=True)
class MasteryChangeView:
    knowledge_point_id: UUID
    knowledge_point_code: str
    knowledge_point_name: str
    bloom_level: BloomLevel
    before_value: float
    after_value: float
    window_rate: float


class ExerciseQueryStore(Protocol):
    async def get_for_user(
        self,
        exercise_id: UUID,
        user_id: UUID,
    ) -> ExerciseDetailView: ...

    async def save_draft(self, command: SaveDraftCommand) -> datetime: ...

    async def list_history(
        self,
        *,
        user_id: UUID,
        status: str | None,
        page: int,
        size: int,
        day: date | None = None,
    ) -> ExerciseHistoryPage: ...

    async def submit(self, command: SubmitExerciseCommand) -> ExerciseResultView: ...

    async def abandon(self, exercise_id: UUID, user_id: UUID) -> ExerciseDetailView: ...

    async def result(
        self,
        exercise_id: UUID,
        user_id: UUID,
    ) -> ExerciseResultView: ...

    async def retry_reference_grades(
        self,
        exercise_id: UUID,
        user_id: UUID,
    ) -> tuple[int, int, int]: ...

    async def set_mode(
        self,
        exercise_id: UUID,
        user_id: UUID,
        mode: ExerciseMode,
    ) -> ExerciseMode: ...

    async def check_item(
        self,
        command: PracticeCheckCommand,
    ) -> ExerciseCheckResultView: ...
