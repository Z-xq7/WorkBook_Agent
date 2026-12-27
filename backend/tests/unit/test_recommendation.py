from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from app.domain.attribution import AttributionConclusion
from app.domain.knowledge import BloomLevel
from app.domain.recommendation import (
    RECOMMENDATION_QUESTION_COUNTS,
    RECOMMENDATION_QUESTION_TOTAL,
    TOP_RECOMMENDATION_COUNT,
    RecommendationPath,
    RecommendationPointState,
    StoredAttribution,
    recommend,
    recommendation_question_counts,
)

NOW = datetime(2026, 12, 23, 4, 0, tzinfo=UTC)
SUBJECT_A = UUID(int=101)
SUBJECT_B = UUID(int=102)
CHAPTER_A = UUID(int=201)


def uid(value: int) -> UUID:
    return UUID(int=value)


def uuid_from_string(value: str) -> UUID:
    return UUID(value)


def make_point(
    *,
    kp_id: UUID,
    kp_name: str = "for 循环",
    kp_code: str = "loops.for",
    subject_id: UUID = SUBJECT_A,
    subject_name: str = "Python 程序设计",
    subject_order: int = 0,
    chapter_id: UUID = CHAPTER_A,
    chapter_name: str = "循环结构",
    chapter_order: int = 0,
    kp_order: int = 0,
    bloom_levels: tuple[BloomLevel, ...] = (BloomLevel.UNDERSTAND,),
    masteries: dict[BloomLevel, float] | None = None,
    recent_correct: int = 0,
    recent_sample_count: int = 0,
    last_practiced_at: datetime | None = None,
    attributions: dict[BloomLevel, StoredAttribution] | None = None,
) -> RecommendationPointState:
    return RecommendationPointState(
        kp_id=kp_id,
        kp_code=kp_code,
        kp_name=kp_name,
        subject_id=subject_id,
        subject_name=subject_name,
        subject_order=subject_order,
        chapter_id=chapter_id,
        chapter_name=chapter_name,
        chapter_order=chapter_order,
        kp_order=kp_order,
        bloom_levels=bloom_levels,
        masteries={} if masteries is None else masteries,
        recent_correct=recent_correct,
        recent_sample_count=recent_sample_count,
        last_practiced_at=last_practiced_at,
        attributions={} if attributions is None else attributions,
    )


def days_ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


def path_option(item, path: RecommendationPath):
    return next(option for option in item.paths if option.path is path)


def test_mixed_question_quota_is_ten_questions_in_fixed_order() -> None:
    counts = dict(RECOMMENDATION_QUESTION_COUNTS)
    assert list(counts.items()) == [
        ("single_choice", 3),
        ("multiple_choice", 2),
        ("judge", 1),
        ("fill_blank", 1),
        ("code_fill", 1),
        ("short_answer", 1),
        ("coding", 1),
    ]
    assert sum(counts.values()) == 10
    assert RECOMMENDATION_QUESTION_TOTAL == 10
    assert TOP_RECOMMENDATION_COUNT == 3

    fresh = recommendation_question_counts()
    assert fresh == counts
    fresh["judge"] = 9
    assert recommendation_question_counts()["judge"] == 1


def test_empty_dataset_returns_empty_tuple() -> None:
    assert recommend((), now=NOW) == ()


def test_target_level_skips_saturated_level_and_defaults_missing_mastery() -> None:
    # 记忆层已饱和，理解层未饱和 -> 目标层次取理解层
    point = make_point(
        kp_id=uid(1),
        bloom_levels=(BloomLevel.UNDERSTAND, BloomLevel.REMEMBER),
        masteries={
            BloomLevel.REMEMBER: 0.90,
            BloomLevel.UNDERSTAND: 0.30,
        },
        recent_correct=1,
        recent_sample_count=2,
    )
    items = recommend([point], now=NOW)
    assert len(items) == 1
    item = items[0]
    assert item.bloom_level is BloomLevel.UNDERSTAND
    assert item.mastery == 0.30
    # (0.90 + 0.30) / 2 = 0.60；因近 14 天正确率 50% 入候选
    assert item.overall == 0.60
    assert item.recent_accuracy == 0.5
    assert item.recent_sample_count == 2
    assert item.recommended_path is RecommendationPath.CURRENT
    assert item.reason == (
        "「for 循环」理解层掌握度 0.30，低于 0.60 干预阈值，建议集中攻当前考点。"
    )


