"""管理端用量与运行参数只读视图编排。"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from app.application.auth_ports import Clock
from app.application.usage_ports import (
    AdminUsageStore,
    AdminUsageView,
    ConfigItem,
    UsageFeatureRow,
    UsageGenerationStats,
    UsageMonthTotals,
    UsageWindow,
)
from app.core.beijing_time import BEIJING
from app.core.config import Settings
from app.domain.usage import (
    CONFIG_SPECS,
    feature_label,
    format_config_value,
    success_rate,
)


class _SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


def _beijing_today(now: datetime) -> date:
    return now.astimezone(BEIJING).date()


class AdminUsageService:
    def __init__(
        self,
        store: AdminUsageStore,
        settings: Settings,
        clock: Clock | None = None,
    ) -> None:
        self._store = store
        self._settings = settings
        self._clock: Clock = clock or _SystemClock()

    async def get_usage(self, days: int) -> AdminUsageView:
        now = self._clock.now()
        today = _beijing_today(now)
        start_date = today - timedelta(days=days - 1)
        start_at = datetime.combine(start_date, time.min, tzinfo=BEIJING)
        end_at = datetime.combine(today + timedelta(days=1), time.min, tzinfo=BEIJING)
        month_start = today.replace(day=1)
        month_start_at = datetime.combine(month_start, time.min, tzinfo=BEIJING)

        raw_features = await self._store.feature_rows(start_at, end_at)
        features = tuple(
            UsageFeatureRow(
                feature=row.feature,
                label=feature_label(row.feature),
                calls=row.calls,
                failed=row.failed,
                tokens_in=row.tokens_in,
                tokens_out=row.tokens_out,
                cost_yuan=row.cost_yuan,
            )
            for row in raw_features
        )
        models = tuple(await self._store.model_rows(start_at, end_at))
        total, succeeded, failed, cancelled = await self._store.generation_stats(
            start_at, end_at
        )
        month_cost, month_in, month_out = await self._store.month_totals(
            month_start_at, end_at
        )
        calibration = await self._store.calibration(start_at, end_at)
        config = tuple(self._config_items())
        return AdminUsageView(
            window=UsageWindow(days=days, start_date=start_date, end_date=today),
            month=UsageMonthTotals(
                label=today.strftime("%Y-%m"),
                cost_yuan=round(month_cost, 6),
                tokens_in=month_in,
                tokens_out=month_out,
            ),
            by_feature=features,
            by_model=models,
            generation=UsageGenerationStats(
                total=total,
                succeeded=succeeded,
                failed=failed,
                cancelled=cancelled,
                success_rate=success_rate(succeeded, failed),
            ),
            calibration=calibration,
            config=config,
        )

    def _config_items(self) -> list[ConfigItem]:
        items: list[ConfigItem] = []
        for spec in CONFIG_SPECS:
            raw = getattr(self._settings, spec.key, None)
            items.append(
                ConfigItem(
                    key=spec.key,
                    label=spec.label,
                    value=format_config_value(raw)
                    if raw is not None
                    else "未配置",
                    description=spec.description,
                )
            )
        return items
