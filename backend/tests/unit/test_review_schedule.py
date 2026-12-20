from datetime import date

from app.domain.review_schedule import (
    ReviewScheduleParams,
    WrongQuestionState,
    WrongStatus,
    apply_review_outcome,
    first_plan_date,
)


def test_default_interval_progression_and_two_correct_mastery() -> None:
    today = date(2026, 12, 15)
    assert first_plan_date(today) == date(2026, 12, 16)
    first = apply_review_outcome(
        WrongQuestionState(WrongStatus.ACTIVE, 1, 0, 0),
        is_correct=True,
        today=today,
    )
    assert first.status is WrongStatus.ACTIVE
    assert first.next_due_date == date(2026, 12, 18)
    second = apply_review_outcome(
        WrongQuestionState(WrongStatus.ACTIVE, 1, 1, 1),
        is_correct=True,
        today=today,
    )
    assert second.status is WrongStatus.MASTERED
    assert second.next_due_date is None


def test_wrong_review_resets_and_custom_intervals_are_respected() -> None:
    reset = apply_review_outcome(
        WrongQuestionState(WrongStatus.ACTIVE, 2, 1, 1),
        is_correct=False,
        today=date(2026, 12, 15),
    )
    assert reset.wrong_count == 3
    assert reset.consecutive_correct == 0
    assert reset.interval_round == 0
    assert reset.next_due_date == date(2026, 12, 16)
    custom = apply_review_outcome(
        WrongQuestionState(WrongStatus.ACTIVE, 1, 0, 0),
        is_correct=True,
        today=date(2026, 12, 15),
        params=ReviewScheduleParams((2, 5), 3),
    )
    assert custom.next_due_date == date(2026, 12, 20)
