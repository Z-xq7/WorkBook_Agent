"""错因变式任务创建用例。"""

from __future__ import annotations

import hashlib
import json
from uuid import UUID

from app.application.generation_ports import (
    GenerationScopeInvalid,
    GenerationTaskCreated,
)
from app.application.variant_ports import (
    CreateVariantTaskCommand,
    VariantTaskStore,
)


class VariantTaskService:
    def __init__(
        self,
        *,
        store: VariantTaskStore,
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
        command: CreateVariantTaskCommand,
    ) -> GenerationTaskCreated:
        if self._model != "deepseek-flash":
            raise GenerationScopeInvalid("当前只允许使用 deepseek-flash")
        request_hash = self._request_hash(command)
        return await self._store.create_variant_task(
            user_id=user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            command=command,
            global_limit=self._global_limit,
        )

    def _request_hash(self, command: CreateVariantTaskCommand) -> str:
        payload: dict[str, object] = {
            "wrong_id": str(command.wrong_id),
            "error_cause": (
                None
                if command.error_cause is None
                else command.error_cause.value
            ),
            "count": command.count,
            "model": self._model,
        }
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
