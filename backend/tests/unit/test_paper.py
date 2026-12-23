from __future__ import annotations

import math
from datetime import UTC, datetime
from uuid import UUID

import pytest

from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.paper import (
    DEDUPE_COSINE_THRESHOLD,
    DEFAULT_DIFFICULTY_RATIO,
    DEFAULT_TOTAL_COUNT,
    MAX_KP_SHARE,
    POOL_RECENT_DAYS,
    TOTAL_COUNT_MAX,
    TOTAL_COUNT_MIN,
    WEAK_KP_DIFFICULTY_RATIO,
    WEAK_KP_THRESHOLD,
    CandidateSource,
    PaperCandidate,
    PaperConstraints,
    PaperPointState,
    PaperQuestionUnavailable,
    PaperSelectionInvalid,
    PaperStrategy,
    build_paper,
    evaluate_selection,
)

CREATED = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
DEFAULT_SUBJECT_ID = UUID(int=1)
DEFAULT_CHAPTER_ID = UUID(int=10)
DEFAULT_PRIMARY_KP_ID = UUID(int=100)


def uid(value: int) -> UUID:
    return UUID(int=value)


def make_point(
    *,
    kp_id: UUID,
    kp_code: str = "loops.for",
    kp_name: str = "for 循环",
    subject_id: UUID = DEFAULT_SUBJECT_ID,
    subject_code: str = "python",
    subject_name: str = "Python 程序设计",
    subject_order: int = 0,
    chapter_id: UUID = DEFAULT_CHAPTER_ID,
    chapter_code: str = "ch01",
    chapter_name: str = "循环结构",
    chapter_order: int = 0,
    kp_order: int = 0,
    bloom_levels: tuple[BloomLevel, ...] = (BloomLevel.UNDERSTAND,),
    masteries: dict[BloomLevel, float] | None = None,
    recent_correct: int = 0,
    recent_sample_count: int = 0,
) -> PaperPointState:
    return PaperPointState(
        kp_id=kp_id,
        kp_code=kp_code,
        kp_name=kp_name,
        subject_id=subject_id,
        subject_code=subject_code,
        subject_name=subject_name,
        subject_order=subject_order,
        chapter_id=chapter_id,
        chapter_code=chapter_code,
        chapter_name=chapter_name,
        chapter_order=chapter_order,
        kp_order=kp_order,
        bloom_levels=bloom_levels,
        masteries={} if masteries is None else masteries,
        recent_correct=recent_correct,
        recent_sample_count=recent_sample_count,
    )


def make_candidate(
    question_id: UUID,
    *,
    primary_kp_id: UUID = DEFAULT_PRIMARY_KP_ID,
    difficulty: Difficulty = Difficulty.BASIC,
    bloom_level: BloomLevel = BloomLevel.UNDERSTAND,
    stem_hash: str | None = None,
    embedding: tuple[float, ...] | None = None,
    quality_score: float | None = 4.0,
    created_at: datetime = CREATED,
    source: CandidateSource = CandidateSource.SHARED,
    recently_answered: bool = False,
) -> PaperCandidate:
    return PaperCandidate(
        question_id=question_id,
        primary_kp_id=primary_kp_id,
        difficulty=difficulty,
        bloom_level=bloom_level,
        normalized_stem_hash=stem_hash if stem_hash is not None else f"stem-{question_id}",
        embedding=embedding,
        quality_score=quality_score,
        created_at=created_at,
        source=source,
        recently_answered=recently_answered,
    )


def constraints(total_count: int, *scope: UUID) -> PaperConstraints:
    return PaperConstraints(total_count=total_count, scope_kp_ids=tuple(scope))


def allocation_by_kp(report) -> dict[UUID, object]:
    return {allocation.kp_id: allocation for allocation in report.kp_allocations}


def test_defaults_and_thresholds_match_design() -> None:
    assert TOTAL_COUNT_MIN == 5
    assert TOTAL_COUNT_MAX == 30
    assert DEFAULT_TOTAL_COUNT == 15
    assert DEFAULT_DIFFICULTY_RATIO == {
        Difficulty.BASIC: 0.50,
        Difficulty.INTERMEDIATE: 0.35,
        Difficulty.ADVANCED: 0.15,
    }
    assert WEAK_KP_DIFFICULTY_RATIO == {
        Difficulty.BASIC: 0.60,
        Difficulty.INTERMEDIATE: 0.25,
        Difficulty.ADVANCED: 0.15,
    }
    assert WEAK_KP_THRESHOLD == 0.60
    assert MAX_KP_SHARE == 0.40
    assert DEDUPE_COSINE_THRESHOLD == 0.85
    assert POOL_RECENT_DAYS == 30


