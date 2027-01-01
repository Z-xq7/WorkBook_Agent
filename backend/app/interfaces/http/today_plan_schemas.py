"""今日学习计划 HTTP 响应模型。"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from app.application.today_plan_ports import TodayPlanView
from app.domain.today_plan import (
    OnboardingView,
    OngoingExercise,
    PrimaryStep,
    WeakPointRef,
)


class TodayPlanPrimaryResponse(BaseModel):
    action: str
    label: str
    reason: str
    path: str
    exercise_id: str | None
    kp_code: str | None
    kp_name: str | None

    @classmethod
    def from_primary(cls, value: PrimaryStep) -> TodayPlanPrimaryResponse:
        return cls(
            action=value.action.value,
            label=value.label,
            reason=value.reason,
            path=value.path,
            exercise_id=value.exercise_id,
            kp_code=value.kp_code,
            kp_name=value.kp_name,
        )


class TodayPlanOngoingResponse(BaseModel):
    exercise_id: str
    title: str
    subject_name: str
    source_label: str
    total: int
    answered: int
    remaining: int

    @classmethod
    def from_view(
        cls, value: OngoingExercise
    ) -> TodayPlanOngoingResponse:
        return cls(
            exercise_id=value.exercise_id,
            title=value.title,
            subject_name=value.subject_name,
            source_label=value.source_label,
            total=value.total,
            answered=value.answered,
            remaining=value.remaining,
        )


class TodayPlanWeakPointResponse(BaseModel):
    kp_code: str
    kp_name: str
    path_label: str

    @classmethod
    def from_view(
        cls, value: WeakPointRef
    ) -> TodayPlanWeakPointResponse:
        return cls(
            kp_code=value.kp_code,
            kp_name=value.kp_name,
            path_label=value.path_label,
        )


class OnboardingStepResponse(BaseModel):
    key: str
    title: str
    done: bool
    path: str


class OnboardingResponse(BaseModel):
    completed: bool
    steps: list[OnboardingStepResponse]

    @classmethod
    def from_view(cls, value: OnboardingView) -> OnboardingResponse:
        return cls(
            completed=value.completed,
            steps=[
                OnboardingStepResponse(
                    key=step.key,
                    title=step.title,
                    done=step.done,
                    path=step.path,
                )
                for step in value.steps
            ],
        )


class TodayPlanResponse(BaseModel):
    date: date
    primary: TodayPlanPrimaryResponse
    today_answered: int
    daily_goal: int
    goal_reached: bool
    streak_days: int
    due_review_count: int
    ongoing: TodayPlanOngoingResponse | None
    weak_point: TodayPlanWeakPointResponse | None
    status: str
    onboarding: OnboardingResponse

    @classmethod
    def from_view(cls, value: TodayPlanView) -> TodayPlanResponse:
        return cls(
            date=value.date,
            primary=TodayPlanPrimaryResponse.from_primary(value.primary),
            today_answered=value.today_answered,
            daily_goal=value.daily_goal,
            goal_reached=value.goal_reached,
            streak_days=value.streak_days,
            due_review_count=value.due_review_count,
            ongoing=(
                None
                if value.ongoing is None
                else TodayPlanOngoingResponse.from_view(value.ongoing)
            ),
            weak_point=(
                None
                if value.weak_point is None
                else TodayPlanWeakPointResponse.from_view(value.weak_point)
            ),
            status=value.status,
            onboarding=OnboardingResponse.from_view(value.onboarding),
        )
