"""今日学习计划：主导行动优先级与完成状态派生的纯函数。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.domain.generation import ExerciseSource

EXERCISE_SOURCE_LABELS: dict[str, str] = {
    ExerciseSource.GENERATION.value: "智能生成",
    ExerciseSource.VARIANT.value: "错题变式",
    ExerciseSource.WRONG_REVIEW.value: "错题复习",
    ExerciseSource.PRESET_PAPER.value: "预置练习册",
    ExerciseSource.RECOMMENDATION.value: "薄弱点专项",
    ExerciseSource.WORKBOOK.value: "自动组卷",
}

ONBOARDING_STEPS: tuple[tuple[str, str, str], ...] = (
    ("generate", "生成第一套练习", "/generate"),
    ("practice", "练习模式逐题作答并看错题解析", "/history"),
    ("review", "完成一次今日错题复习", "/wrong?tab=today"),
)


def exercise_source_label(source: str) -> str:
    return EXERCISE_SOURCE_LABELS.get(source, source)


class PrimaryAction(StrEnum):
    CONTINUE_EXERCISE = "continue_exercise"
    REVIEW_WRONG = "review_wrong"
    RECOMMENDATION = "recommendation"
    GENERATE = "generate"


@dataclass(frozen=True, slots=True)
class OngoingExercise:
    exercise_id: str
    subject_name: str
    source: str
    total: int
    answered: int
    remaining: int

    @property
    def source_label(self) -> str:
        return exercise_source_label(self.source)

    @property
    def title(self) -> str:
        return f"{self.subject_name} · {self.source_label}"


@dataclass(frozen=True, slots=True)
class WeakPointRef:
    kp_code: str
    kp_name: str
    path_label: str


@dataclass(frozen=True, slots=True)
class PrimaryStep:
    action: PrimaryAction
    label: str
    reason: str
    path: str
    exercise_id: str | None = None
    kp_code: str | None = None
    kp_name: str | None = None


@dataclass(frozen=True, slots=True)
class OnboardingStep:
    key: str
    title: str
    done: bool
    path: str


@dataclass(frozen=True, slots=True)
class OnboardingView:
    completed: bool
    steps: tuple[OnboardingStep, ...]


def decide_primary(
    ongoing: OngoingExercise | None,
    due_review_count: int,
    weak_point: WeakPointRef | None,
) -> PrimaryStep:
    """今日主导行动：进行中练习 → 今日到期复习 → 薄弱点推荐 → 智能出题。"""

    if ongoing is not None:
        return PrimaryStep(
            action=PrimaryAction.CONTINUE_EXERCISE,
            label="继续作答",
            reason=f"继续完成「{ongoing.title}」，还剩 {ongoing.remaining} 题",
            path=f"/exercises/{ongoing.exercise_id}",
            exercise_id=ongoing.exercise_id,
        )
    if due_review_count > 0:
        return PrimaryStep(
            action=PrimaryAction.REVIEW_WRONG,
            label="开始错题复习",
            reason=f"今天有 {due_review_count} 道错题到期待复习，先巩固错题",
            path="/wrong?tab=today",
        )
    if weak_point is not None:
        return PrimaryStep(
            action=PrimaryAction.RECOMMENDATION,
            label="生成薄弱点练习",
            reason=f"先补强薄弱考点「{weak_point.kp_name}」",
            path="/recommendations",
            kp_code=weak_point.kp_code,
            kp_name=weak_point.kp_name,
        )
    return PrimaryStep(
        action=PrimaryAction.GENERATE,
        label="开始自主练习",
        reason="按你的学情生成一组新练习",
        path="/generate",
    )


def derive_today_status(
    *, today_answered: int, goal_reached: bool, has_ongoing: bool
) -> str:
    if goal_reached:
        return "completed"
    if today_answered > 0 or has_ongoing:
        return "in_progress"
    return "not_started"


def build_onboarding(
    *,
    has_exercise: bool,
    practiced_in_practice_mode: bool,
    has_wrong_question: bool,
    completed_review: bool,
) -> OnboardingView:
    """新手三步完成态全部由真实记录推导，不落库。"""

    done = {
        "generate": has_exercise,
        "practice": practiced_in_practice_mode and has_wrong_question,
        "review": completed_review,
    }
    steps = tuple(
        OnboardingStep(key=key, title=title, done=done[key], path=path)
        for key, title, path in ONBOARDING_STEPS
    )
    return OnboardingView(
        completed=all(step.done for step in steps), steps=steps
    )