def test_random_quotas_use_equal_weights_largest_remainder_and_cap() -> None:
    points = tuple(
        make_point(
            kp_id=uid(index),
            kp_code=f"kp.{index}",
            masteries={BloomLevel.UNDERSTAND: value},
            chapter_order=index,
            kp_order=index,
        )
        for index, value in enumerate((0.2, 0.5, 0.9), start=1)
    )
    candidates = tuple(
        make_candidate(
            uid(1000 + kp_index * 100 + item),
            primary_kp_id=uid(kp_index),
            difficulty=Difficulty.BASIC,
        )
        for kp_index in (1, 2, 3)
        for item in range(1, 7)
    )

    plan = build_paper(
        points=points,
        candidates=candidates,
        constraints=constraints(5, uid(1), uid(2), uid(3)),
        strategy=PaperStrategy.RANDOM,
        seed=11,
    )

    quotas = {allocation.kp_id: allocation.quota for allocation in plan.report.kp_allocations}
    assert quotas == {uid(1): 2, uid(2): 2, uid(3): 1}
    assert all(allocation.weight == 1.0 for allocation in plan.report.kp_allocations)
    assert plan.report.actual_count == 5
    assert plan.seed == 11


def test_quota_cap_adapts_for_one_and_two_points() -> None:
    one = make_point(kp_id=uid(1), masteries={BloomLevel.UNDERSTAND: 0.5})
    one_plan = build_paper(
        points=[one],
        candidates=(),
        constraints=constraints(15, uid(1)),
        strategy=PaperStrategy.DIFFICULTY_GRADIENT,
    )
    assert one_plan.report.kp_allocations[0].quota == 15

    points = [
        make_point(
            kp_id=uid(1),
            kp_order=0,
            chapter_order=0,
            masteries={BloomLevel.UNDERSTAND: 0.5},
        ),
        make_point(
            kp_id=uid(2),
            kp_order=1,
            chapter_order=0,
            masteries={BloomLevel.UNDERSTAND: 0.5},
        ),
    ]
    two_plan = build_paper(
        points=points,
        candidates=(),
        constraints=constraints(15, uid(1), uid(2)),
        strategy=PaperStrategy.DIFFICULTY_GRADIENT,
    )
    assert [allocation.quota for allocation in two_plan.report.kp_allocations] == [8, 7]


def test_mastery_weight_formula_and_prerequisite_boost() -> None:
    points = [
        make_point(
            kp_id=uid(1),
            kp_order=0,
            chapter_order=0,
            masteries={BloomLevel.UNDERSTAND: 0.5},
            recent_correct=3,
            recent_sample_count=5,
        ),
        make_point(
            kp_id=uid(2),
            kp_code="loops.while",
            kp_order=1,
            chapter_order=0,
            masteries={BloomLevel.UNDERSTAND: 0.7},
        ),
    ]
    plan = build_paper(
        points=points,
        candidates=(),
        constraints=constraints(15, uid(1), uid(2)),
        strategy=PaperStrategy.MASTERY_DRIVEN,
        prerequisite_links={uid(1): uid(2)},
    )

    allocations = allocation_by_kp(plan.report)
    assert allocations[uid(1)].weight == 0.4243
    assert allocations[uid(1)].prerequisite_boosted is False
    assert allocations[uid(2)].weight == 0.2465
    assert allocations[uid(2)].prerequisite_boosted is True
    assert allocations[uid(1)].quota == 8
    assert allocations[uid(2)].quota == 7


