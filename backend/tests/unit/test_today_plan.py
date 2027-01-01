"""今日学习计划纯函数单测。"""

from __future__ import annotations

from app.domain.today_plan import (
    ONBOARDING_STEPS,
    OnboardingStep,
    OngoingExercise,
    PrimaryAction,
    WeakPointRef,
    build_onboarding,
    decide_primary,
    derive_today_status,
    exercise_source_label,
)


def test_decide_primary_follows_four_level_priority() -> None:
    ongoing = OngoingExercise(
        exercise_id="exercise-1",
        subject_name="Python 程序设计",
        source="generation",
        total=5,
        answered=2,
        remaining=3,
    )
    weak = WeakPointRef(kp_code="loops.for", kp_name="for 循环", path_label="攻当前")

    first = decide_primary(ongoing, 4, weak)
    assert first.action is PrimaryAction.CONTINUE_EXERCISE
    assert first.label == "继续作答"
    assert first.path == "/exercises/exercise-1"
    assert first.exercise_id == "exercise-1"
    assert "还剩 3 题" in first.reason
    assert "智能生成" in first.reason

    second = decide_primary(None, 4, weak)
    assert second.action is PrimaryAction.REVIEW_WRONG
    assert second.label == "开始错题复习"
    assert second.path == "/wrong?tab=today"
    assert "4 道错题" in second.reason
    assert second.exercise_id is None

    third = decide_primary(None, 0, weak)
    assert third.action is PrimaryAction.RECOMMENDATION
    assert third.label == "生成薄弱点练习"
    assert third.path == "/recommendations"
    assert third.kp_code == "loops.for"
    assert third.kp_name == "for 循环"
    assert "for 循环" in third.reason

    last = decide_primary(None, 0, None)
    assert last.action is PrimaryAction.GENERATE
    assert last.label == "开始自主练习"
    assert last.path == "/generate"
    assert last.kp_code is None


def test_ongoing_exercise_title_and_source_label() -> None:
    ongoing = OngoingExercise(
        exercise_id="e1",
        subject_name="Python 程序设计",
        source="preset_paper",
        total=10,
        answered=0,
        remaining=10,
    )
    assert ongoing.source_label == "预置练习册"
    assert ongoing.title == "Python 程序设计 · 预置练习册"
    assert exercise_source_label("unknown_source") == "unknown_source"


def test_derive_today_status() -> None:
    assert (
        derive_today_status(today_answered=0, goal_reached=False, has_ongoing=False)
        == "not_started"
    )
    assert (
        derive_today_status(today_answered=0, goal_reached=False, has_ongoing=True)
        == "in_progress"
    )
    assert (
        derive_today_status(today_answered=3, goal_reached=False, has_ongoing=False)
        == "in_progress"
    )
    assert (
        derive_today_status(today_answered=20, goal_reached=True, has_ongoing=True)
        == "completed"
    )


def test_build_onboarding_derives_steps_from_records() -> None:
    empty = build_onboarding(
        has_exercise=False,
        practiced_in_practice_mode=False,
        has_wrong_question=False,
        completed_review=False,
    )
    assert empty.completed is False
    assert [step.key for step in empty.steps] == [
        step[0] for step in ONBOARDING_STEPS
    ]
    assert all(isinstance(step, OnboardingStep) for step in empty.steps)
    assert all(step.done is False for step in empty.steps)
    assert empty.steps[0].path == "/generate"
    assert empty.steps[2].path == "/wrong?tab=today"

    # 练习步骤需要练习模式作答与错题同时成立。
    practiced_without_wrong = build_onboarding(
        has_exercise=True,
        practiced_in_practice_mode=True,
        has_wrong_question=False,
        completed_review=True,
    )
    assert [step.done for step in practiced_without_wrong.steps] == [
        True,
        False,
        True,
    ]
    assert practiced_without_wrong.completed is False

    done = build_onboarding(
        has_exercise=True,
        practiced_in_practice_mode=True,
        has_wrong_question=True,
        completed_review=True,
    )
    assert done.completed is True
    assert all(step.done for step in done.steps)
