"""管理端用量与运行参数 HTTP 响应模型。"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from app.application.usage_ports import (
    AdminUsageView,
    UsageFeatureRow,
    UsageGenerationStats,
    UsageModelRow,
    UsageMonthTotals,
    UsageWindow,
)
from app.domain.learning_report import (
    CalibrationTier,
    DifficultyCalibration,
)


class UsageWindowResponse(BaseModel):
    days: int
    start_date: date
    end_date: date

    @classmethod
    def from_view(cls, value: UsageWindow) -> UsageWindowResponse:
        return cls(days=value.days, start_date=value.start_date, end_date=value.end_date)


class UsageMonthResponse(BaseModel):
    label: str
    cost_yuan: float
    tokens_in: int
    tokens_out: int

    @classmethod
    def from_view(cls, value: UsageMonthTotals) -> UsageMonthResponse:
        return cls(
            label=value.label,
            cost_yuan=value.cost_yuan,
            tokens_in=value.tokens_in,
            tokens_out=value.tokens_out,
        )


class UsageFeatureResponse(BaseModel):
    feature: str
    label: str
    calls: int
    failed: int
    tokens_in: int
    tokens_out: int
    cost_yuan: float

    @classmethod
    def from_view(cls, value: UsageFeatureRow) -> UsageFeatureResponse:
        return cls(
            feature=value.feature,
            label=value.label,
            calls=value.calls,
            failed=value.failed,
            tokens_in=value.tokens_in,
            tokens_out=value.tokens_out,
            cost_yuan=value.cost_yuan,
        )


class UsageModelResponse(BaseModel):
    model: str
    model_source: str
    calls: int
    tokens_in: int
    tokens_out: int
    cost_yuan: float

    @classmethod
    def from_view(cls, value: UsageModelRow) -> UsageModelResponse:
        return cls(
            model=value.model,
            model_source=value.model_source,
            calls=value.calls,
            tokens_in=value.tokens_in,
            tokens_out=value.tokens_out,
            cost_yuan=value.cost_yuan,
        )


class UsageGenerationResponse(BaseModel):
    total: int
    succeeded: int
    failed: int
    cancelled: int
    success_rate: float | None

    @classmethod
    def from_view(cls, value: UsageGenerationStats) -> UsageGenerationResponse:
        return cls(
            total=value.total,
            succeeded=value.succeeded,
            failed=value.failed,
            cancelled=value.cancelled,
            success_rate=value.success_rate,
        )


class UsageCalibrationTierResponse(BaseModel):
    difficulty: str
    label: str
    target_rate: float
    actual_rate: float | None
    deviation: float | None
    answered: int

    @classmethod
    def from_view(cls, value: CalibrationTier) -> UsageCalibrationTierResponse:
        return cls(
            difficulty=value.difficulty,
            label=value.label,
            target_rate=value.target_rate,
            actual_rate=value.actual_rate,
            deviation=value.deviation,
            answered=value.answered,
        )


class UsageCalibrationResponse(BaseModel):
    sample_count: int
    mean_abs_deviation: float | None
    tiers: list[UsageCalibrationTierResponse]

    @classmethod
    def from_view(
        cls, value: DifficultyCalibration
    ) -> UsageCalibrationResponse:
        return cls(
            sample_count=value.sample_count,
            mean_abs_deviation=value.mean_abs_deviation,
            tiers=[UsageCalibrationTierResponse.from_view(tier) for tier in value.tiers],
        )


class UsageConfigItemResponse(BaseModel):
    key: str
    label: str
    value: str
    description: str


class AdminUsageResponse(BaseModel):
    window: UsageWindowResponse
    month: UsageMonthResponse
    by_feature: list[UsageFeatureResponse]
    by_model: list[UsageModelResponse]
    generation: UsageGenerationResponse
    calibration: UsageCalibrationResponse
    config: list[UsageConfigItemResponse]

    @classmethod
    def from_view(cls, value: AdminUsageView) -> AdminUsageResponse:
        return cls(
            window=UsageWindowResponse.from_view(value.window),
            month=UsageMonthResponse.from_view(value.month),
            by_feature=[UsageFeatureResponse.from_view(item) for item in value.by_feature],
            by_model=[UsageModelResponse.from_view(item) for item in value.by_model],
            generation=UsageGenerationResponse.from_view(value.generation),
            calibration=UsageCalibrationResponse.from_view(value.calibration),
            config=[
                UsageConfigItemResponse(
                    key=item.key,
                    label=item.label,
                    value=item.value,
                    description=item.description,
                )
                for item in value.config
            ],
        )
