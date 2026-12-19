"""所有者可见的只读练习查询用例。"""

from __future__ import annotations

from uuid import UUID

from app.application.exercise_ports import ExerciseDetailView, ExerciseQueryStore


class ExerciseQueryService:
    def __init__(self, store: ExerciseQueryStore) -> None:
        self._store = store

    async def get(
        self,
        exercise_id: UUID,
        user_id: UUID,
    ) -> ExerciseDetailView:
        return await self._store.get_for_user(exercise_id, user_id)
