from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest

from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.paper import (
    CandidateSource,
    PaperCandidate,
    PaperConstraints,
    PaperPointState,
    PaperStrategy,
    allocated_knowledge_point_ids,
    is_duplicate_candidate,
)
from app.domain.paper_supplement import (
    SupplementNotNeeded,
    SupplementPointGap,
    SupplementUnavailable,
    build_supplement_plan,
)
from app.domain.questions import QuestionType

CREATED = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)


def uid(value: int) -> UUID:
    return UUID(int=value)


def gap(
    value: int,
    count: int,
    *,
    code: str | None = None,
    name: str | None = None,
) -> SupplementPointGap:
    return SupplementPointGap(
        kp_id=uid(value),
        kp_code=code or f"kp.{value}",
        kp_name=name or f"考点 {value}",
        gap=count,
    )


def plan(
    *,
    target: int = 15,
    actual: int = 11,
    gaps: list[SupplementPointGap] | None = None,
    enforced: bool = False,
    target_difficulty: dict[Difficulty, int] | None = None,
    actual_difficulty: dict[Difficulty, int] | None = None,
):
    return build_supplement_plan(
        target_count=target,
        actual_count=actual,
        point_gaps=[gap(1, 0)] if gaps is None else gaps,
        difficulty_enforced=enforced,
        difficulty_target=target_difficulty,
        difficulty_actual=actual_difficulty,
    )


def test_round_robin_slots_follow_gap_descending() -> None:
    result = plan(
        target=10,
        actual=6,
        gaps=[gap(1, 5), gap(2, 3), gap(3, 2)],
    )
    assert result.requested_count == 4
    assert result.knowledge_point_ids == (uid(1), uid(2), uid(3), uid(1))
    assert [(item.kp_id, item.count) for item in result.knowledge_point_counts] == [
        (uid(1), 2),
        (uid(2), 1),
        (uid(3), 1),
    ]


def test_round_robin_respects_small_gaps_and_caps() -> None:
    result = plan(
        target=12,
        actual=8,
        gaps=[gap(1, 4), gap(2, 1), gap(3, 6)],
    )
    # 排序：考点3(6) → 考点1(4) → 考点2(1)；第 1 轮各 1，第 2 轮优先缺口更大的考点3
    assert result.knowledge_point_ids == (uid(3), uid(1), uid(2), uid(3))
    counts = {item.kp_id: item.count for item in result.knowledge_point_counts}
    assert counts == {uid(1): 1, uid(2): 1, uid(3): 2}

    second = plan(
        target=12,
        actual=8,
        gaps=[gap(1, 1), gap(2, 5), gap(3, 5)],
    )
    # 第 1 轮三个考点各 1，第 2 轮只剩考点2、3 可补（考点1 已满），第 4 题给考点2
    assert second.knowledge_point_ids == (uid(2), uid(3), uid(1), uid(2))


def test_fallback_round_robin_when_gaps_are_exhausted() -> None:
    result = plan(
        target=10,
        actual=5,
        gaps=[gap(1, 1), gap(2, 1), gap(3, 0)],
    )
    assert result.requested_count == 5
    assert result.knowledge_point_ids == (uid(1), uid(2), uid(1), uid(2), uid(3))
    counts = {item.kp_id: item.count for item in result.knowledge_point_counts}
    assert counts == {uid(1): 2, uid(2): 2, uid(3): 1}


def test_zero_gaps_still_fall_back_to_points() -> None:
    result = plan(target=7, actual=5, gaps=[gap(1, 0), gap(2, 0)])
    assert result.knowledge_point_ids == (uid(1), uid(2))
    assert [(item.kp_id, item.count) for item in result.knowledge_point_counts] == [
        (uid(1), 1),
        (uid(2), 1),
    ]