def test_mastery_driven_weak_difficulty_ratio_and_bloom_fallback() -> None:
    point = make_point(
        kp_id=uid(1),
        bloom_levels=(BloomLevel.REMEMBER, BloomLevel.UNDERSTAND),
        masteries={BloomLevel.REMEMBER: 0.85, BloomLevel.UNDERSTAND: 0.30},
    )
    candidates = [
        make_candidate(uid(1), primary_kp_id=uid(1), bloom_level=BloomLevel.REMEMBER),
        make_candidate(uid(2), primary_kp_id=uid(1), bloom_level=BloomLevel.REMEMBER),
        *(
            make_candidate(
                uid(10 + index),
                primary_kp_id=uid(1),
                bloom_level=BloomLevel.UNDERSTAND,
            )
            for index in range(4)
        ),
        make_candidate(
            uid(30),
            primary_kp_id=uid(1),
            difficulty=Difficulty.INTERMEDIATE,
            bloom_level=BloomLevel.UNDERSTAND,
        ),
        make_candidate(
            uid(31),
            primary_kp_id=uid(1),
            difficulty=Difficulty.INTERMEDIATE,
            bloom_level=BloomLevel.UNDERSTAND,
        ),
        make_candidate(
            uid(32),
            primary_kp_id=uid(1),
            difficulty=Difficulty.INTERMEDIATE,
            bloom_level=BloomLevel.REMEMBER,
        ),
        make_candidate(
            uid(40),
            primary_kp_id=uid(1),
            difficulty=Difficulty.ADVANCED,
            bloom_level=BloomLevel.UNDERSTAND,
        ),
        make_candidate(
            uid(41),
            primary_kp_id=uid(1),
            difficulty=Difficulty.ADVANCED,
            bloom_level=BloomLevel.UNDERSTAND,
        ),
    ]

    plan = build_paper(
        points=[point],
        candidates=candidates,
        constraints=constraints(10, uid(1)),
        strategy=PaperStrategy.MASTERY_DRIVEN,
    )

    assert plan.report.difficulty.target == {
        Difficulty.BASIC: 6,
        Difficulty.INTERMEDIATE: 3,
        Difficulty.ADVANCED: 1,
    }
    assert plan.report.difficulty.actual == {
        Difficulty.BASIC: 6,
        Difficulty.INTERMEDIATE: 3,
        Difficulty.ADVANCED: 1,
    }
    assert plan.report.difficulty.satisfied is True
    # 题序按设计 4.8：难度升序后按 Bloom 升序（记忆先于理解）。
    assert [item.question_id for item in plan.items] == [
        uid(1),
        uid(2),
        uid(10),
        uid(11),
        uid(12),
        uid(13),
        uid(32),
        uid(30),
        uid(31),
        uid(40),
    ]
    assert plan.report.bloom_substitutions == (
        plan.report.bloom_substitutions[0],
    )
    substitution = plan.report.bloom_substitutions[0]
    assert substitution.kp_id == uid(1)
    assert substitution.target_level is BloomLevel.UNDERSTAND
    assert substitution.fallback_count == 3
    assert plan.report.warnings == (
        "部分考点目标层次题目不足，已用其他层次补足。",
    )


def test_weak_threshold_boundary_uses_default_ratio_at_exactly_sixty() -> None:
    for overall, expected in (
        (
            0.60,
            {
                Difficulty.BASIC: 5,
                Difficulty.INTERMEDIATE: 4,
                Difficulty.ADVANCED: 1,
            },
        ),
        (
            0.59,
            {
                Difficulty.BASIC: 6,
                Difficulty.INTERMEDIATE: 3,
                Difficulty.ADVANCED: 1,
            },
        ),
    ):
        point = make_point(kp_id=uid(1), masteries={BloomLevel.UNDERSTAND: overall})
        plan = build_paper(
            points=[point],
            candidates=(),
            constraints=constraints(10, uid(1)),
            strategy=PaperStrategy.MASTERY_DRIVEN,
        )
        assert plan.report.difficulty.target == expected