def test_target_level_uses_initial_value_for_missing_levels() -> None:
    point = make_point(kp_id=uid(1), bloom_levels=(BloomLevel.REMEMBER, BloomLevel.APPLY))
    items = recommend([point], now=NOW)
    assert len(items) == 1
    item = items[0]
    assert item.bloom_level is BloomLevel.REMEMBER
    assert item.mastery == 0.30
    assert item.overall == 0.30


def test_target_level_uses_last_allowed_level_when_all_saturated() -> None:
    point = make_point(
        kp_id=uid(1),
        bloom_levels=(BloomLevel.REMEMBER, BloomLevel.UNDERSTAND),
        masteries={
            BloomLevel.REMEMBER: 0.85,
            BloomLevel.UNDERSTAND: 0.90,
        },
        recent_correct=1,
        recent_sample_count=2,
    )
    items = recommend([point], now=NOW)
    assert len(items) == 1
    item = items[0]
    assert item.bloom_level is BloomLevel.UNDERSTAND
    assert item.mastery == 0.90
    assert item.overall == 0.875
    assert item.recent_accuracy == 0.5
    assert item.recent_sample_count == 2
    assert item.recommended_path is RecommendationPath.CONSOLIDATE
    assert item.reason == (
        "「for 循环」理解层掌握度 0.90 已不低于 0.60，"
        "但近 14 天正确率仅 50%（2 次作答），建议巩固。"
    )


def test_candidate_requires_overall_below_sixty_or_recent_accuracy_below_seventy() -> None:
    boundary_overall = make_point(
        kp_id=uid(1),
        bloom_levels=(BloomLevel.REMEMBER, BloomLevel.UNDERSTAND),
        masteries={
            BloomLevel.REMEMBER: 0.70,
            BloomLevel.UNDERSTAND: 0.50,
        },
    )
    # 汇总掌握度恰好 0.60，无近期作答 -> 不入候选
    assert recommend([boundary_overall], now=NOW) == ()

    accuracy_boundary = make_point(
        kp_id=uid(2),
        masteries={BloomLevel.UNDERSTAND: 0.75},
        recent_correct=7,
        recent_sample_count=10,
    )
    # 汇总掌握度 0.75，近 14 天正确率恰好 70% -> 不入候选
    assert recommend([accuracy_boundary], now=NOW) == ()

    below_threshold = make_point(
        kp_id=uid(3),
        masteries={BloomLevel.UNDERSTAND: 0.75},
        recent_correct=3,
        recent_sample_count=5,
    )
    items = recommend([below_threshold], now=NOW)
    assert [item.kp_id for item in items] == [uid(3)]
    assert items[0].recent_accuracy == 0.6


def test_candidate_and_current_use_unrounded_overall_mean() -> None:
    # 四层均值 0.59975 未舍入时低于 0.60；输出 overall 按三位小数展示为 0.60
    point = make_point(
        kp_id=uid(1),
        bloom_levels=(
            BloomLevel.REMEMBER,
            BloomLevel.UNDERSTAND,
            BloomLevel.APPLY,
            BloomLevel.ANALYZE,
        ),
        masteries={
            BloomLevel.REMEMBER: 0.60,
            BloomLevel.UNDERSTAND: 0.60,
            BloomLevel.APPLY: 0.60,
            BloomLevel.ANALYZE: 0.599,
        },
    )
    items = recommend([point], now=NOW)
    assert [item.kp_id for item in items] == [uid(1)]
    item = items[0]
    assert item.overall == 0.60
    assert item.recommended_path is RecommendationPath.CURRENT
    assert path_option(item, RecommendationPath.CURRENT).reason == (
        "「for 循环」汇总掌握度 0.60，低于 0.60 干预阈值，建议集中攻当前考点。"
    )