def test_duplicate_point_entries_merge_gaps() -> None:
    result = plan(
        target=9,
        actual=6,
        gaps=[gap(1, 1), gap(2, 0), gap(1, 2)],
    )
    assert result.knowledge_point_ids == (uid(1), uid(1), uid(1))
    assert [(item.kp_id, item.count) for item in result.knowledge_point_counts] == [
        (uid(1), 3)
    ]


def test_question_type_cycle_counts() -> None:
    four = plan(target=9, actual=5)
    assert four.question_counts == (
        (QuestionType.SINGLE_CHOICE, 1),
        (QuestionType.MULTIPLE_CHOICE, 1),
        (QuestionType.JUDGE, 1),
        (QuestionType.FILL_BLANK, 1),
    )
    seven = plan(target=10, actual=3)
    assert seven.question_counts == (
        (QuestionType.SINGLE_CHOICE, 1),
        (QuestionType.MULTIPLE_CHOICE, 1),
        (QuestionType.JUDGE, 1),
        (QuestionType.FILL_BLANK, 1),
        (QuestionType.CODE_FILL, 1),
        (QuestionType.SHORT_ANSWER, 1),
        (QuestionType.CODING, 1),
    )
    assert sum(count for _type, count in seven.question_counts) == 7


def test_only_requested_question_types_present_for_one_question() -> None:
    one = plan(target=5, actual=4)
    assert one.question_counts == ((QuestionType.SINGLE_CHOICE, 1),)


def test_difficulty_picks_largest_deficit() -> None:
    result = plan(
        target=15,
        actual=10,
        gaps=[gap(1, 5)],
        enforced=True,
        target_difficulty={
            Difficulty.BASIC: 8,
            Difficulty.INTERMEDIATE: 5,
            Difficulty.ADVANCED: 2,
        },
        actual_difficulty={
            Difficulty.BASIC: 6,
            Difficulty.INTERMEDIATE: 2,
            Difficulty.ADVANCED: 2,
        },
    )
    assert result.difficulty is Difficulty.INTERMEDIATE


def test_difficulty_tie_uses_basic_intermediate_advanced_order() -> None:
    result = plan(
        target=15,
        actual=12,
        enforced=True,
        target_difficulty={
            Difficulty.BASIC: 5,
            Difficulty.INTERMEDIATE: 5,
            Difficulty.ADVANCED: 5,
        },
        actual_difficulty={
            Difficulty.BASIC: 4,
            Difficulty.INTERMEDIATE: 4,
            Difficulty.ADVANCED: 4,
        },
    )
    assert result.difficulty is Difficulty.BASIC


def test_difficulty_defaults_to_basic_when_not_enforced_or_missing_report() -> None:
    unenforced = plan(enforced=False)
    assert unenforced.difficulty is Difficulty.BASIC
    missing = plan(
        enforced=True,
        target=15,
        actual=11,
        target_difficulty=None,
        actual_difficulty=None,
    )
    assert missing.difficulty is Difficulty.BASIC


def test_not_needed_and_unavailable_errors() -> None:
    with pytest.raises(SupplementNotNeeded) as not_needed:
        plan(target=15, actual=15)
    assert not_needed.value.code == "SUPPLEMENT_NOT_NEEDED"

    with pytest.raises(SupplementNotNeeded):
        plan(target=15, actual=18)

    with pytest.raises(SupplementUnavailable) as empty:
        plan(gaps=[])
    assert empty.value.code == "SUPPLEMENT_UNAVAILABLE"


def test_repeated_calls_use_prefix_of_slots() -> None:
    gaps = [gap(1, 3), gap(2, 2), gap(3, 4)]
    first = plan(target=15, actual=10, gaps=gaps)
    second = plan(target=15, actual=13, gaps=gaps)
    assert len(first.knowledge_point_ids) == 5
    assert second.knowledge_point_ids == first.knowledge_point_ids[:2]