def test_mastery_driven_fills_kp_quota_then_overflows_and_reports_gaps() -> None:
    points = [
        make_point(
            kp_id=uid(1),
            kp_order=0,
            chapter_order=0,
            masteries={BloomLevel.UNDERSTAND: 0.5},
        ),
        make_point(
            kp_id=uid(2),
            kp_code="loops.while",
            kp_order=1,
            chapter_order=0,
            masteries={BloomLevel.UNDERSTAND: 0.5},
        ),
    ]
    candidates = [
        *(
            make_candidate(uid(1 + index), primary_kp_id=uid(1))
            for index in range(9)
        ),
        *(
            make_candidate(uid(21 + index), primary_kp_id=uid(2))
            for index in range(3)
        ),
    ]

    plan = build_paper(
        points=points,
        candidates=candidates,
        constraints=constraints(15, uid(1), uid(2)),
        strategy=PaperStrategy.MASTERY_DRIVEN,
    )

    allocations = allocation_by_kp(plan.report)
    assert allocations[uid(1)].quota == 8
    assert allocations[uid(1)].actual == 9
    assert allocations[uid(1)].gap == 0
    assert allocations[uid(2)].quota == 7
    assert allocations[uid(2)].actual == 3
    assert allocations[uid(2)].gap == 4
    assert plan.report.actual_count == 12
    assert plan.report.shortfall == 3
    assert plan.report.difficulty.actual == {
        Difficulty.BASIC: 12,
        Difficulty.INTERMEDIATE: 0,
        Difficulty.ADVANCED: 0,
    }
    assert plan.report.difficulty.target == {
        Difficulty.BASIC: 9,
        Difficulty.INTERMEDIATE: 4,
        Difficulty.ADVANCED: 2,
    }
    assert plan.report.difficulty.satisfied is False
    assert plan.report.warnings == (
        "题量缺口：目标 15 题，当前题库只能组出 12 题。",
        "难度配比未达标：基础 12 题（目标 9 题）、提高 0 题（目标 4 题）、综合 0 题（目标 2 题）。",
    )
    assert [item.question_id for item in plan.items] == [
        *[uid(1 + index) for index in range(9)],
        uid(21),
        uid(22),
        uid(23),
    ]


def test_prerequisite_boost_adds_out_of_scope_point_and_orders_before_successor() -> None:
    points = [
        make_point(
            kp_id=uid(2),
            kp_code="loops.while",
            kp_name="while 循环",
            chapter_code="ch00",
            chapter_name="循环入门",
            chapter_order=0,
            kp_order=0,
            masteries={BloomLevel.UNDERSTAND: 0.5},
        ),
        make_point(
            kp_id=uid(1),
            kp_code="loops.for",
            kp_name="for 循环",
            chapter_code="ch01",
            chapter_name="循环结构",
            chapter_order=1,
            kp_order=1,
            masteries={BloomLevel.UNDERSTAND: 0.5},
        ),
    ]
    candidates = [
        make_candidate(uid(1), primary_kp_id=uid(1)),
        make_candidate(uid(2), primary_kp_id=uid(1)),
        make_candidate(
            uid(3), primary_kp_id=uid(1), difficulty=Difficulty.INTERMEDIATE
        ),
        make_candidate(uid(11), primary_kp_id=uid(2)),
        make_candidate(
            uid(12), primary_kp_id=uid(2), difficulty=Difficulty.INTERMEDIATE
        ),
    ]
    constraints_value = constraints(5, uid(2))

    plan = build_paper(
        points=points,
        candidates=candidates,
        constraints=constraints_value,
        strategy=PaperStrategy.MASTERY_DRIVEN,
        prerequisite_links={uid(2): uid(1)},
        relations=[(uid(1), uid(2))],
    )

    allocations = allocation_by_kp(plan.report)
    assert allocations[uid(1)].in_scope is False
    assert allocations[uid(1)].prerequisite_boosted is True
    assert allocations[uid(1)].quota == 3
    assert allocations[uid(1)].actual == 3
    assert allocations[uid(2)].in_scope is True
    assert allocations[uid(2)].prerequisite_boosted is False
    assert allocations[uid(2)].quota == 2
    assert allocations[uid(2)].actual == 2
    assert [item.question_id for item in plan.items] == [
        uid(1),
        uid(2),
        uid(3),
        uid(11),
        uid(12),
    ]
    assert [item.primary_kp_id for item in plan.items] == [
        uid(1),
        uid(1),
        uid(1),
        uid(2),
        uid(2),
    ]
    assert plan.report.uncovered_kps == ()
    assert plan.report.warnings == ()
    assert plan.report.dedup_skipped == 0

    confirmed = evaluate_selection(
        points=points,
        candidates=candidates,
        constraints=constraints_value,
        selected_question_ids=tuple(item.question_id for item in plan.items),
        strategy=PaperStrategy.MASTERY_DRIVEN,
        prerequisite_links={uid(2): uid(1)},
    )
    assert confirmed == plan.report