def test_current_path_uses_overall_reason_when_target_mastery_reaches_sixty() -> None:
    point = make_point(
        kp_id=uid(1),
        bloom_levels=(BloomLevel.REMEMBER, BloomLevel.UNDERSTAND),
        masteries={
            BloomLevel.REMEMBER: 0.70,
            BloomLevel.UNDERSTAND: 0.40,
        },
    )
    items = recommend([point], now=NOW)
    assert len(items) == 1
    item = items[0]
    assert item.bloom_level is BloomLevel.REMEMBER
    assert item.mastery == 0.70
    assert item.overall == 0.55
    assert item.recommended_path is RecommendationPath.CURRENT
    current = path_option(item, RecommendationPath.CURRENT)
    assert current.applicable is True
    assert current.recommended is True
    assert current.reason == (
        "「for 循环」汇总掌握度 0.55，低于 0.60 干预阈值，建议集中攻当前考点。"
    )
    assert current.scope_kp_id == uid(1)
    assert current.scope_kp_name == "for 循环"
    assert current.bloom_level is BloomLevel.REMEMBER
    assert current.count == 10

    consolidate = path_option(item, RecommendationPath.CONSOLIDATE)
    assert consolidate.applicable is False
    assert consolidate.recommended is False
    assert consolidate.reason == "「for 循环」近 14 天没有作答记录，暂不建议巩固。"
    assert consolidate.scope_kp_id == uid(1)
    assert consolidate.scope_kp_name == "for 循环"
    assert consolidate.bloom_level is BloomLevel.REMEMBER
    assert consolidate.count == 10

    prerequisite = path_option(item, RecommendationPath.PREREQUISITE)
    assert prerequisite.applicable is False
    assert prerequisite.recommended is False
    assert prerequisite.reason == "暂未发现同层前驱归因证据，不需要先补前驱。"
    assert prerequisite.scope_kp_id is None
    assert prerequisite.scope_kp_name is None
    assert prerequisite.bloom_level is None
    assert prerequisite.count == 10


def test_current_path_also_applies_when_target_mastery_is_below_sixty() -> None:
    # 记忆层已饱和、理解层 0.30：目标理解层，汇总 0.60，因近 14 天正确率 60% 入候选
    point = make_point(
        kp_id=uid(1),
        bloom_levels=(BloomLevel.REMEMBER, BloomLevel.UNDERSTAND),
        masteries={
            BloomLevel.REMEMBER: 0.90,
            BloomLevel.UNDERSTAND: 0.30,
        },
        recent_correct=3,
        recent_sample_count=5,
    )
    items = recommend([point], now=NOW)
    assert len(items) == 1
    item = items[0]
    assert item.bloom_level is BloomLevel.UNDERSTAND
    assert item.mastery == 0.30
    assert item.overall == 0.60
    assert item.recommended_path is RecommendationPath.CURRENT
    assert item.reason == (
        "「for 循环」理解层掌握度 0.30，低于 0.60 干预阈值，建议集中攻当前考点。"
    )
    consolidate = path_option(item, RecommendationPath.CONSOLIDATE)
    assert consolidate.applicable is False
    assert consolidate.reason == "「for 循环」理解层掌握度 0.30 低于 0.60，应先补强再巩固。"


def test_score_formula_ordering_and_top_three_truncation() -> None:
    point_a = make_point(
        kp_id=uid(1),
        kp_name="考点 A",
        masteries={BloomLevel.UNDERSTAND: 0.30},
        recent_correct=5,
        recent_sample_count=10,
        last_practiced_at=days_ago(15),
    )
    point_b = make_point(
        kp_id=uid(2),
        kp_name="考点 B",
        masteries={BloomLevel.UNDERSTAND: 0.30},
    )
    point_c = make_point(
        kp_id=uid(3),
        kp_name="考点 C",
        masteries={BloomLevel.UNDERSTAND: 0.40},
        last_practiced_at=days_ago(10),
    )
    point_d = make_point(
        kp_id=uid(4),
        kp_name="考点 D",
        masteries={BloomLevel.UNDERSTAND: 0.50},
        recent_correct=1,
        recent_sample_count=5,
        last_practiced_at=NOW,
    )
    items = recommend([point_a, point_b, point_c, point_d], now=NOW)
    assert [item.kp_id for item in items] == [uid(1), uid(4), uid(2)]
    assert [item.score for item in items] == [0.62, 0.54, 0.52]
    assert items[0].recent_accuracy == 0.5
    assert items[0].recent_sample_count == 10
    assert items[0].recommended_path is RecommendationPath.CURRENT


