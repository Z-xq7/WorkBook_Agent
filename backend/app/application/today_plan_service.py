"""今日学习计划编排：首页任务卡、桌宠挂牌与助手学习计划共用同一口径。"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from app.application.auth_ports import Clock
from app.application.today_plan_ports import (
    TodayPlanSnapshot,
    TodayPlanStore,
    TodayPlanView,
)
from app.domain.today_plan import (
    PrimaryStep,
    build_onboarding,
    decide_primary,
    derive_today_status,
)


class _SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


def beijing_today(now: datetime) -> date:
    return (now.astimezone(UTC) + timedelta(hours=8)).date()


class TodayPlanService:
    def __init__(
        self, store: TodayPlanStore, clock: Clock | None = None
    ) -> None:
        self._store = store
        self._clock: Clock = clock or _SystemClock()

    async def get_plan(
        self, user_id: UUID, *, today: date | None = None
    ) -> TodayPlanView:
        target = today or beijing_today(self._clock.now())
        snapshot = await self._store.snapshot(user_id, target)
        return self.build_view(target, snapshot)

    def build_view(
        self, today: date, snapshot: TodayPlanSnapshot
    ) -> TodayPlanView:
        primary = decide_primary(
            snapshot.ongoing,
            snapshot.due_review_count,
            snapshot.weak_point,
        )
        goal_reached = (
            snapshot.daily_goal > 0
            and snapshot.today_answered >= snapshot.daily_goal
        )
        status = derive_today_status(
            today_answered=snapshot.today_answered,
            goal_reached=goal_reached,
            has_ongoing=snapshot.ongoing is not None,
        )
        onboarding = build_onboarding(
            has_exercise=snapshot.has_exercise,
            practiced_in_practice_mode=snapshot.practiced_in_practice_mode,
            has_wrong_question=snapshot.has_wrong_question,
            completed_review=snapshot.completed_review,
        )
        return TodayPlanView(
            date=today,
            primary=primary,
            today_answered=snapshot.today_answered,
            daily_goal=snapshot.daily_goal,
            goal_reached=goal_reached,
            streak_days=snapshot.streak_days,
            due_review_count=snapshot.due_review_count,
            ongoing=snapshot.ongoing,
            weak_point=snapshot.weak_point,
            status=status,
            onboarding=onboarding,
        )

    async def primary_step(self, user_id: UUID) -> PrimaryStep:
        """供助手学习计划复用今日主导行动。"""

        return (await self.get_plan(user_id)).primary
