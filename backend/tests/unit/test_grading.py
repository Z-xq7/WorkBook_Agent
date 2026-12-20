from __future__ import annotations

import pytest

from app.domain.grading import (
    GradingPolicy,
    SubmittedAnswer,
    UnsupportedGradingType,
    grade_question,
)
from app.domain.questions import QuestionType


def grade(
    question_type: QuestionType,
    answer: dict[str, object],
    submitted: SubmittedAnswer,
    *,
    policy: GradingPolicy | None = None,
) -> bool:
    return grade_question(
        question_type,
        {},
        answer,
        submitted,
        policy or GradingPolicy(),
    ).is_correct


def test_single_choice_ignores_key_order_and_rejects_missing_or_extra() -> None:
    expected = {"correct_keys": ["A"]}
    assert grade(QuestionType.SINGLE_CHOICE, expected, SubmittedAnswer(keys=("a", "A")))
    assert not grade(QuestionType.SINGLE_CHOICE, expected, SubmittedAnswer())
    assert not grade(
        QuestionType.SINGLE_CHOICE,
        expected,
        SubmittedAnswer(keys=("A", "B")),
    )


def test_multiple_choice_requires_exact_set_and_supports_future_partial_policy() -> None:
    answer = {"correct_keys": ["A", "C"]}
    assert grade(QuestionType.MULTIPLE_CHOICE, answer, SubmittedAnswer(keys=("C", "A")))
    partial = grade_question(
        QuestionType.MULTIPLE_CHOICE,
        {},
        answer,
        SubmittedAnswer(keys=("A",)),
        GradingPolicy(multiple_partial_credit=True),
    )
    assert partial.is_correct is False
    assert partial.score == 0.5
    wrong = grade(
        QuestionType.MULTIPLE_CHOICE,
        answer,
        SubmittedAnswer(keys=("A", "B")),
    )
    assert wrong is False


def test_judge_requires_exact_boolean() -> None:
    answer = {"judge_value": True}
    assert grade(QuestionType.JUDGE, answer, SubmittedAnswer(judge_value=True))
    assert not grade(QuestionType.JUDGE, answer, SubmittedAnswer(judge_value=False))
    assert not grade(QuestionType.JUDGE, answer, SubmittedAnswer())


def test_fill_blank_normalizes_nfkc_case_and_whitespace_per_blank() -> None:
    answer = {"blank_answers": [["Print", "输出"], ["Loop"]]}
    assert grade(
        QuestionType.FILL_BLANK,
        answer,
        SubmittedAnswer(blanks=("  ｐｒｉｎｔ  ", "loop")),
    )
    assert not grade(
        QuestionType.FILL_BLANK,
        answer,
        SubmittedAnswer(blanks=("输出",)),
    )


def test_code_fill_collapses_meaningless_whitespace_but_keeps_case() -> None:
    answer = {"blank_answers": [["if  x > 0:\n    return x"]]}
    assert grade(
        QuestionType.CODE_FILL,
        answer,
        SubmittedAnswer(blanks=("if x > 0: return x",)),
    )
    assert not grade(
        QuestionType.CODE_FILL,
        answer,
        SubmittedAnswer(blanks=("IF x > 0: return x",)),
    )


@pytest.mark.parametrize(
    "question_type",
    [
        QuestionType.SINGLE_CHOICE,
        QuestionType.MULTIPLE_CHOICE,
        QuestionType.JUDGE,
        QuestionType.FILL_BLANK,
        QuestionType.CODE_FILL,
    ],
)
def test_empty_answer_scores_zero_for_every_objective_type(
    question_type: QuestionType,
) -> None:
    result = grade_question(
        question_type,
        {},
        {"correct_keys": ["A"], "blank_answers": [["答案"]]},
        SubmittedAnswer(),
    )
    assert result.score == 0
    assert result.is_correct is False


def test_short_answer_is_explicitly_unsupported() -> None:
    with pytest.raises(UnsupportedGradingType):
        grade_question(
            QuestionType.SHORT_ANSWER,
            {},
            {"reference_points": ["要点"]},
            SubmittedAnswer(text="回答"),
        )
