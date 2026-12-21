from __future__ import annotations

import pytest

from app.domain.knowledge import Difficulty
from app.domain.questions import QuestionType
from app.domain.variant import (
    VariantCause,
    VariantStepKind,
    VariantStrategy,
    build_variant_plan,
    default_variant_count,
    is_variant_type_supported,
)


def test_default_counts_and_strategies_follow_error_cause() -> None:
    assert default_variant_count(VariantCause.CONCEPT) == 3
    assert default_variant_count(VariantCause.REVIEW) == 3
    assert default_variant_count(VariantCause.CALCULATION) == 3
    assert default_variant_count(VariantCause.METHOD) == 2

    assert build_variant_plan(
        VariantCause.CONCEPT,
        count=None,
        difficulty=Difficulty.BASIC,
    ).strategy is VariantStrategy.CONTEXT_CHANGE
    assert build_variant_plan(
        VariantCause.REVIEW,
        count=None,
        difficulty=Difficulty.BASIC,
    ).strategy is VariantStrategy.STRUCTURE_HARDEN
    assert build_variant_plan(
        VariantCause.CALCULATION,
        count=None,
        difficulty=Difficulty.BASIC,
    ).strategy is VariantStrategy.DATA_REPLACE
    assert build_variant_plan(
        VariantCause.METHOD,
        count=None,
        difficulty=Difficulty.BASIC,
    ).strategy is VariantStrategy.SCAFFOLD


@pytest.mark.parametrize(
    ("cause", "count"),
    [
        (VariantCause.CONCEPT, None),
        (VariantCause.REVIEW, 1),
        (VariantCause.CALCULATION, 2),
        (VariantCause.CONCEPT, 3),
    ],
)
def test_regular_strategies_keep_original_difficulty(
    cause: VariantCause,
    count: int | None,
) -> None:
    plan = build_variant_plan(cause, count=count, difficulty=Difficulty.ADVANCED)

    assert plan.effective_count == (count or 3)
    assert [step.index for step in plan.steps] == list(
        range(1, plan.effective_count + 1)
    )
    assert all(step.kind is VariantStepKind.STANDARD for step in plan.steps)
    assert all(step.difficulty is Difficulty.ADVANCED for step in plan.steps)


def test_method_two_steps_choose_next_lower_then_original_difficulty() -> None:
    plan = build_variant_plan(
        VariantCause.METHOD,
        count=None,
        difficulty=Difficulty.ADVANCED,
    )

    assert plan.default_count == 2
    assert plan.effective_count == 2
    assert [step.kind for step in plan.steps] == [
        VariantStepKind.FOUNDATION,
        VariantStepKind.STANDARD,
    ]
    assert [step.difficulty for step in plan.steps] == [
        Difficulty.INTERMEDIATE,
        Difficulty.ADVANCED,
    ]


def test_method_three_steps_break_down_before_synthesis() -> None:
    plan = build_variant_plan(
        VariantCause.METHOD,
        count=3,
        difficulty=Difficulty.INTERMEDIATE,
    )

    assert [step.kind for step in plan.steps] == [
        VariantStepKind.FOUNDATION,
        VariantStepKind.DECOMPOSE,
        VariantStepKind.SYNTHESIS,
    ]
    assert [step.difficulty for step in plan.steps] == [
        Difficulty.BASIC,
        Difficulty.INTERMEDIATE,
        Difficulty.INTERMEDIATE,
    ]


def test_method_single_step_and_basic_floor_do_not_go_below_basic() -> None:
    single = build_variant_plan(
        VariantCause.METHOD,
        count=1,
        difficulty=Difficulty.ADVANCED,
    )
    basic = build_variant_plan(
        VariantCause.METHOD,
        count=2,
        difficulty=Difficulty.BASIC,
    )

    assert [step.kind for step in single.steps] == [VariantStepKind.FOUNDATION]
    assert single.steps[0].difficulty is Difficulty.INTERMEDIATE
    assert [step.difficulty for step in basic.steps] == [
        Difficulty.BASIC,
        Difficulty.BASIC,
    ]


@pytest.mark.parametrize("count", [0, 4, True])
def test_variant_count_outside_supported_range_is_rejected(count: int) -> None:
    with pytest.raises(ValueError, match="1 到 3"):
        build_variant_plan(
            VariantCause.CONCEPT,
            count=count,
            difficulty=Difficulty.BASIC,
        )


def test_only_five_objective_types_are_supported() -> None:
    assert is_variant_type_supported(QuestionType.SINGLE_CHOICE)
    assert is_variant_type_supported(QuestionType.MULTIPLE_CHOICE)
    assert is_variant_type_supported(QuestionType.JUDGE)
    assert is_variant_type_supported(QuestionType.FILL_BLANK)
    assert is_variant_type_supported(QuestionType.CODE_FILL)
    assert not is_variant_type_supported(QuestionType.SHORT_ANSWER)
