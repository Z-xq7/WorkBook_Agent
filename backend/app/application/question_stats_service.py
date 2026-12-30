"""题库质量统计用例边界。"""

from __future__ import annotations

from uuid import UUID

from app.application.question_stats_ports import QuestionStatsStore, QuestionStatsView
from app.domain.question_stats import DEFAULT_TREND_WINDOW_DAYS


class QuestionStatsService:
    def __init__(self, store: QuestionStatsStore) -> None:
        self._store = store

    async def get_stats(
        self, subject_id: UUID, *, days: int = DEFAULT_TREND_WINDOW_DAYS
    ) -> QuestionStatsView:
        return await self._store.stats_for_subject(subject_id, days=days)
