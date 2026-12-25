"""自动组卷练习的一键补题用例。"""

from __future__ import annotations

import hashlib
import json
from uuid import UUID

from app.application.auth_ports import Clock
from app.application.workbook_ports import (
    WorkbookSupplementCreatedView,
    WorkbookSupplementStore,
)


class WorkbookSupplementService:
    def __init__(
        self,
        *,
        store: WorkbookSupplementStore,
        clock: Clock,
        model: str,
        global_limit: int,
    ) -> None:
        self._store = store
        self._clock = clock
        self._model = model
        self._global_limit = global_limit

    async def supplement(
        self,
        *,
        user_id: UUID,
        exercise_id: UUID,
        idempotency_key: str,
    ) -> WorkbookSupplementCreatedView:
        return await self._store.create_supplement(
            user_id=user_id,
            exercise_id=exercise_id,
            idempotency_key=idempotency_key,
            request_hash=self._request_hash(exercise_id),
            model=self._model,
            global_limit=self._global_limit,
            now=self._clock.now(),
        )

    @staticmethod
    def _request_hash(exercise_id: UUID) -> str:
        canonical = json.dumps(
            {"exercise_id": str(exercise_id)},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
