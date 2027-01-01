"""所有者可见的只读练习查询用例。"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from uuid import UUID

from app.application.exercise_ports import (
    ExerciseCheckResultView,
    ExerciseDetailView,
    ExerciseHistoryPage,
    ExerciseQueryStore,
    ExerciseResultView,
    PracticeCheckCommand,
    SaveDraftCommand,
    SubmitAnswerCommand,
    SubmitExerciseCommand,
)
from app.domain.exercise_mode import ExerciseMode


class ExerciseQueryService:
    def __init__(self, store: ExerciseQueryStore) -> None:
        self._store = store

    async def get(
        self,
        exercise_id: UUID,
        user_id: UUID,
    ) -> ExerciseDetailView:
        return await self._store.get_for_user(exercise_id, user_id)

    async def save_draft(self, command: SaveDraftCommand) -> datetime:
        return await self._store.save_draft(command)

    async def history(
        self,
        *,
        user_id: UUID,
        status: str | None,
        page: int,
        size: int,
        day: date | None = None,
    ) -> ExerciseHistoryPage:
        return await self._store.list_history(
            user_id=user_id,
            status=status,
            page=page,
            size=size,
            day=day,
        )

    async def submit(
        self,
        *,
        exercise_id: UUID,
        user_id: UUID,
        idempotency_key: str,
        answers: tuple[SubmitAnswerCommand, ...],
    ) -> ExerciseResultView:
        normalized = answers
        payload = [
            {
                "item_id": str(item.item_id),
                "answer": {
                    "keys": sorted(key.upper() for key in item.answer.keys),
                    "judge_value": item.answer.judge_value,
                    "blanks": list(item.answer.blanks),
                    "text": item.answer.text,
                },
                "duration_ms": item.duration_ms,
            }
            for item in sorted(normalized, key=lambda value: str(value.item_id))
        ]
        digest = hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return await self._store.submit(
            SubmitExerciseCommand(
                exercise_id=exercise_id,
                user_id=user_id,
                idempotency_key=idempotency_key,
                request_hash=digest,
                answers=normalized,
            )
        )

    async def abandon(self, exercise_id: UUID, user_id: UUID) -> ExerciseDetailView:
        return await self._store.abandon(exercise_id, user_id)

    async def set_mode(
        self,
        exercise_id: UUID,
        user_id: UUID,
        mode: ExerciseMode,
    ) -> ExerciseMode:
        return await self._store.set_mode(exercise_id, user_id, mode)

    async def check_item(
        self,
        command: PracticeCheckCommand,
    ) -> ExerciseCheckResultView:
        return await self._store.check_item(command)

    async def result(self, exercise_id: UUID, user_id: UUID) -> ExerciseResultView:
        return await self._store.result(exercise_id, user_id)

    async def retry_reference_grades(
        self, exercise_id: UUID, user_id: UUID
    ) -> tuple[int, int, int]:
        return await self._store.retry_reference_grades(exercise_id, user_id)
