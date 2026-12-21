"""错因驱动变式的纯领域规则。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.domain.knowledge import Difficulty
from app.domain.questions import QuestionType


class VariantCause(StrEnum):
    CONCEPT = "concept"
    REVIEW = "review"
    CALCULATION = "calculation"
    METHOD = "method"


class VariantStrategy(StrEnum):
    CONTEXT_CHANGE = "context_change"
    STRUCTURE_HARDEN = "structure_harden"
    DATA_REPLACE = "data_replace"
    SCAFFOLD = "scaffold"


class VariantStepKind(StrEnum):
    STANDARD = "standard"
    FOUNDATION = "foundation"
    DECOMPOSE = "decompose"
    SYNTHESIS = "synthesis"


@dataclass(frozen=True, slots=True)
class VariantStep:
    index: int
    difficulty: Difficulty
    kind: VariantStepKind


@dataclass(frozen=True, slots=True)
class VariantPlan:
    cause: VariantCause
    strategy: VariantStrategy
    default_count: int
    effective_count: int
    steps: tuple[VariantStep, ...]


_STRATEGIES = {
    VariantCause.CONCEPT: VariantStrategy.CONTEXT_CHANGE,
    VariantCause.REVIEW: VariantStrategy.STRUCTURE_HARDEN,
    VariantCause.CALCULATION: VariantStrategy.DATA_REPLACE,
    VariantCause.METHOD: VariantStrategy.SCAFFOLD,
}

_SUPPORTED_TYPES = frozenset(
    {
        QuestionType.SINGLE_CHOICE,
        QuestionType.MULTIPLE_CHOICE,
        QuestionType.JUDGE,
        QuestionType.FILL_BLANK,
        QuestionType.CODE_FILL,
    }
)


def default_variant_count(cause: VariantCause) -> int:
    return 2 if cause is VariantCause.METHOD else 3


def lower_difficulty(difficulty: Difficulty) -> Difficulty:
    if difficulty is Difficulty.ADVANCED:
        return Difficulty.INTERMEDIATE
    if difficulty is Difficulty.INTERMEDIATE:
        return Difficulty.BASIC
    return Difficulty.BASIC


def build_variant_plan(
    cause: VariantCause,
    *,
    count: int | None,
    difficulty: Difficulty,
) -> VariantPlan:
    default_count = default_variant_count(cause)
    effective_count = default_count if count is None else count
    if (
        isinstance(effective_count, bool)
        or not isinstance(effective_count, int)
        or not 1 <= effective_count <= 3
    ):
        raise ValueError("变式题量必须在 1 到 3 之间")

    strategy = _STRATEGIES[cause]
    if cause is not VariantCause.METHOD:
        steps = tuple(
            VariantStep(
                index=index,
                difficulty=difficulty,
                kind=VariantStepKind.STANDARD,
            )
            for index in range(1, effective_count + 1)
        )
    else:
        foundation = VariantStep(
            index=1,
            difficulty=lower_difficulty(difficulty),
            kind=VariantStepKind.FOUNDATION,
        )
        if effective_count == 1:
            steps = (foundation,)
        elif effective_count == 2:
            steps = (
                foundation,
                VariantStep(
                    index=2,
                    difficulty=difficulty,
                    kind=VariantStepKind.STANDARD,
                ),
            )
        else:
            steps = (
                foundation,
                VariantStep(
                    index=2,
                    difficulty=difficulty,
                    kind=VariantStepKind.DECOMPOSE,
                ),
                VariantStep(
                    index=3,
                    difficulty=difficulty,
                    kind=VariantStepKind.SYNTHESIS,
                ),
            )
    return VariantPlan(
        cause=cause,
        strategy=strategy,
        default_count=default_count,
        effective_count=effective_count,
        steps=steps,
    )


def is_variant_type_supported(question_type: QuestionType) -> bool:
    return question_type in _SUPPORTED_TYPES