def test_inactivity_days_are_capped_at_thirty_and_unanswered_counts_as_thirty() -> None:
    never_practiced = make_point(
        kp_id=uid(1),
        masteries={BloomLevel.UNDERSTAND: 0.30},
    )
    long_ago = make_point(
        kp_id=uid(2),
        masteries={BloomLevel.UNDERSTAND: 0.30},
        last_practiced_at=days_ago(90),
    )
    items = recommend([never_practiced, long_ago], now=NOW)
    assert [item.score for item in items] == [0.52, 0.52]


def test_sorting_uses_unrounded_score_before_tie_breakers() -> None:
    point_higher_overall = make_point(
        kp_id=uid(1),
        masteries={BloomLevel.UNDERSTAND: 0.45},
        recent_correct=7,
        recent_sample_count=10,
        last_practiced_at=NOW,
    )
    point_lower_overall = make_point(
        kp_id=uid(2),
        masteries={BloomLevel.UNDERSTAND: 0.40},
        recent_correct=8,
        recent_sample_count=10,
        last_practiced_at=NOW,
    )
    items = recommend([point_lower_overall, point_higher_overall], now=NOW)
    assert [item.kp_id for item in items] == [uid(1), uid(2)]
    assert [item.score for item in items] == [0.42, 0.42]


def test_equal_score_prefers_lower_overall_then_course_chapter_point_and_id_order() -> None:
    lower_overall = make_point(
        kp_id=uid(2),
        masteries={BloomLevel.UNDERSTAND: 0.40},
        last_practiced_at=NOW,
    )
    higher_overall = make_point(
        kp_id=uid(1),
        masteries={BloomLevel.UNDERSTAND: 0.50},
        recent_correct=8,
        recent_sample_count=10,
        last_practiced_at=NOW,
    )
    tie = recommend([higher_overall, lower_overall], now=NOW)
    assert [item.kp_id for item in tie] == [uid(2), uid(1)]
    assert [item.score for item in tie] == [0.36, 0.36]

    by_subject = recommend(
        [
            make_point(kp_id=uid(1), subject_order=1),
            make_point(kp_id=uid(2), subject_order=0),
        ],
        now=NOW,
    )
    assert [item.kp_id for item in by_subject] == [uid(2), uid(1)]

    by_chapter = recommend(
        [
            make_point(kp_id=uid(1), chapter_order=1),
            make_point(kp_id=uid(2), chapter_order=0),
        ],
        now=NOW,
    )
    assert [item.kp_id for item in by_chapter] == [uid(2), uid(1)]

    by_point = recommend(
        [
            make_point(kp_id=uid(1), kp_order=1),
            make_point(kp_id=uid(2), kp_order=0),
        ],
        now=NOW,
    )
    assert [item.kp_id for item in by_point] == [uid(2), uid(1)]

    by_id = recommend(
        [
            make_point(kp_id=uuid_from_string("00000000-0000-0000-0000-000000000010")),
            make_point(kp_id=uuid_from_string("00000000-0000-0000-0000-000000000009")),
        ],
        now=NOW,
    )
    assert [str(item.kp_id) for item in by_id] == [
        "00000000-0000-0000-0000-000000000009",
        "00000000-0000-0000-0000-000000000010",
    ]


def test_prerequisite_path_applies_and_uses_stored_reason_and_suspect_scope() -> None:
    suspect = make_point(
        kp_id=uid(20),
        kp_name="循环基础",
        kp_code="loops.basic",
        bloom_levels=(BloomLevel.REMEMBER, BloomLevel.UNDERSTAND),
        masteries={
            BloomLevel.REMEMBER: 0.25,
            BloomLevel.UNDERSTAND: 0.25,
        },
    )
    point = make_point(
        kp_id=uid(10),
        bloom_levels=(BloomLevel.UNDERSTAND,),
        masteries={BloomLevel.UNDERSTAND: 0.28},
        attributions={
            BloomLevel.UNDERSTAND: StoredAttribution(
                conclusion=AttributionConclusion.PREREQUISITE_WEAK,
                suspect_kp_id=uid(20),
                reason="当前考点掌握度为 28%，前驱「循环基础」仅 25%，建议先补前驱。",
            )
        },
    )
    items = recommend([point, suspect], now=NOW)
    target = next(item for item in items if item.kp_id == uid(10))
    assert target.recommended_path is RecommendationPath.PREREQUISITE
    assert target.reason == ("当前考点掌握度为 28%，前驱「循环基础」仅 25%，建议先补前驱。")

    paths = {option.path: option for option in target.paths}
    assert [option.path for option in target.paths] == [
        RecommendationPath.PREREQUISITE,
        RecommendationPath.CURRENT,
        RecommendationPath.CONSOLIDATE,
    ]
    prerequisite = paths[RecommendationPath.PREREQUISITE]
    assert prerequisite.applicable is True
    assert prerequisite.recommended is True
    assert prerequisite.scope_kp_id == uid(20)
    assert prerequisite.scope_kp_name == "循环基础"
    assert prerequisite.bloom_level is BloomLevel.UNDERSTAND
    assert prerequisite.count == 10

    current = paths[RecommendationPath.CURRENT]
    assert current.applicable is True
    assert current.recommended is False
    assert current.scope_kp_id == uid(10)
    assert current.bloom_level is BloomLevel.UNDERSTAND
    assert current.count == 10

    consolidate = paths[RecommendationPath.CONSOLIDATE]
    assert consolidate.applicable is False
    assert consolidate.recommended is False

    assert sum(1 for option in target.paths if option.recommended) == 1


