"""题目公共化审核用例边界。"""

from __future__ import annotations

from uuid import UUID

from app.application.review_ports import (
    BatchReviewItemCommand,
    BatchReviewReceipt,
    ReviewCommand,
    ReviewQueuePage,
    ReviewQueueQuery,
    ReviewResult,
    ReviewStore,
    SuspendCommand,
)
from app.domain.review import ReviewAction


class ReviewService:
    def __init__(self, store: ReviewStore) -> None:
        self._store = store

    async def list_queue(self, query: ReviewQueueQuery) -> ReviewQueuePage:
        return await self._store.list_queue(query)

    async def resolve(self, command: ReviewCommand) -> ReviewResult:
        return await self._store.resolve(command)

    async def suspend(self, command: SuspendCommand) -> ReviewResult:
        return await self._store.suspend(command)

    async def resolve_batch(
        self,
        *,
        action: ReviewAction,
        items: tuple[BatchReviewItemCommand, ...],
        actor_id: UUID,
        reason: str | None,
    ) -> BatchReviewReceipt:
        return await self._store.resolve_batch(
            action=action,
            items=items,
            actor_id=actor_id,
            reason=reason,
        )
