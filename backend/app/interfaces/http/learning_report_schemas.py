"""学情看板 HTTP 响应模型。"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel

from app.application.learning_report_ports import (
    LearningReportScope,
    LearningReportSubjectView,
    LearningReportSummary,
    LearningReportView,
)
from app.domain.learning_report import (
    ActivityCalendar,
    ActivityDay,
    CalibrationTier,
    DifficultyCalibration,
    PeriodComparison,
    PeriodStats,
    TrendPoint,
    WeakPointMove,
    WeakPointMoves,
    WrongDigestion,
)


class LearningReportSubjectResponse(BaseModel):
    id: UUID
    name: str

    @classmethod
    def from_view(
        cls, value: LearningReportSubjectView
    ) -> LearningReportSubjectResponse:
        return cls(id=value.id, name=value.name)


class LearningReportScopeResponse(BaseModel):
    days: int
    window_start: date
    window_end: date
    subject: LearningReportSubjectResponse | None

    @classmethod
    def from_view(cls, value: LearningReportScope) -> LearningReportScopeResponse:
        return cls(
            days=value.days,
            window_start=value.window_start,
            window_end=value.window_end,
            subject=(
                None
                if value.subject is None
                else LearningReportSubjectResponse.from_view(value.subject)
            ),
        )


class LearningReportSummaryResponse(BaseModel):
    practice_days: int
    total_answered: int
    overall_correct_rate: float | None
    window_answered: int
    window_correct_rate: float | None
    today_answered: int
    streak_days: int

    @classmethod
    def from_view(cls, value: LearningReportSummary) -> LearningReportSummaryResponse:
        return cls(
            practice_days=value.practice_days,
            total_answered=value.total_answered,
            overall_correct_rate=value.overall_correct_rate,
            window_answered=value.window_answered,
            window_correct_rate=value.window_correct_rate,
            today_answered=value.today_answered,
            streak_days=value.streak_days,
        )


class LearningTrendPointResponse(BaseModel):
    date: date
    answered: int
    correct: int
    correct_rate: float | None

    @classmethod
    def from_view(cls, value: TrendPoint) -> LearningTrendPointResponse:
        return cls(
            date=value.date,
            answered=value.answered,
            correct=value.correct,
            correct_rate=value.correct_rate,
        )


class LearningTrendResponse(BaseModel):
    points: list[LearningTrendPointResponse]

    @classmethod
    def from_points(cls, points: tuple[TrendPoint, ...]) -> LearningTrendResponse:
        return cls(points=[LearningTrendPointResponse.from_view(point) for point in points])


class WrongDigestionResponse(BaseModel):
    active: int
    mastered: int
    removed: int
    total: int
    rate: float | None

    @classmethod
    def from_view(cls, value: WrongDigestion) -> WrongDigestionResponse:
        return cls(
            active=value.active,
            mastered=value.mastered,
            removed=value.removed,
            total=value.total,
            rate=value.rate,
        )


class CalibrationTierResponse(BaseModel):
    difficulty: str
    label: str
    target_rate: float
    actual_rate: float | None
    deviation: float | None
    answered: int

    @classmethod
    def from_view(cls, value: CalibrationTier) -> CalibrationTierResponse:
        return cls(
            difficulty=value.difficulty,
            label=value.label,
            target_rate=value.target_rate,
            actual_rate=value.actual_rate,
            deviation=value.deviation,
            answered=value.answered,
        )


class DifficultyCalibrationResponse(BaseModel):
    sample_count: int
    mean_abs_deviation: float | None
    tiers: list[CalibrationTierResponse]

    @classmethod
    def from_view(cls, value: DifficultyCalibration) -> DifficultyCalibrationResponse:
        return cls(
            sample_count=value.sample_count,
            mean_abs_deviation=value.mean_abs_deviation,
            tiers=[CalibrationTierResponse.from_view(tier) for tier in value.tiers],
        )


class PeriodStatsResponse(BaseModel):
    start: date
    end: date
    answered: int
    correct: int
    correct_rate: float | None
    active_days: int

    @classmethod
    def from_view(cls, value: PeriodStats) -> PeriodStatsResponse:
        return cls(
            start=value.start,
            end=value.end,
            answered=value.answered,
            correct=value.correct,
            correct_rate=value.correct_rate,
            active_days=value.active_days,
        )


class WeakPointMoveResponse(BaseModel):
    kp_code: str
    kp_name: str
    before: float
    after: float

    @classmethod
    def from_view(cls, value: WeakPointMove) -> WeakPointMoveResponse:
        return cls(
            kp_code=value.kp_code,
            kp_name=value.kp_name,
            before=value.before,
            after=value.after,
        )


class WeakPointsComparisonResponse(BaseModel):
    entered: list[WeakPointMoveResponse]
    exited: list[WeakPointMoveResponse]

    @classmethod
    def from_view(
        cls, value: WeakPointMoves
    ) -> WeakPointsComparisonResponse:
        return cls(
            entered=[
                WeakPointMoveResponse.from_view(item) for item in value.entered
            ],
            exited=[
                WeakPointMoveResponse.from_view(item) for item in value.exited
            ],
        )


class PeriodComparisonResponse(BaseModel):
    current: PeriodStatsResponse
    previous: PeriodStatsResponse
    mastery_delta: float | None
    weak_points: WeakPointsComparisonResponse

    @classmethod
    def from_view(cls, value: PeriodComparison) -> PeriodComparisonResponse:
        return cls(
            current=PeriodStatsResponse.from_view(value.current),
            previous=PeriodStatsResponse.from_view(value.previous),
            mastery_delta=value.mastery_delta,
            weak_points=WeakPointsComparisonResponse.from_view(
                value.weak_points
            ),
        )


class LearningReportResponse(BaseModel):
    scope: LearningReportScopeResponse
    summary: LearningReportSummaryResponse
    trend: LearningTrendResponse
    wrong_digestion: WrongDigestionResponse
    difficulty_calibration: DifficultyCalibrationResponse
    comparison: PeriodComparisonResponse

    @classmethod
    def from_view(cls, value: LearningReportView) -> LearningReportResponse:
        return cls(
            scope=LearningReportScopeResponse.from_view(value.scope),
            summary=LearningReportSummaryResponse.from_view(value.summary),
            trend=LearningTrendResponse.from_points(value.trend),
            wrong_digestion=WrongDigestionResponse.from_view(value.wrong_digestion),
            difficulty_calibration=DifficultyCalibrationResponse.from_view(
                value.difficulty_calibration
            ),
            comparison=PeriodComparisonResponse.from_view(value.comparison),
        )


class ActivityDayResponse(BaseModel):
    date: date
    answered: int
    correct_rate: float | None

    @classmethod
    def from_view(cls, value: ActivityDay) -> ActivityDayResponse:
        return cls(
            date=value.date,
            answered=value.answered,
            correct_rate=value.correct_rate,
        )


class LearningActivityResponse(BaseModel):
    start: date
    end: date
    days: list[ActivityDayResponse]
    total_answered: int
    active_days: int
    streak_days: int

    @classmethod
    def from_view(cls, value: ActivityCalendar) -> LearningActivityResponse:
        return cls(
            start=value.start,
            end=value.end,
            days=[ActivityDayResponse.from_view(day) for day in value.days],
            total_answered=value.total_answered,
            active_days=value.active_days,
            streak_days=value.streak_days,
        )
