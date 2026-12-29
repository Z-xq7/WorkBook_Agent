"""学情看板指标领域计算单元测试。"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.domain.learning_report import (
    ALLOWED_WINDOWS,
    DIFFICULTY_LABELS,
    DIFFICULTY_ORDER,
    TARGET_CORRECT_RATES,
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