def test_difficulty_gradient_ignores_mastery_and_uses_default_ratio_and_bloom_order() -> None:
    points = [
        make_point(
            kp_id=uid(1),
            kp_order=0,
            masteries={BloomLevel.UNDERSTAND: 0.2},
        ),
        make_point(
            kp_id=uid(2),
            kp_code="loops.while",
            kp_order=1,
            masteries={BloomLevel.UNDERSTAND: 0.9},
        ),
        make_point(
            kp_id=uid(3),
            kp_code="loops.nested",
            chapter_order=2,
            kp_order=2,
            masteries={BloomLevel.UNDERSTAND: 0.1},
        ),
    ]
    candidates = [
        make_candidate(
            uid(1),
            primary_kp_id=uid(1),
            bloom_level=BloomLevel.UNDERSTAND,
        ),
        make_candidate(
            uid(2),
            primary_kp_id=uid(1),
            bloom_level=BloomLevel.REMEMBER,
        ),
        make_candidate(
            uid(3),
            primary_kp_id=uid(1),
            bloom_level=BloomLevel.REMEMBER,
        ),
        make_candidate(
            uid(4),
            primary_kp_id=uid(1),
            difficulty=Difficulty.INTERMEDIATE,
            bloom_level=BloomLevel.REMEMBER,
        ),
        make_candidate(uid(11), primary_kp_id=uid(2)),
        make_candidate(
            uid(12),
            primary_kp_id=uid(2),
            difficulty=Difficulty.INTERMEDIATE,
            bloom_level=BloomLevel.REMEMBER,
        ),
        make_candidate(uid(21), primary_kp_id=uid(3)),
    ]

    plan = build_paper(
        points=points,
        candidates=candidates,
        constraints=constraints(5, uid(1), uid(2)),
        strategy=PaperStrategy.DIFFICULTY_GRADIENT,
        prerequisite_links={uid(1): uid(3)},
    )

    allocations = allocation_by_kp(plan.report)
    assert set(allocations) == {uid(1), uid(2)}
    assert allocations[uid(1)].quota == 3
    assert allocations[uid(2)].quota == 2
    assert allocations[uid(1)].prerequisite_boosted is False
    assert all(allocation.weight == 1.0 for allocation in plan.report.kp_allocations)
    assert plan.report.difficulty.target == {
        Difficulty.BASIC: 3,
        Difficulty.INTERMEDIATE: 2,
        Difficulty.ADVANCED: 0,
    }
    assert plan.report.difficulty.satisfied is True
    assert plan.report.bloom_substitutions == ()
    assert plan.seed is None
    # 难度梯度策略不读掌握度、不并入前驱；层次按 Bloom 顺序（记忆先于理解）。
    assert [item.question_id for item in plan.items] == [
        uid(2),
        uid(3),
        uid(4),
        uid(11),
        uid(12),
    ]


def test_random_strategy_is_seeded_and_does_not_enforce_difficulty_ratio() -> None:
    point = make_point(kp_id=uid(1), masteries={BloomLevel.UNDERSTAND: 0.5})
    candidates = [
        *(
            make_candidate(uid(1 + index), primary_kp_id=uid(1))
            for index in range(6)
        ),
        *(
            make_candidate(
                uid(20 + index),
                primary_kp_id=uid(1),
                difficulty=Difficulty.ADVANCED,
            )
            for index in range(4)
        ),
    ]
    request = dict(
        points=[point],
        candidates=candidates,
        constraints=constraints(5, uid(1)),
        strategy=PaperStrategy.RANDOM,
    )

    first = build_paper(**request, seed=42)
    second = build_paper(**request, seed=42)
    other = build_paper(**request, seed=43)

    assert [item.question_id for item in first.items] == [
        item.question_id for item in second.items
    ]
    assert [item.question_id for item in first.items] != [
        item.question_id for item in other.items
    ]
    assert first.seed == 42
    assert first.report.difficulty.enforced is False
    assert first.report.difficulty.target is None
    assert first.report.difficulty.satisfied is None
    assert sum(first.report.difficulty.actual.values()) == 5
    assert first.report.warnings == ()
    assert first.report.actual_count == 5