def test_prerequisite_scope_uses_earliest_allowed_level_when_target_not_allowed() -> None:
    suspect = make_point(
        kp_id=uid(20),
        kp_name="语法基础",
        bloom_levels=(BloomLevel.APPLY, BloomLevel.REMEMBER),
        masteries={
            BloomLevel.REMEMBER: 0.25,
            BloomLevel.APPLY: 0.25,
            BloomLevel.UNDERSTAND: 0.25,
        },
    )
    point = make_point(
        kp_id=uid(10),
        bloom_levels=(BloomLevel.UNDERSTAND,),
        masteries={BloomLevel.UNDERSTAND: 0.28},
        attributions={
            BloomLevel.UNDERSTAND: StoredAttribution(
                conclusion=AttributionConclusion.PREREQUISITE_WEAK,
                suspect_kp_id=uid(20),
                reason="归因原文",
            )
        },
    )
    items = recommend([point, suspect], now=NOW)
    target = next(item for item in items if item.kp_id == uid(10))
    prerequisite = path_option(target, RecommendationPath.PREREQUISITE)
    assert prerequisite.applicable is True
    assert prerequisite.scope_kp_id == uid(20)
    assert prerequisite.bloom_level is BloomLevel.REMEMBER


@pytest.mark.parametrize(
    ("conclusion", "suspect_kp_id"),
    [
        (AttributionConclusion.SELF_WEAK, None),
        (AttributionConclusion.NOT_TRIGGERED, None),
        (AttributionConclusion.INSUFFICIENT_DATA, None),
        (AttributionConclusion.PREREQUISITE_WEAK, None),
    ],
)
def test_prerequisite_not_applicable_without_valid_prerequisite_evidence(
    conclusion: AttributionConclusion,
    suspect_kp_id: UUID | None,
) -> None:
    point = make_point(
        kp_id=uid(10),
        masteries={BloomLevel.UNDERSTAND: 0.28},
        attributions={
            BloomLevel.UNDERSTAND: StoredAttribution(
                conclusion=conclusion,
                suspect_kp_id=suspect_kp_id,
                reason="其他归因",
            )
        },
    )
    items = recommend([point], now=NOW)
    assert len(items) == 1
    prerequisite = path_option(items[0], RecommendationPath.PREREQUISITE)
    assert prerequisite.applicable is False
    assert prerequisite.recommended is False
    assert prerequisite.reason == "暂未发现同层前驱归因证据，不需要先补前驱。"
    assert prerequisite.scope_kp_id is None
    assert prerequisite.scope_kp_name is None
    assert prerequisite.bloom_level is None
    assert prerequisite.count == 10


def test_prerequisite_attribution_on_other_bloom_level_is_ignored() -> None:
    point = make_point(
        kp_id=uid(10),
        bloom_levels=(BloomLevel.UNDERSTAND,),
        masteries={BloomLevel.UNDERSTAND: 0.28},
        attributions={
            BloomLevel.REMEMBER: StoredAttribution(
                conclusion=AttributionConclusion.PREREQUISITE_WEAK,
                suspect_kp_id=uid(20),
                reason="不同层次的归因",
            )
        },
    )
    suspect = make_point(kp_id=uid(20), kp_name="循环基础")
    items = recommend([point, suspect], now=NOW)
    target = next(item for item in items if item.kp_id == uid(10))
    prerequisite = path_option(target, RecommendationPath.PREREQUISITE)
    assert prerequisite.applicable is False
    assert prerequisite.reason == "暂未发现同层前驱归因证据，不需要先补前驱。"


