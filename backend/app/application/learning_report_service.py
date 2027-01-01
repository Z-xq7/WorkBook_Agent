"""学情看板用例边界。"""

from __future__ import annotations

from uuid import UUID

from app.application.learning_report_ports import (
    LearningReportStore,
    LearningReportView,
)
from app.core.beijing_time import beijing_today
from app.domain.learning_report import ALLOWED_WINDOWS, ActivityCalendar


class LearningReportService:
    def __init__(self, store: LearningReportStore) -> None:
        self._store = store

    async def get_report(
        self,
        user_id: UUID,
        subject_id: UUID | None,
        days: int,
    ) -> LearningReportView:
        if days not in ALLOWED_WINDOWS:
            raise ValueError("不支持的统计时间范围")
        return await self._store.report(user_id, subject_id, days, beijing_today())

    async def get_activity(
        self,
        user_id: UUID,
        subject_id: UUID | None,
    ) -> ActivityCalendar:
        return await self._store.activity(user_id, subject_id, beijing_today())
