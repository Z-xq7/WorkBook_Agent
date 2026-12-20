"""错题间隔复习纯规则。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum


class WrongStatus(StrEnum):
    ACTIVE = "active"
    MASTERED = "mastered"
    REMOVED = "removed"


class ReviewPlanNotAvailable(Exception):
    code = "REVIEW_PLAN_NOT_AVAILABLE"


@dataclass(frozen=True, slots=True)
class ReviewScheduleParams:
    intervals: tuple[int, ...] = (1, 3, 7, 15)
    required_consecutive_correct: int = 2


@dataclass(frozen=True, slots=True)
class WrongQuestionState:
    status: WrongStatus
    wrong_count: int
    interval_round: int
    consecutive_correct: int


@dataclass(frozen=True, slots=True)
class ReviewOutcome:
    status: WrongStatus
    wrong_count: int
    interval_round: int
    consecutive_correct: int
    next_interval_days: int | None
    next_due_date: date | None


def first_plan_date(today: date, params: ReviewScheduleParams | None = None) -> date:
    settings = params or ReviewScheduleParams()
    return today + timedelta(days=settings.intervals[0])


def apply_review_outcome(
    state: WrongQuestionState,
    *,
    is_correct: bool,
    today: date,
    params: ReviewScheduleParams | None = None,
) -> ReviewOutcome:
    settings = params or ReviewScheduleParams()
    if not is_correct:
        return ReviewOutcome(
            status=WrongStatus.ACTIVE,
            wrong_count=state.wrong_count + 1,
            interval_round=0,
            consecutive_correct=0,
            next_interval_days=settings.intervals[0],
            next_due_date=first_plan_date(today, settings),
        )
    consecutive = state.consecutive_correct + 1
    if consecutive >= settings.required_consecutive_correct:
        return ReviewOutcome(
            status=WrongStatus.MASTERED,
            wrong_count=state.wrong_count,
            interval_round=state.interval_round + 1,
            consecutive_correct=consecutive,
            next_interval_days=None,
            next_due_date=None,
        )
    next_round = state.interval_round + 1
    index = min(next_round, len(settings.intervals) - 1)
    days = settings.intervals[index]
    return ReviewOutcome(
        status=WrongStatus.ACTIVE,
        wrong_count=state.wrong_count,
        interval_round=next_round,
        consecutive_correct=consecutive,
        next_interval_days=days,
        next_due_date=today + timedelta(days=days),
    )
