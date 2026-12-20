"""题目公共化审核用例边界。"""

from __future__ import annotations

from app.application.review_ports import (
    ReviewCommand,
    ReviewQueuePage,
    ReviewQueueQuery,
    ReviewResult,
    ReviewStore,
)


class ReviewService:
    def __init__(self, store: ReviewStore) -> None:
        self._store = store

    async def list_queue(self, query: ReviewQueueQuery) -> ReviewQueuePage:
        return await self._store.list_queue(query)

    async def resolve(self, command: ReviewCommand) -> ReviewResult:
        return await self._store.resolve(command)
