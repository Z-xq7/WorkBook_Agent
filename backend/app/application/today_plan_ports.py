"""今日学习计划的应用层契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol
from uuid import UUID

from app.domain.today_plan import (
    OnboardingView,
    OngoingExercise,
    PrimaryStep,
    WeakPointRef,
)


@dataclass(frozen=True, slots=True)
class TodayPlanSnapshot:
    today_answered: int
    streak_days: int
    daily_goal: int
    due_review_count: int
    ongoing: OngoingExercise | None
    weak_point: WeakPointRef | None
    has_exercise: bool
    practiced_in_practice_mode: bool
    has_wrong_question: bool
    completed_review: bool


@dataclass(frozen=True, slots=True)
class TodayPlanView:
    date: date
    primary: PrimaryStep
    today_answered: int
    daily_goal: int
    goal_reached: bool
    streak_days: int
    due_review_count: int
    ongoing: OngoingExercise | None
    weak_point: WeakPointRef | None
    status: str
    onboarding: OnboardingView


class TodayPlanStore(Protocol):
    async def snapshot(self, user_id: UUID, today: date) -> TodayPlanSnapshot: ...