def test_in_paper_dedupe_skips_hash_and_cosine_duplicates_and_pool_excludes_recent() -> None:
    point = make_point(kp_id=uid(1), masteries={BloomLevel.UNDERSTAND: 0.5})
    candidates = [
        make_candidate(uid(1), primary_kp_id=uid(1), stem_hash="h1", embedding=(1.0, 0.0)),
        make_candidate(uid(2), primary_kp_id=uid(1), stem_hash="h1", embedding=(0.0, 1.0)),
        make_candidate(
            uid(3),
            primary_kp_id=uid(1),
            stem_hash="h3",
            embedding=(0.9, math.sqrt(1 - 0.81)),
        ),
        make_candidate(uid(4), primary_kp_id=uid(1), stem_hash="h4", embedding=(0.8, 0.6)),
        make_candidate(uid(5), primary_kp_id=uid(1), stem_hash="h5"),
        make_candidate(uid(6), primary_kp_id=uid(1), stem_hash="h6"),
        make_candidate(uid(7), primary_kp_id=uid(1), stem_hash="h7"),
        make_candidate(
            uid(8),
            primary_kp_id=uid(1),
            stem_hash="h8",
            source=CandidateSource.PERSONAL,
            recently_answered=True,
        ),
    ]

    plan = build_paper(
        points=[point],
        candidates=candidates,
        constraints=constraints(5, uid(1)),
        strategy=PaperStrategy.MASTERY_DRIVEN,
    )

    assert [item.question_id for item in plan.items] == [
        uid(1),
        uid(4),
        uid(5),
        uid(6),
        uid(7),
    ]
    assert plan.report.dedup_skipped == 2
    assert plan.report.pool.available == 7
    assert plan.report.pool.shared == 7
    assert plan.report.pool.personal == 0
    assert plan.report.pool.excluded_recent == 1


def test_empty_pool_returns_empty_items_with_full_gap_report() -> None:
    point = make_point(kp_id=uid(1), masteries={BloomLevel.UNDERSTAND: 0.9})
    plan = build_paper(
        points=[point],
        candidates=(),
        constraints=constraints(15, uid(1)),
        strategy=PaperStrategy.MASTERY_DRIVEN,
    )

    assert plan.items == ()
    assert plan.report.actual_count == 0
    assert plan.report.shortfall == 15
    assert plan.report.offline_mode is True
    assert plan.report.difficulty.target == {
        Difficulty.BASIC: 8,
        Difficulty.INTERMEDIATE: 5,
        Difficulty.ADVANCED: 2,
    }
    assert plan.report.difficulty.actual == {
        Difficulty.BASIC: 0,
        Difficulty.INTERMEDIATE: 0,
        Difficulty.ADVANCED: 0,
    }
    assert plan.report.difficulty.satisfied is False
    assert [(kp.kp_id, kp.kp_code) for kp in plan.report.uncovered_kps] == [
        (uid(1), "loops.for")
    ]
    assert plan.report.kp_allocations[0].gap == 15
    assert plan.report.warnings == (
        "题量缺口：目标 15 题，当前题库只能组出 0 题。",
        "考点覆盖缺口：1 个所选考点没有可用题目。",
        "难度配比未达标：基础 0 题（目标 8 题）、提高 0 题（目标 5 题）、综合 0 题（目标 2 题）。",
    )


def test_all_saturated_levels_fall_back_to_last_allowed_level() -> None:
    point = make_point(
        kp_id=uid(1),
        bloom_levels=(BloomLevel.REMEMBER, BloomLevel.UNDERSTAND),
        masteries={BloomLevel.REMEMBER: 0.95, BloomLevel.UNDERSTAND: 0.90},
    )
    candidates = [
        make_candidate(uid(1), primary_kp_id=uid(1), bloom_level=BloomLevel.REMEMBER),
        make_candidate(uid(2), primary_kp_id=uid(1), bloom_level=BloomLevel.REMEMBER),
        make_candidate(
            uid(3),
            primary_kp_id=uid(1),
            difficulty=Difficulty.INTERMEDIATE,
            bloom_level=BloomLevel.REMEMBER,
        ),
        make_candidate(
            uid(4),
            primary_kp_id=uid(1),
            difficulty=Difficulty.INTERMEDIATE,
            bloom_level=BloomLevel.REMEMBER,
        ),
        make_candidate(
            uid(5),
            primary_kp_id=uid(1),
            difficulty=Difficulty.ADVANCED,
            bloom_level=BloomLevel.REMEMBER,
        ),
    ]

    plan = build_paper(
        points=[point],
        candidates=candidates,
        constraints=constraints(5, uid(1)),
        strategy=PaperStrategy.MASTERY_DRIVEN,
    )

    assert plan.report.difficulty.target == {
        Difficulty.BASIC: 2,
        Difficulty.INTERMEDIATE: 2,
        Difficulty.ADVANCED: 1,
    }
    assert plan.report.difficulty.satisfied is True
    assert len(plan.report.bloom_substitutions) == 1
    substitution = plan.report.bloom_substitutions[0]
    assert substitution.target_level is BloomLevel.UNDERSTAND
    assert substitution.fallback_count == 5
    assert plan.report.warnings == (
        "部分考点目标层次题目不足，已用其他层次补足。",
    )


