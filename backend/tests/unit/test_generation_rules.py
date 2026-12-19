from __future__ import annotations

import pytest

from app.domain.generation import (
    ExerciseSource,
    ExerciseStatus,
    TaskStage,
    TaskStatus,
    TaskStepStatus,
    TaskType,
)
from app.domain.questions import (
    ScoreCardResult,
    ScoreCardScores,
    normalize_question_stem,
    scorecard_total,
)


def test_scorecard_uses_weighted_three_dimensions_and_four_point_boundary() -> None:
    boundary = ScoreCardResult(
        scores=ScoreCardScores(
            answer_correctness=4.0,
            solvability=4.0,
            kp_hit=4.0,
        )
    )
    assert scorecard_total(boundary) == pytest.approx(4.0)

    result = ScoreCardResult(
        scores=ScoreCardScores(
            answer_correctness=4.8,
            solvability=4.6,
            kp_hit=4.5,
        ),
        total=1.0,
    )
    assert scorecard_total(result) == pytest.approx(4.665)


def test_question_stem_normalization_ignores_case_space_and_regular_punctuation() -> None:
    assert normalize_question_stem("  以下何为 Break？ ") == normalize_question_stem(
        "以下何为break！"
    )


def test_question_stem_normalization_keeps_programming_operator_semantics() -> None:
    values = [
        normalize_question_stem("a = b"),
        normalize_question_stem("a == b"),
        normalize_question_stem("a < b"),
        normalize_question_stem("a && b"),
    ]
    assert len(set(values)) == 4


def test_generation_enums_match_persisted_contracts() -> None:
    assert [item.value for item in TaskType] == [
        "generate",
        "variant",
        "export",
        "reindex",
    ]
    assert [item.value for item in TaskStatus] == [
        "pending",
        "running",
        "succeeded",
        "partially_succeeded",
        "failed",
        "cancelled",
    ]
    assert [item.value for item in TaskStage] == [
        "retrieving",
        "generating",
        "validating",
        "persisting",
    ]
    assert [item.value for item in TaskStepStatus] == [
        "pending",
        "running",
        "passed",
        "retrying",
        "rejected",
        "failed",
    ]
    assert [item.value for item in ExerciseStatus] == [
        "preparing",
        "ongoing",
        "submitted",
        "abandoned",
    ]
    assert [item.value for item in ExerciseSource] == [
        "generation",
        "wrong_review",
        "workbook",
        "variant",
        "preset_paper",
        "recommendation",
    ]
