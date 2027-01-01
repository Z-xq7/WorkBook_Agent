"""学情看板指标领域计算单元测试。"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.domain.learning_report import (
    ACTIVITY_DAYS,
    ALLOWED_WINDOWS,
    DIFFICULTY_LABELS,
    DIFFICULTY_ORDER,
    TARGET_CORRECT_RATES,
    ActivityDay,
    build_activity,
    build_trend,
    compute_calibration,
    compute_digestion,
    compute_streak,
    rate_decimal,
    ratio,
    round_rate,
)


def test_constants_match_spec() -> None:
    assert ALLOWED_WINDOWS == (7, 30)
    assert [item.value for item in DIFFICULTY_ORDER] == [
        "basic",
        "intermediate",
        "advanced",
    ]
    assert {
        "basic": Decimal("0.85"),
        "intermediate": Decimal("0.65"),
        "advanced": Decimal("0.45"),
    } == TARGET_CORRECT_RATES
    assert DIFFICULTY_LABELS == {
        "basic": "基础",
        "intermediate": "提高",
        "advanced": "进阶",
    }


def test_ratio_rounds_half_up_to_three_decimals() -> None:
    assert ratio(2, 3) == 0.667
    assert ratio(1, 2000) == 0.001
    assert ratio(1, 1999) == 0.001
    assert round_rate(Decimal("0.0005")) == 0.001
    assert round_rate(Decimal("0.0004")) == 0.0
    assert ratio(0, 5) == 0.0
    assert ratio(5, 0) is None
    assert ratio(5, -1) is None
    assert rate_decimal(5, 4) == Decimal("1.25")


def test_build_trend_fills_missing_days_and_ignores_outside_window() -> None:
    start = date(2026, 12, 20)
    counts = {
        date(2026, 12, 19): (9, 9),  # 窗口前一天，忽略
        date(2026, 12, 20): (4, 3),
        date(2026, 12, 22): (0, 0),
        date(2026, 12, 25): (3, 1),
        date(2026, 12, 27): (5, 5),  # 窗口后一天，忽略
    }
    points = build_trend(start, 7, counts)
    assert [point.date for point in points] == [
        date(2026, 12, 20),
        date(2026, 12, 21),
        date(2026, 12, 22),
        date(2026, 12, 23),
        date(2026, 12, 24),
        date(2026, 12, 25),
        date(2026, 12, 26),
    ]
    assert [(point.answered, point.correct, point.correct_rate) for point in points] == [
        (4, 3, 0.75),
        (0, 0, None),
        (0, 0, None),
        (0, 0, None),
        (0, 0, None),
        (3, 1, 0.333),
        (0, 0, None),
    ]


def test_compute_digestion_excludes_removed_from_denominator() -> None:
    result = compute_digestion({"active": 6, "mastered": 11, "removed": 3})
    assert result.active == 6
    assert result.mastered == 11
    assert result.removed == 3
    assert result.total == 20
    assert result.rate == 0.647

    only_removed = compute_digestion({"removed": 2})
    assert only_removed.total == 2
    assert only_removed.rate is None

    empty = compute_digestion({})
    assert (empty.active, empty.mastered, empty.removed, empty.total, empty.rate) == (
        0,
        0,
        0,
        0,
        None,
    )


def test_compute_calibration_returns_fixed_tiers_and_weighted_deviation() -> None:
    result = compute_calibration(
        {
            "basic": (40, 35),  # 0.875，偏差 0.025
            "advanced": (20, 8),  # 0.4，偏差 0.05
        }
    )
    assert [tier.difficulty for tier in result.tiers] == [
        "basic",
        "intermediate",
        "advanced",
    ]
    assert result.sample_count == 60
    assert result.tiers[0].label == "基础"
    assert result.tiers[0].target_rate == 0.85
    assert result.tiers[0].actual_rate == 0.875
    assert result.tiers[0].deviation == 0.025
    assert result.tiers[0].answered == 40
    assert result.tiers[1].difficulty == "intermediate"
    assert result.tiers[1].actual_rate is None
    assert result.tiers[1].deviation is None
    assert result.tiers[1].answered == 0
    assert result.tiers[2].actual_rate == 0.4
    assert result.tiers[2].deviation == 0.05
    # 加权偏差 = (40 × 0.025 + 20 × 0.05) / 60 = 0.03333… → 0.033
    assert result.mean_abs_deviation == 0.033


def test_compute_calibration_empty_samples() -> None:
    result = compute_calibration({})
    assert result.sample_count == 0
    assert result.mean_abs_deviation is None
    assert all(tier.answered == 0 for tier in result.tiers)
    assert all(tier.actual_rate is None for tier in result.tiers)
    assert all(tier.deviation is None for tier in result.tiers)
    assert [tier.target_rate for tier in result.tiers] == [0.85, 0.65, 0.45]


def test_compute_streak_counts_backwards_without_cap() -> None:
    today = date(2026, 12, 30)
    assert compute_streak([], today) == 0
    assert compute_streak([today], today) == 1
    assert compute_streak([today, date(2026, 12, 29)], today) == 2
    # 今天尚未作答时从昨天起算。
    assert compute_streak([date(2026, 12, 29), date(2026, 12, 28)], today) == 2
    # 断档即停。
    assert compute_streak(
        [today, date(2026, 12, 29), date(2026, 12, 27), date(2026, 12, 26)],
        today,
    ) == 2
    # 未来日期忽略，不延续也不打断。
    assert compute_streak([date(2027, 1, 1), today], today) == 1
    assert compute_streak([date(2027, 1, 1)], today) == 0
    # 超过 30 天连续不封顶。
    long_run = [today - timedelta(days=offset) for offset in range(45)]
    assert compute_streak(long_run, today) == 45
    # 仅更早的连续记录不构成当前打卡。
    assert compute_streak([today - timedelta(days=2), today - timedelta(days=3)], today) == 0


def test_build_period_stats_and_mastery_delta() -> None:
    from datetime import date

    from app.domain.learning_report import (
        build_period_stats,
        compute_mastery_delta,
    )

    start = date(2027, 1, 1)
    end = date(2027, 1, 7)
    stats = build_period_stats(
        start,
        end,
        {date(2027, 1, 1): (2, 1), date(2027, 1, 3): (0, 0), date(2027, 1, 5): (4, 3)},
    )
    assert stats.start == start and stats.end == end
    assert stats.answered == 6
    assert stats.correct == 4
    assert stats.correct_rate == 0.667
    assert stats.active_days == 2

    preview = build_period_stats(start, end, {date(2027, 1, 1): (1, 1)})
    assert preview.active_days == 1
    assert preview.correct_rate == 1.0

    assert compute_mastery_delta([]) is None
    assert compute_mastery_delta([(0.7, 0.5), (0.5, 0.8)]) == 0.05
    assert compute_mastery_delta([(0.5, 0.4)]) == -0.1


def test_classify_weak_point_moves_threshold_and_limit() -> None:
    from app.domain.learning_report import (
        WeakPointUnit,
        classify_weak_point_moves,
    )

    moves = classify_weak_point_moves(
        [
            WeakPointUnit("kp.a", "A", 0.7, 0.5),
            WeakPointUnit("kp.b", "B", 0.5, 0.8),
            WeakPointUnit("kp.c", "C", 0.8, 0.7),
            WeakPointUnit("kp.d", "D", 0.59, 0.6),
            WeakPointUnit("kp.e", "E", 0.6, 0.59),
        ]
    )
    assert [item.kp_code for item in moves.entered] == ["kp.a", "kp.e"]
    assert moves.entered[1].before == 0.6 and moves.entered[1].after == 0.59
    assert [item.kp_code for item in moves.exited] == ["kp.b", "kp.d"]

    many = [
        WeakPointUnit(f"kp.{index}", str(index), 0.5, 0.6 + 0.01 * (index + 1))
        for index in range(8)
    ]
    limited = classify_weak_point_moves(many)
    assert len(limited.exited) == 5
    assert limited.exited[0].kp_code == "kp.7"
    assert limited.entered == ()


def test_build_activity_fills_missing_days_and_computes_summary() -> None:
    today = date(2026, 12, 30)
    start = today - timedelta(days=6)
    calendar = build_activity(
        start,
        7,
        {
            start: (2, 1),
            today - timedelta(days=2): (3, 2),
            today - timedelta(days=1): (1, 1),
            today: (4, 3),
            today + timedelta(days=1): (9, 9),
            today - timedelta(days=30): (9, 9),
        },
    )
    assert calendar.start == start
    assert calendar.end == today
    assert len(calendar.days) == 7
    assert calendar.days[0] == ActivityDay(
        date=start, answered=2, correct_rate=0.5
    )
    assert calendar.days[1] == ActivityDay(
        date=start + timedelta(days=1), answered=0, correct_rate=None
    )
    assert calendar.days[-1] == ActivityDay(
        date=today, answered=4, correct_rate=0.75
    )
    assert calendar.total_answered == 10
    assert calendar.active_days == 4
    assert calendar.streak_days == 3


def test_build_activity_constants_and_empty_calendar() -> None:
    today = date(2026, 12, 30)
    start = today - timedelta(days=ACTIVITY_DAYS - 1)
    calendar = build_activity(start, ACTIVITY_DAYS, {})
    assert ACTIVITY_DAYS == 365
    assert len(calendar.days) == 365
    assert all(day.correct_rate is None for day in calendar.days)
    assert calendar.total_answered == 0
    assert calendar.active_days == 0
    assert calendar.streak_days == 0