def test_prerequisite_not_applicable_when_suspect_is_inactive_or_missing() -> None:
    point = make_point(
        kp_id=uid(10),
        masteries={BloomLevel.UNDERSTAND: 0.28},
        attributions={
            BloomLevel.UNDERSTAND: StoredAttribution(
                conclusion=AttributionConclusion.PREREQUISITE_WEAK,
                suspect_kp_id=uid(20),
                reason="归因原文",
            )
        },
    )
    items = recommend([point], now=NOW)
    target = items[0]
    prerequisite = path_option(target, RecommendationPath.PREREQUISITE)
    assert prerequisite.applicable is False
    assert prerequisite.recommended is False
    assert prerequisite.reason == "原归因前驱已停用或不存在，暂时不能补前驱。"
    assert prerequisite.scope_kp_id is None
    assert prerequisite.scope_kp_name is None
    assert prerequisite.bloom_level is None
    assert target.recommended_path is RecommendationPath.CURRENT


def test_prerequisite_not_applicable_when_suspect_belongs_to_another_subject() -> None:
    suspect = make_point(
        kp_id=uid(20),
        kp_name="另一课程前驱",
        subject_id=SUBJECT_B,
        subject_order=1,
    )
    point = make_point(
        kp_id=uid(10),
        masteries={BloomLevel.UNDERSTAND: 0.28},
        attributions={
            BloomLevel.UNDERSTAND: StoredAttribution(
                conclusion=AttributionConclusion.PREREQUISITE_WEAK,
                suspect_kp_id=uid(20),
                reason="归因原文",
            )
        },
    )
    items = recommend([point, suspect], now=NOW)
    target = next(item for item in items if item.kp_id == uid(10))
    prerequisite = path_option(target, RecommendationPath.PREREQUISITE)
    assert prerequisite.applicable is False
    assert prerequisite.reason == "原归因前驱已停用或不存在，暂时不能补前驱。"
    assert prerequisite.scope_kp_id is None


def test_recommendation_priority_prefers_prerequisite_then_current_then_consolidate() -> None:
    suspect = make_point(kp_id=uid(20), kp_name="循环基础")
    with_prerequisite = make_point(
        kp_id=uid(10),
        masteries={
            BloomLevel.REMEMBER: 0.70,
            BloomLevel.UNDERSTAND: 0.40,
        },
        bloom_levels=(BloomLevel.REMEMBER, BloomLevel.UNDERSTAND),
        recent_correct=1,
        recent_sample_count=2,
        attributions={
            BloomLevel.REMEMBER: StoredAttribution(
                conclusion=AttributionConclusion.PREREQUISITE_WEAK,
                suspect_kp_id=uid(20),
                reason="优先补前驱",
            )
        },
    )
    items = recommend([with_prerequisite, suspect], now=NOW)
    target = next(item for item in items if item.kp_id == uid(10))
    paths = {option.path: option for option in target.paths}
    assert paths[RecommendationPath.PREREQUISITE].applicable is True
    assert paths[RecommendationPath.CURRENT].applicable is True
    assert paths[RecommendationPath.CONSOLIDATE].applicable is True
    assert target.recommended_path is RecommendationPath.PREREQUISITE
    assert [option.recommended for option in target.paths] == [True, False, False]

    only_consolidate = make_point(
        kp_id=uid(30),
        masteries={BloomLevel.UNDERSTAND: 0.75},
        recent_correct=2,
        recent_sample_count=5,
    )
    items = recommend([only_consolidate], now=NOW)
    assert items[0].recommended_path is RecommendationPath.CONSOLIDATE
    assert path_option(items[0], RecommendationPath.CONSOLIDATE).applicable is True
    assert path_option(items[0], RecommendationPath.CURRENT).applicable is False
    assert items[0].reason == (
        "「for 循环」理解层掌握度 0.75 已不低于 0.60，"
        "但近 14 天正确率仅 40%（5 次作答），建议巩固。"
    )


