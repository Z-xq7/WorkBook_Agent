from __future__ import annotations

import pytest

from app.domain.knowledge import Difficulty
from app.domain.mastery import (
    MasteryObservation,
    MasteryParams,
    calculate_window_rate,
    mastery_flags,
    update_mastery,
)
from app.domain.questions import QuestionType


def observation(
    correct: bool,
    *,
    question_type: QuestionType = QuestionType.SINGLE_CHOICE,
    difficulty: Difficulty = Difficulty.BASIC,
) -> MasteryObservation:
    return MasteryObservation(question_type, difficulty, correct)


def test_initial_value_is_point_three() -> None:
    assert MasteryParams().p_init == 0.30
    result = update_mastery(0.30, observation(True))
    assert result.before == 0.30
    assert result.after == pytest.approx(0.65393258, abs=1e-7)


def test_correct_and_wrong_hand_calculation() -> None:
    correct = update_mastery(0.30, observation(True))
    wrong = update_mastery(0.30, observation(False))
    assert correct.after == pytest.approx(0.65393258, abs=1e-7)
    assert wrong.after == pytest.approx(0.05405405, abs=1e-7)


def test_guess_rates_difficulty_weights_and_bounds() -> None:
    judge = update_mastery(0.30, observation(True, question_type=QuestionType.JUDGE))
    blank = update_mastery(
        0.30,
        observation(
            True,
            question_type=QuestionType.FILL_BLANK,
            difficulty=Difficulty.ADVANCED,
        ),
    )
    assert judge.after < blank.after
    wrong_boundary = update_mastery(
        0.05, observation(False, question_type=QuestionType.JUDGE)
    ).after
    assert wrong_boundary >= 0.05
    assert wrong_boundary <= 0.95
    assert update_mastery(
        0.95,
        observation(True, question_type=QuestionType.FILL_BLANK),
    ).after == pytest.approx(0.95, abs=1e-7)


def test_window_uses_latest_five_with_decay() -> None:
    results = (True, False, True, True, False, False)
    expected = sum(
        (0.85**index) * value
        for index, value in enumerate((True, False, True, True, False))
    ) / sum(0.85**index for index in range(5))
    assert calculate_window_rate(results, 5, 0.85) == pytest.approx(expected)
    assert calculate_window_rate((), 5, 0.85) is None


def test_threshold_boundaries_08_06_04_are_distinct() -> None:
    assert mastery_flags(0.8)["is_saturated"] is True
    assert mastery_flags(0.6)["is_recommendation_candidate"] is False
    assert mastery_flags(0.599)["is_recommendation_candidate"] is True
    assert mastery_flags(0.4)["is_attribution_candidate"] is False
    assert mastery_flags(0.399)["is_attribution_candidate"] is True
