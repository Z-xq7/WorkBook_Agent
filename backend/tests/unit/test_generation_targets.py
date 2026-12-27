from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.application.generation_ports import (
    GenerationPointContext,
    GenerationScopeContext,
    GenerationTaskView,
)
from app.application.question_generation import QuestionGenerator
from app.domain.generation import TaskStatus, TaskType
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import QuestionType


def make_scope() -> GenerationScopeContext:
    return GenerationScopeContext(
        subject_id=uuid4(),
        subject_code="python",
        points=tuple(
            GenerationPointContext(
                id=uuid4(),
                code=code,
                name=f"{code} 名称",
                reference_difficulty=Difficulty.BASIC,
                bloom_levels=(BloomLevel.UNDERSTAND, BloomLevel.APPLY),
            )
            for code in ("loops.for", "loops.break")
        ),
    )


def make_task(
    question_counts: object,
    target: int,
    keywords: dict[str, object] | None = None,
) -> GenerationTaskView:
    now = datetime.now(UTC)
    params: dict[str, object] = {
        "subject_id": str(uuid4()),
        "knowledge_point_ids": [],
        "question_counts": question_counts,
        "difficulty": "basic",
        "bloom_levels": ["apply"],
    }
    if keywords:
        params.update(keywords)
    return GenerationTaskView(
        id=uuid4(),
        user_id=uuid4(),
        exercise_id=uuid4(),
        task_type=TaskType.GENERATE,
        task_group="group-1",
        status=TaskStatus.RUNNING,
        params=params,
        progress={"target": target},
        result=None,
        error_code=None,
        error_message=None,
        model="deepseek-flash",
        tokens_in=0,
        tokens_out=0,
        cached_tokens_in=0,
        cost_yuan=0.0,
        attempts=0,
        worker_id=None,
        heartbeat_at=None,
        timeout_at=None,
        created_at=now,
        started_at=None,
        finished_at=None,
    )


def build_targets(
    question_counts: object,
    target: int,
    keywords: dict[str, object] | None = None,
):
    generator = object.__new__(QuestionGenerator)
    return generator._build_targets(
        make_task(question_counts, target, keywords),
        make_scope(),
    )


def test_mixed_question_counts_expand_in_fixed_type_order() -> None:
    targets = build_targets(
        {"single_choice": 2, "judge": 1, "code_fill": 2},
        5,
    )

    assert [target.question_type for target in targets] == [
        QuestionType.SINGLE_CHOICE,
        QuestionType.SINGLE_CHOICE,
        QuestionType.JUDGE,
        QuestionType.CODE_FILL,
        QuestionType.CODE_FILL,
    ]
    assert [target.index for target in targets] == [1, 2, 3, 4, 5]
    assert [target.primary_point.code for target in targets] == [
        "loops.for",
        "loops.break",
        "loops.for",
        "loops.break",
        "loops.for",
    ]
    assert all(target.bloom_level is BloomLevel.APPLY for target in targets)


def test_all_seven_types_expand_in_requested_multiplicities() -> None:
    targets = build_targets(
        {
            "single_choice": 5,
            "multiple_choice": 3,
            "judge": 2,
            "fill_blank": 3,
            "code_fill": 2,
            "short_answer": 2,
            "coding": 2,
        },
        19,
    )

    assert [target.question_type for target in targets] == (
        [QuestionType.SINGLE_CHOICE] * 5
        + [QuestionType.MULTIPLE_CHOICE] * 3
        + [QuestionType.JUDGE] * 2
        + [QuestionType.FILL_BLANK] * 3
        + [QuestionType.CODE_FILL] * 2
        + [QuestionType.SHORT_ANSWER] * 2
        + [QuestionType.CODING] * 2
    )


def test_legacy_single_choice_only_task_still_parses() -> None:
    targets = build_targets({"single_choice": 3}, 3)

    assert [target.question_type for target in targets] == [
        QuestionType.SINGLE_CHOICE
    ] * 3


@pytest.mark.parametrize(
    "counts",
    [
        {"single_choice": 2},
        {"unknown_type": 5},
        {"single_choice": -1, "judge": 6},
        {"single_choice": True, "judge": 4},
        {"single_choice": 21},
        {},
        None,
    ],
)
def test_invalid_question_counts_raise_internal_error(counts: object) -> None:
    with pytest.raises(ValueError, match="生成任务"):
        build_targets(counts, 5)


def test_single_type_over_twenty_is_rejected_even_when_total_matches() -> None:
    with pytest.raises(ValueError, match="生成任务题型数量无效"):
        build_targets({"single_choice": 21}, 21)