def test_consolidate_accuracy_boundary_and_reason_when_not_applicable() -> None:
    boundary = make_point(
        kp_id=uid(1),
        bloom_levels=(BloomLevel.REMEMBER, BloomLevel.UNDERSTAND),
        masteries={
            BloomLevel.REMEMBER: 0.70,
            BloomLevel.UNDERSTAND: 0.42,
        },
        recent_correct=7,
        recent_sample_count=10,
    )
    items = recommend([boundary], now=NOW)
    assert len(items) == 1
    item = items[0]
    assert item.recommended_path is RecommendationPath.CURRENT
    consolidate = path_option(item, RecommendationPath.CONSOLIDATE)
    assert consolidate.applicable is False
    assert consolidate.reason == ("「for 循环」近 14 天正确率 70%，不低于 70%，暂无巩固必要。")

    high_accuracy = make_point(
        kp_id=uid(2),
        bloom_levels=(BloomLevel.REMEMBER, BloomLevel.UNDERSTAND),
        masteries={
            BloomLevel.REMEMBER: 0.70,
            BloomLevel.UNDERSTAND: 0.42,
        },
        recent_correct=4,
        recent_sample_count=5,
    )
    items = recommend([high_accuracy], now=NOW)
    consolidate = path_option(items[0], RecommendationPath.CONSOLIDATE)
    assert consolidate.applicable is False
    assert consolidate.reason == "「for 循环」近 14 天正确率 80%，不低于 70%，暂无巩固必要。"


def test_current_not_applicable_reason_when_only_recent_accuracy_triggers() -> None:
    point = make_point(
        kp_id=uid(1),
        bloom_levels=(BloomLevel.REMEMBER, BloomLevel.UNDERSTAND),
        masteries={
            BloomLevel.REMEMBER: 0.70,
            BloomLevel.UNDERSTAND: 0.80,
        },
        recent_correct=1,
        recent_sample_count=5,
    )
    items = recommend([point], now=NOW)
    assert len(items) == 1
    item = items[0]
    assert item.bloom_level is BloomLevel.REMEMBER
    assert item.mastery == 0.70
    assert item.overall == 0.75
    assert item.recommended_path is RecommendationPath.CONSOLIDATE
    current = path_option(item, RecommendationPath.CURRENT)
    assert current.applicable is False
    assert current.reason == (
        "「for 循环」记忆层掌握度 0.70，不低于 0.60 干预阈值，无需集中攻当前考点。"
    )
    assert current.scope_kp_id == uid(1)
    assert current.bloom_level is BloomLevel.REMEMBER


def test_subject_filter_limits_candidates_and_prerequisite_resolution() -> None:
    suspect_other = make_point(
        kp_id=uid(20),
        kp_name="另一课程考点",
        subject_id=SUBJECT_B,
        subject_order=1,
        masteries={BloomLevel.UNDERSTAND: 0.90},
    )
    point_a = make_point(
        kp_id=uid(10),
        subject_id=SUBJECT_A,
        subject_order=0,
        masteries={BloomLevel.UNDERSTAND: 0.28},
        attributions={
            BloomLevel.UNDERSTAND: StoredAttribution(
                conclusion=AttributionConclusion.PREREQUISITE_WEAK,
                suspect_kp_id=uid(20),
                reason="跨课程归因",
            )
        },
    )
    point_b = make_point(
        kp_id=uid(30),
        subject_id=SUBJECT_B,
        subject_order=1,
        masteries={BloomLevel.UNDERSTAND: 0.20},
    )
    all_items = recommend([point_a, point_b, suspect_other], now=NOW)
    assert [item.kp_id for item in all_items] == [uid(30), uid(10)]

    filtered = recommend(
        [point_a, point_b, suspect_other],
        now=NOW,
        subject_id=SUBJECT_A,
    )
    assert [item.kp_id for item in filtered] == [uid(10)]
    prerequisite = path_option(filtered[0], RecommendationPath.PREREQUISITE)
    assert prerequisite.applicable is False
    assert prerequisite.reason == "原归因前驱已停用或不存在，暂时不能补前驱。"

    no_candidates = recommend(
        [
            make_point(
                kp_id=uid(40),
                subject_id=SUBJECT_B,
                masteries={BloomLevel.UNDERSTAND: 0.90},
            )
        ],
        now=NOW,
        subject_id=SUBJECT_A,
    )
    assert no_candidates == ()
