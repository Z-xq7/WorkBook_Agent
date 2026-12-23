"""自动组卷的应用层契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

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


class WorkbookStore(Protocol):
    async def preview(
        self,
        *,
        user_id: UUID,
        command: PaperRequest,
        seed: int | None,
        now: datetime,
    ) -> PaperPreviewView: ...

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
