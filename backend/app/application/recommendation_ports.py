"""薄弱点推荐的应用层契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.application.generation_ports import GenerationTaskCreated
from app.domain.recommendation import (
    RecommendationItem,
    RecommendationPath,
    RecommendationPointState,
)


class RecommendationPointNotFound(Exception):
    code = "KNOWLEDGE_POINT_NOT_FOUND"

    def __init__(self, message: str = "知识点不存在或已停用") -> None:
        super().__init__(message)
        self.message = message


class RecommendationPathUnavailable(Exception):
    code = "RECOMMENDATION_PATH_UNAVAILABLE"

    def __init__(
        self,
        message: str = "当前学情下该推荐路径不可用，请刷新推荐后重试",
    ) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True, slots=True)
class CreateRecommendationTaskCommand:
    kp_id: UUID
    path: RecommendationPath


@dataclass(frozen=True, slots=True)
class RecommendationOverview:
    generated_at: datetime
    items: tuple[RecommendationItem, ...]


class RecommendationStore(Protocol):
    async def load_points(
        self,
        *,
        user_id: UUID,
        subject_id: UUID | None,
        now: datetime,
    ) -> tuple[RecommendationPointState, ...]: ...

    async def create_recommendation_task(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        request_hash: str,
        command: CreateRecommendationTaskCommand,
        model: str,
        global_limit: int,
    ) -> GenerationTaskCreated: ...
