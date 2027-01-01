"""学情看板的应用层契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol
from uuid import UUID

from app.domain.learning_report import (
    ActivityCalendar,
    DifficultyCalibration,
    PeriodComparison,
    TrendPoint,
    WrongDigestion,
)


class LearningReportSubjectNotFound(Exception):
    code = "SUBJECT_NOT_FOUND"

    def __init__(self, message: str = "课程不存在") -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True, slots=True)
class LearningReportSubjectView:
    id: UUID
    name: str


@dataclass(frozen=True, slots=True)
class LearningReportScope:
    days: int
    window_start: date
    window_end: date
    subject: LearningReportSubjectView | None


@dataclass(frozen=True, slots=True)
class LearningReportSummary:
    practice_days: int
    total_answered: int
    overall_correct_rate: float | None
    window_answered: int
    window_correct_rate: float | None
    today_answered: int
    streak_days: int


@dataclass(frozen=True, slots=True)
class LearningReportView:
    scope: LearningReportScope
    summary: LearningReportSummary
    trend: tuple[TrendPoint, ...]
    wrong_digestion: WrongDigestion
    difficulty_calibration: DifficultyCalibration
    comparison: PeriodComparison


class LearningReportStore(Protocol):
    async def report(
        self,
        user_id: UUID,
        subject_id: UUID | None,
        days: int,
        today: date,
    ) -> LearningReportView: ...

    async def activity(
        self,
        user_id: UUID,
        subject_id: UUID | None,
        today: date,
    ) -> ActivityCalendar: ...