def point(kp_id: UUID, *, order: int = 0) -> PaperPointState:
    return PaperPointState(
        kp_id=kp_id,
        kp_code=f"kp.{kp_id.int}",
        kp_name=f"考点 {kp_id.int}",
        subject_id=uid(900),
        subject_code="python",
        subject_name="Python 程序设计",
        subject_order=0,
        chapter_id=uid(910),
        chapter_code="ch01",
        chapter_name="循环",
        chapter_order=0,
        kp_order=order,
        bloom_levels=(BloomLevel.UNDERSTAND,),
    )


def test_allocated_points_keep_canonical_order_and_merge_boosted() -> None:
    points = [point(uid(3), order=2), point(uid(1), order=0), point(uid(2), order=1)]
    ids = allocated_knowledge_point_ids(
        points=points,
        constraints=PaperConstraints(total_count=10, scope_kp_ids=(uid(1),)),
        strategy=PaperStrategy.MASTERY_DRIVEN,
        prerequisite_links={uid(1): uid(3)},
    )
    assert ids == (uid(1), uid(3))

    gradient = allocated_knowledge_point_ids(
        points=points,
        constraints=PaperConstraints(total_count=10, scope_kp_ids=(uid(2), uid(1))),
        strategy=PaperStrategy.DIFFICULTY_GRADIENT,
    )
    assert gradient == (uid(1), uid(2))


def candidate(value: int, **overrides: object) -> PaperCandidate:
    data: dict[str, object] = {
        "question_id": uid(value),
        "primary_kp_id": uid(1),
        "difficulty": Difficulty.BASIC,
        "bloom_level": BloomLevel.UNDERSTAND,
        "normalized_stem_hash": f"hash-{value}",
        "embedding": None,
        "quality_score": 4.0,
        "created_at": CREATED,
        "source": CandidateSource.SHARED,
    }
    data.update(overrides)
    return PaperCandidate(**data)  # type: ignore[arg-type]


def test_is_duplicate_candidate_rules() -> None:
    base = candidate(1)
    assert is_duplicate_candidate(base, candidate(1))
    assert is_duplicate_candidate(base, candidate(2, normalized_stem_hash="hash-1"))
    assert not is_duplicate_candidate(base, candidate(2))

    similar = candidate(
        2,
        normalized_stem_hash="hash-other",
        embedding=(1.0, 0.0, 0.0),
    )
    same = candidate(
        3,
        normalized_stem_hash="hash-another",
        embedding=(1.0, 0.0, 0.0),
    )
    assert is_duplicate_candidate(similar, same)

    just_below = candidate(
        4,
        normalized_stem_hash="hash-fourth",
        embedding=(0.85, 0.0, 0.0),
    )
    reference = candidate(
        5,
        normalized_stem_hash="hash-fifth",
        embedding=(1.0, 0.0, 0.0),
    )
    assert is_duplicate_candidate(just_below, reference)


def test_point_counts_follow_first_slot_occurrence() -> None:
    result = plan(target=3, actual=0, gaps=[gap(1, 1), gap(2, 5)])
    assert result.knowledge_point_ids == (uid(2), uid(1), uid(2))
    assert [(item.kp_id, item.count) for item in result.knowledge_point_counts] == [
        (uid(2), 2),
        (uid(1), 1),
    ]


def test_question_type_sequence_cycles_in_fixed_order() -> None:
    result = plan(target=15, actual=9)
    assert result.question_type_sequence == (
        QuestionType.SINGLE_CHOICE,
        QuestionType.MULTIPLE_CHOICE,
        QuestionType.JUDGE,
        QuestionType.FILL_BLANK,
        QuestionType.CODE_FILL,
        QuestionType.SHORT_ANSWER,
    )
    assert result.question_counts == (
        (QuestionType.SINGLE_CHOICE, 1),
        (QuestionType.MULTIPLE_CHOICE, 1),
        (QuestionType.JUDGE, 1),
        (QuestionType.FILL_BLANK, 1),
        (QuestionType.CODE_FILL, 1),
        (QuestionType.SHORT_ANSWER, 1),
    )
