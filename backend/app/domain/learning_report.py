"""学情看板的指标口径与纯计算。"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.domain.knowledge import Difficulty

ALLOWED_WINDOWS: tuple[int, ...] = (7, 30)
DEFAULT_WINDOW_DAYS = 30
DIFFICULTY_ORDER: tuple[Difficulty, ...] = (
    Difficulty.BASIC,
    Difficulty.INTERMEDIATE,
    Difficulty.ADVANCED,
)
# 期望正确率沿用概要设计 5.8 的三档目标值。
TARGET_CORRECT_RATES: dict[str, Decimal] = {
    Difficulty.BASIC.value: Decimal("0.85"),
    Difficulty.INTERMEDIATE.value: Decimal("0.65"),
    Difficulty.ADVANCED.value: Decimal("0.45"),
}
DIFFICULTY_LABELS: dict[str, str] = {
    Difficulty.BASIC.value: "基础",
    Difficulty.INTERMEDIATE.value: "提高",
    Difficulty.ADVANCED.value: "进阶",
}
RATE_DECIMALS = Decimal("0.001")


@dataclass(frozen=True, slots=True)
class TrendPoint:
    date: date
    answered: int
    correct: int
    correct_rate: float | None


@dataclass(frozen=True, slots=True)
class WrongDigestion:
    active: int
    mastered: int
    removed: int
    total: int
    rate: float | None


@dataclass(frozen=True, slots=True)
class CalibrationTier:
    difficulty: str
    label: str
    target_rate: float
    actual_rate: float | None
    deviation: float | None
    answered: int


@dataclass(frozen=True, slots=True)
class DifficultyCalibration:
    sample_count: int
    mean_abs_deviation: float | None
    tiers: tuple[CalibrationTier, ...]


def rate_decimal(numerator: int, denominator: int) -> Decimal | None:
    """返回未舍入的比率，分母非正数时无意义。"""
    if denominator <= 0:
        return None
    return Decimal(numerator) / Decimal(denominator)


def round_rate(value: Decimal) -> float:
    """比率统一四舍五入保留 3 位小数。"""
    return float(value.quantize(RATE_DECIMALS, rounding=ROUND_HALF_UP))


def ratio(numerator: int, denominator: int) -> float | None:
    raw = rate_decimal(numerator, denominator)
    return None if raw is None else round_rate(raw)


def build_trend(
    start: date,
    days: int,
    daily_counts: Mapping[date, tuple[int, int]],
) -> list[TrendPoint]:
    """按连续自然日补零生成趋势点，窗口外日期不参与。"""
    points: list[TrendPoint] = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        answered, correct = daily_counts.get(day, (0, 0))
        points.append(
            TrendPoint(
                date=day,
                answered=answered,
                correct=correct,
                correct_rate=ratio(correct, answered),
            )
        )
    return points


def compute_streak(active_days: Iterable[date], today: date) -> int:
    """截止今天的连续打卡天数：今天未作答时从昨天起算，断档即停，不封顶。"""
    days = set(active_days)
    cursor = today if today in days else today - timedelta(days=1)
    count = 0
    while cursor in days:
        count += 1
        cursor -= timedelta(days=1)
    return count


def compute_digestion(counts: Mapping[str, int]) -> WrongDigestion:
    """错题消化率只计待复习与已掌握，手动移除不计入分子分母。"""
    active = int(counts.get("active", 0))
    mastered = int(counts.get("mastered", 0))
    removed = int(counts.get("removed", 0))
    return WrongDigestion(
        active=active,
        mastered=mastered,
        removed=removed,
        total=active + mastered + removed,
        rate=ratio(mastered, active + mastered),
    )


def compute_calibration(counts: Mapping[str, tuple[int, int]]) -> DifficultyCalibration:
    """按自评难度三档统计实测正确率与作答加权平均绝对偏差。"""
    tiers: list[CalibrationTier] = []
    sample_count = 0
    weighted_deviation = Decimal(0)
    for difficulty in DIFFICULTY_ORDER:
        key = difficulty.value
        answered, correct = counts.get(key, (0, 0))
        target = TARGET_CORRECT_RATES[key]
        actual_rate: float | None = None
        deviation: float | None = None
        if answered > 0:
            actual_raw = Decimal(correct) / Decimal(answered)
            deviation_raw = abs(actual_raw - target)
            actual_rate = round_rate(actual_raw)
            deviation = round_rate(deviation_raw)
            weighted_deviation += deviation_raw * answered
        sample_count += answered
        tiers.append(
            CalibrationTier(
                difficulty=key,
                label=DIFFICULTY_LABELS[key],
                target_rate=float(target),
                actual_rate=actual_rate,
                deviation=deviation,
                answered=answered,
            )
        )
    mean_abs_deviation = (
        round_rate(weighted_deviation / Decimal(sample_count)) if sample_count > 0 else None
    )
    return DifficultyCalibration(
        sample_count=sample_count,
        mean_abs_deviation=mean_abs_deviation,
        tiers=tuple(tiers),
    )