def test_cosine_dedupe_accepts_exactly_threshold_and_rejects_just_below() -> None:
    point = make_point(kp_id=uid(1), masteries={BloomLevel.UNDERSTAND: 0.5})
    candidates = [
        make_candidate(uid(1), primary_kp_id=uid(1), stem_hash="h1", embedding=(1.0, 0.0)),
        make_candidate(
            uid(2),
            primary_kp_id=uid(1),
            stem_hash="h2",
            embedding=(DEDUPE_COSINE_THRESHOLD, math.sqrt(1 - DEDUPE_COSINE_THRESHOLD**2)),
        ),
        make_candidate(
            uid(3),
            primary_kp_id=uid(1),
            stem_hash="h3",
            embedding=(0.8499, math.sqrt(1 - 0.8499**2)),
        ),
    ]

    plan = build_paper(
        points=[point],
        candidates=candidates,
        constraints=constraints(2, uid(1)),
        strategy=PaperStrategy.MASTERY_DRIVEN,
    )

    assert [item.question_id for item in plan.items] == [uid(1), uid(3)]
    assert plan.report.dedup_skipped == 1


def test_evaluate_selection_validates_count_duplicates_similarity_and_availability() -> None:
    points = [
        make_point(kp_id=uid(1), masteries={BloomLevel.UNDERSTAND: 0.5}),
        make_point(
            kp_id=uid(2),
            kp_code="loops.while",
            kp_order=1,
            masteries={BloomLevel.UNDERSTAND: 0.5},
        ),
    ]
    candidates = [
        make_candidate(uid(1), primary_kp_id=uid(1), stem_hash="h1", embedding=(1.0, 0.0)),
        make_candidate(uid(2), primary_kp_id=uid(1), stem_hash="h1", embedding=(0.0, 1.0)),
        make_candidate(
            uid(3),
            primary_kp_id=uid(1),
            stem_hash="h3",
            embedding=(0.9, math.sqrt(1 - 0.81)),
        ),
        make_candidate(uid(4), primary_kp_id=uid(2), stem_hash="h4"),
        make_candidate(uid(5), primary_kp_id=uid(1), stem_hash="h5", embedding=(0.8, 0.6)),
        make_candidate(
            uid(6),
            primary_kp_id=uid(1),
            stem_hash="h6",
            recently_answered=True,
        ),
    ]
    request = dict(
        points=points,
        candidates=candidates,
        constraints=constraints(5, uid(1)),
        strategy=PaperStrategy.MASTERY_DRIVEN,
    )

    with pytest.raises(PaperSelectionInvalid):
        evaluate_selection(**request, selected_question_ids=(uid(1), uid(1)))
    with pytest.raises(PaperSelectionInvalid):
        evaluate_selection(
            **request,
            selected_question_ids=(uid(1), uid(2), uid(4), uid(5), uid(6), uid(999)),
        )
    with pytest.raises(PaperSelectionInvalid):
        evaluate_selection(**request, selected_question_ids=(uid(1), uid(2)))
    with pytest.raises(PaperSelectionInvalid):
        evaluate_selection(**request, selected_question_ids=(uid(1), uid(3)))
    with pytest.raises(PaperQuestionUnavailable) as outside_scope:
        evaluate_selection(**request, selected_question_ids=(uid(4),))
    assert outside_scope.value.question_ids == (uid(4),)
    with pytest.raises(PaperQuestionUnavailable) as missing:
        evaluate_selection(**request, selected_question_ids=(uid(999),))
    assert missing.value.question_ids == (uid(999),)

    # 确认阶段忽略近 30 天已答排除，最近作答过的入库题仍可被确认。
    report = evaluate_selection(**request, selected_question_ids=(uid(6),))
    assert report.actual_count == 1
    assert report.shortfall == 4
    assert report.dedup_skipped == 0
    assert report.pool.available == 4
    assert report.pool.excluded_recent == 1
    assert report.warnings[0] == "题量缺口：目标 5 题，当前题库只能组出 1 题。"

    # 确认阶段报告中的去重跳过数统计未选中的重复候选。
    anchored = evaluate_selection(**request, selected_question_ids=(uid(1),))
    assert anchored.actual_count == 1
    assert anchored.dedup_skipped == 2
    assert anchored.pool.available == 4
