"""管理端用量与运行参数的应用层契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from app.domain.learning_report import DifficultyCalibration


@dataclass(frozen=True, slots=True)
class UsageWindow:
    days: int
    start_date: date
    end_date: date


@dataclass(frozen=True, slots=True)
class UsageMonthTotals:
    label: str
    cost_yuan: float
    tokens_in: int
    tokens_out: int


@dataclass(frozen=True, slots=True)
class UsageFeatureRow:
    feature: str
    label: str
    calls: int
    failed: int
    tokens_in: int
    tokens_out: int
    cost_yuan: float


@dataclass(frozen=True, slots=True)
class UsageModelRow:
    model: str
    model_source: str
    calls: int
    tokens_in: int
    tokens_out: int
    cost_yuan: float


@dataclass(frozen=True, slots=True)
class UsageGenerationStats:
    total: int
    succeeded: int
    failed: int
    cancelled: int
    success_rate: float | None


@dataclass(frozen=True, slots=True)
class ConfigItem:
    key: str
    label: str
    value: str
    description: str


@dataclass(frozen=True, slots=True)
class AdminUsageView:
    window: UsageWindow
    month: UsageMonthTotals
    by_feature: tuple[UsageFeatureRow, ...]
    by_model: tuple[UsageModelRow, ...]
    generation: UsageGenerationStats
    calibration: DifficultyCalibration
    config: tuple[ConfigItem, ...]


class AdminUsageStore(Protocol):
    async def feature_rows(
        self, start_at: datetime, end_at: datetime
    ) -> list[UsageFeatureRow]: ...

    async def model_rows(
        self, start_at: datetime, end_at: datetime
    ) -> list[UsageModelRow]: ...

    async def generation_stats(
        self, start_at: datetime, end_at: datetime
    ) -> tuple[int, int, int, int]: ...

    async def month_totals(
        self, start_at: datetime, end_at: datetime
    ) -> tuple[float, int, int]: ...

    async def calibration(
        self, start_at: datetime, end_at: datetime
    ) -> DifficultyCalibration: ...
