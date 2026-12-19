"""只读练习查询契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import ChoiceOption, QuestionType


class ExerciseNotFound(Exception):
    """练习不存在或不属于当前用户。"""

    code = "EXERCISE_NOT_FOUND"


@dataclass(frozen=True, slots=True)
class ExerciseSubjectView:
    id: UUID
    code: str
    name: str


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


@dataclass(frozen=True, slots=True)
class ExerciseDetailView:
    id: UUID
    subject: ExerciseSubjectView
    source: str
    status: str
    total_count: int
    started_at: datetime
    submitted_at: datetime | None
    items: tuple[ExerciseItemView, ...]


class ExerciseQueryStore(Protocol):
    async def get_for_user(
        self,
        exercise_id: UUID,
        user_id: UUID,
    ) -> ExerciseDetailView: ...
