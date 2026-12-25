"""自动组卷的应用层契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.generation import TaskStatus
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.paper import (
    CandidateSource,
    PaperReport,
    PaperStrategy,
)
from app.domain.questions import ChoiceOption, QuestionType


class SubjectNotFound(Exception):
    code = "SUBJECT_NOT_FOUND"

    def __init__(self, message: str = "课程不存在或已停用") -> None:
        super().__init__(message)
        self.message = message


class PaperScopeInvalid(Exception):
    code = "PAPER_SCOPE_INVALID"

    def __init__(self, message: str = "所选组卷范围不存在、已停用或不属于该课程") -> None:
        super().__init__(message)
        self.message = message


class SupplementInProgress(Exception):
    code = "SUPPLEMENT_IN_PROGRESS"

    def __init__(
        self,
        message: str = "当前练习已有进行中的补题任务，请等待完成或取消后再试",
    ) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True, slots=True)
class PaperRequest:
    subject_id: UUID
    strategy: PaperStrategy
    total_count: int
    chapter_ids: tuple[UUID, ...]
    knowledge_point_ids: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class PaperSubjectView:
    id: UUID
    code: str
    name: str


@dataclass(frozen=True, slots=True)
class PaperScopeView:
    chapter_ids: tuple[UUID, ...]
    knowledge_point_ids: tuple[UUID, ...]
    knowledge_point_count: int


@dataclass(frozen=True, slots=True)
class PaperPreviewItemView:
    question_id: UUID
    seq: int
    type: QuestionType
    stem: str
    options: tuple[ChoiceOption, ...]
    difficulty: Difficulty
    bloom_level: BloomLevel
    knowledge_point_id: UUID
    knowledge_point_code: str
    knowledge_point_name: str
    source: CandidateSource


@dataclass(frozen=True, slots=True)
class PaperPreviewView:
    subject: PaperSubjectView
    strategy: PaperStrategy
    total_count: int
    scope: PaperScopeView
    items: tuple[PaperPreviewItemView, ...]
    report: PaperReport


@dataclass(frozen=True, slots=True)
class WorkbookCreatedView:
    exercise_id: UUID
    source: str
    total_count: int
    item_count: int
    offline_mode: bool
    report: PaperReport


@dataclass(frozen=True, slots=True)
class PaperCandidateItemView:
    question_id: UUID
    type: QuestionType
    stem: str
    options: tuple[ChoiceOption, ...]
    difficulty: Difficulty
    bloom_level: BloomLevel
    knowledge_point_id: UUID
    knowledge_point_code: str
    knowledge_point_name: str
    source: CandidateSource


@dataclass(frozen=True, slots=True)
class PaperCandidatePageView:
    total: int
    page: int
    size: int
    items: tuple[PaperCandidateItemView, ...]


@dataclass(frozen=True, slots=True)
class PaperCandidateFilter:
    knowledge_point_id: UUID | None = None
    difficulty: Difficulty | None = None
    question_type: QuestionType | None = None
    keyword: str | None = None
    page: int = 1
    size: int = 20


@dataclass(frozen=True, slots=True)
class SupplementPointCountView:
    knowledge_point_id: UUID
    kp_code: str
    kp_name: str
    count: int


@dataclass(frozen=True, slots=True)
class WorkbookSupplementCreatedView:
    task_id: UUID
    exercise_id: UUID
    requested_count: int
    status: TaskStatus
    queued: bool
    queue_position: int | None
    knowledge_points: tuple[SupplementPointCountView, ...]
    difficulty: Difficulty
    question_counts: dict[str, int]


class WorkbookStore(Protocol):
    async def preview(
        self,
        *,
        user_id: UUID,
        command: PaperRequest,
        seed: int | None,
        now: datetime,
    ) -> PaperPreviewView: ...

    async def preview_selection(
        self,
        *,
        user_id: UUID,
        command: PaperRequest,
        question_ids: tuple[UUID, ...],
        now: datetime,
    ) -> PaperPreviewView: ...

    async def list_candidates(
        self,
        *,
        user_id: UUID,
        command: PaperRequest,
        exclude_question_ids: tuple[UUID, ...],
        filters: PaperCandidateFilter,
        now: datetime,
    ) -> PaperCandidatePageView: ...

    async def create(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        request_hash: str,
        command: PaperRequest,
        question_ids: tuple[UUID, ...],
        selection_seed: int | None,
        now: datetime,
    ) -> WorkbookCreatedView: ...


class WorkbookSupplementStore(Protocol):
    async def create_supplement(
        self,
        *,
        user_id: UUID,
        exercise_id: UUID,
        idempotency_key: str,
        request_hash: str,
        model: str,
        global_limit: int,
        now: datetime,
    ) -> WorkbookSupplementCreatedView: ...
