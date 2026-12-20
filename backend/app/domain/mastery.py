"""分层掌握度的纯 BKT 简化算法。"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from app.domain.knowledge import Difficulty
from app.domain.questions import QuestionType


@dataclass(frozen=True, slots=True)
class MasteryParams:
    p_init: float = 0.30
    p_transit: float = 0.15
    p_slip: float = 0.10
    window_n: int = 5
    window_decay: float = 0.85
    saturated_threshold: float = 0.80
    recommendation_threshold: float = 0.60
    attribution_threshold: float = 0.40
    lower_bound: float = 0.05
    upper_bound: float = 0.95

    def guess_rate(self, question_type: QuestionType) -> float:
        return {
            QuestionType.SINGLE_CHOICE: 0.25,
            QuestionType.MULTIPLE_CHOICE: 0.10,
            QuestionType.JUDGE: 0.50,
            QuestionType.FILL_BLANK: 0.05,
            QuestionType.CODE_FILL: 0.05,
        }.get(question_type, 0.05)

    def difficulty_weight(self, difficulty: Difficulty) -> float:
        return {
            Difficulty.BASIC: 0.8,
            Difficulty.INTERMEDIATE: 1.0,
            Difficulty.ADVANCED: 1.2,
        }[difficulty]

    def snapshot(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class MasteryObservation:
    question_type: QuestionType
    difficulty: Difficulty
    is_correct: bool


@dataclass(frozen=True, slots=True)
class MasteryUpdate:
    before: float
    after: float
    params_snapshot: dict[str, object]


def update_mastery(
    current_value: float,
    observation: MasteryObservation,
    params: MasteryParams | None = None,
) -> MasteryUpdate:
    settings = params or MasteryParams()
    before = _bounded(current_value, settings)
    guess = settings.guess_rate(observation.question_type)
    slip = settings.p_slip
    if observation.is_correct:
        denominator = before * (1 - slip) + (1 - before) * guess
        observed = before * (1 - slip) / denominator if denominator else before
        learned = observed + (1 - observed) * settings.p_transit * settings.difficulty_weight(
            observation.difficulty
        )
    else:
        denominator = before * slip + (1 - before) * (1 - guess)
        learned = before * slip / denominator if denominator else before
    return MasteryUpdate(
        before=before,
        after=_bounded(learned, settings),
        params_snapshot=settings.snapshot(),
    )


def calculate_window_rate(
    results: tuple[bool, ...] | list[bool],
    window_n: int = 5,
    decay: float = 0.85,
) -> float | None:
    selected = list(results)[:window_n]
    if not selected:
        return None
    weights = [decay**index for index in range(len(selected))]
    return (
        sum(
            weight
            for weight, correct in zip(weights, selected, strict=True)
            if correct
        )
        / sum(weights)
    )


def mastery_flags(
    value: float,
    params: MasteryParams | None = None,
) -> dict[str, bool]:
    settings = params or MasteryParams()
    return {
        "is_saturated": value >= settings.saturated_threshold,
        "is_recommendation_candidate": value < settings.recommendation_threshold,
        "is_attribution_candidate": value < settings.attribution_threshold,
    }


def _bounded(value: float, params: MasteryParams) -> float:
    return min(params.upper_bound, max(params.lower_bound, float(value)))
