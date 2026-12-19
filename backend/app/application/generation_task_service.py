"""生成任务创建、查询与取消用例。"""

from __future__ import annotations

import hashlib
import json
from uuid import UUID

from app.application.generation_ports import (
    CreateGenerationTaskCommand,
    GenerationTaskCreated,
    GenerationTaskStore,
    GenerationTaskView,
)
from app.domain.knowledge import BloomLevel


class GenerationTaskService:
    def __init__(
        self,
        *,
        store: GenerationTaskStore,
        model: str,
        global_limit: int,
    ) -> None:
        self._store = store
        self._model = model
        self._global_limit = global_limit

    async def create(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        command: CreateGenerationTaskCommand,
    ) -> GenerationTaskCreated:
        normalized = CreateGenerationTaskCommand(
            subject_id=command.subject_id,
            knowledge_point_ids=tuple(
                sorted(set(command.knowledge_point_ids))
            ),
            question_counts={
                question_type: count
                for question_type, count in sorted(
                    command.question_counts.items(),
                    key=lambda item: item[0].value,
                )
            },
            difficulty=command.difficulty,
            bloom_levels=tuple(
                level
                for level in BloomLevel
                if level in set(command.bloom_levels)
            ),
            model=self._model,
        )
        request_hash = self._request_hash(normalized)
        return await self._store.create_task(
            user_id=user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            command=normalized,
            global_limit=self._global_limit,
        )

    async def get(self, task_id: UUID, user_id: UUID) -> GenerationTaskView:
        return await self._store.get_task_for_user(task_id, user_id)

    async def cancel(self, task_id: UUID, user_id: UUID) -> GenerationTaskView:
        return await self._store.cancel_task(task_id, user_id)

    @staticmethod
    def _request_hash(command: CreateGenerationTaskCommand) -> str:
        payload: dict[str, object] = {
            "subject_id": str(command.subject_id),
            "knowledge_point_ids": [
                str(value) for value in command.knowledge_point_ids
            ],
            "question_counts": {
                question_type.value: count
                for question_type, count in command.question_counts.items()
            },
            "difficulty": (
                "auto"
                if command.difficulty is None
                else command.difficulty.value
            ),
            "bloom_levels": [level.value for level in command.bloom_levels],
            "model": command.model,
        }
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
