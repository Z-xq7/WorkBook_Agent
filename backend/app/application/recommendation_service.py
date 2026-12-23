"""薄弱点推荐查询与一键生成用例。"""

from __future__ import annotations

import hashlib
import json
from uuid import UUID

from app.application.auth_ports import Clock
from app.application.generation_ports import (
    GenerationScopeInvalid,
    GenerationTaskCreated,
)
from app.application.recommendation_ports import (
    CreateRecommendationTaskCommand,
    RecommendationOverview,
    RecommendationStore,
)
from app.domain.recommendation import (
    RECOMMENDATION_QUESTION_TOTAL,
    recommend,
)


class RecommendationService:
    def __init__(
        self,
        *,
        store: RecommendationStore,
        model: str,
        global_limit: int,
        clock: Clock,
    ) -> None:
        self._store = store
        self._model = model
        self._global_limit = global_limit
        self._clock = clock

    async def overview(
        self,
        *,
        user_id: UUID,
        subject_id: UUID | None,
    ) -> RecommendationOverview:
        now = self._clock.now()
        points = await self._store.load_points(
            user_id=user_id,
            subject_id=subject_id,
            now=now,
        )
        return RecommendationOverview(
            generated_at=now,
            items=recommend(points, now=now, subject_id=subject_id),
        )

    async def start(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        command: CreateRecommendationTaskCommand,
    ) -> GenerationTaskCreated:
        if self._model != "deepseek-flash":
            raise GenerationScopeInvalid("当前只允许使用 deepseek-flash")
        return await self._store.create_recommendation_task(
            user_id=user_id,
            idempotency_key=idempotency_key,
            request_hash=self._request_hash(command),
            command=command,
            model=self._model,
            global_limit=self._global_limit,
        )

    def _request_hash(self, command: CreateRecommendationTaskCommand) -> str:
        payload: dict[str, object] = {
            "kp_id": str(command.kp_id),
            "path": command.path.value,
            "count": RECOMMENDATION_QUESTION_TOTAL,
            "model": self._model,
            "source": "recommendation",
        }
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
