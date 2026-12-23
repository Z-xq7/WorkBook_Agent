"""预置练习册用例：书架、详情、开练与管理端编排。"""

from __future__ import annotations

import hashlib
import json
from uuid import UUID

from app.application.auth_ports import Clock
from app.application.preset_paper_ports import (
    PresetAdminDetailView,
    PresetAdminFilters,
    PresetAdminPage,
    PresetAdminQuestionPage,
    PresetPaperDetailView,
    PresetPaperStore,
    PresetPaperWrite,
    PresetQuestionFilters,
    PresetShelfFilters,
    PresetShelfPage,
    PresetStartView,
)

PRESET_START_OPERATION = "preset_paper.start"


class PresetPaperService:
    def __init__(
        self,
        *,
        store: PresetPaperStore,
        clock: Clock,
    ) -> None:
        self._store = store
        self._clock = clock

    async def list_shelf(
        self,
        *,
        user_id: UUID,
        filters: PresetShelfFilters,
        page: int,
        size: int,
    ) -> PresetShelfPage:
        return await self._store.list_shelf(
            user_id=user_id,
            filters=filters,
            page=page,
            size=size,
            now=self._clock.now(),
        )

    async def get_detail(
        self,
        *,
        user_id: UUID,
        paper_id: UUID,
    ) -> PresetPaperDetailView:
        return await self._store.get_detail(
            user_id=user_id,
            paper_id=paper_id,
            now=self._clock.now(),
        )

    async def start(
        self,
        *,
        user_id: UUID,
        paper_id: UUID,
        append_weak_count: int,
        idempotency_key: str,
    ) -> PresetStartView:
        return await self._store.start(
            user_id=user_id,
            paper_id=paper_id,
            append_weak_count=append_weak_count,
            idempotency_key=idempotency_key,
            request_hash=self._request_hash(paper_id, append_weak_count),
            now=self._clock.now(),
        )

    async def list_admin(
        self,
        *,
        filters: PresetAdminFilters,
        page: int,
        size: int,
    ) -> PresetAdminPage:
        return await self._store.list_admin(
            filters=filters,
            page=page,
            size=size,
            now=self._clock.now(),
        )

    async def get_admin(self, *, paper_id: UUID) -> PresetAdminDetailView:
        return await self._store.get_admin(
            paper_id=paper_id,
            now=self._clock.now(),
        )

    async def create(
        self,
        *,
        actor_id: UUID,
        payload: PresetPaperWrite,
    ) -> PresetAdminDetailView:
        return await self._store.create(
            actor_id=actor_id,
            payload=payload,
            now=self._clock.now(),
        )

    async def update(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
        payload: PresetPaperWrite,
        expected_version: int,
    ) -> PresetAdminDetailView:
        return await self._store.update(
            actor_id=actor_id,
            paper_id=paper_id,
            payload=payload,
            expected_version=expected_version,
            now=self._clock.now(),
        )

    async def delete(self, *, actor_id: UUID, paper_id: UUID) -> None:
        await self._store.delete(
            actor_id=actor_id,
            paper_id=paper_id,
            now=self._clock.now(),
        )

    async def copy(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
        title: str | None,
    ) -> PresetAdminDetailView:
        return await self._store.copy(
            actor_id=actor_id,
            paper_id=paper_id,
            title=title,
            now=self._clock.now(),
        )

    async def publish(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
        expected_version: int,
    ) -> PresetAdminDetailView:
        return await self._store.publish(
            actor_id=actor_id,
            paper_id=paper_id,
            expected_version=expected_version,
            now=self._clock.now(),
        )

    async def offline(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
        expected_version: int,
    ) -> PresetAdminDetailView:
        return await self._store.offline(
            actor_id=actor_id,
            paper_id=paper_id,
            expected_version=expected_version,
            now=self._clock.now(),
        )

    async def validate(
        self,
        *,
        actor_id: UUID,
        paper_id: UUID,
    ) -> PresetAdminDetailView:
        return await self._store.validate(
            actor_id=actor_id,
            paper_id=paper_id,
            now=self._clock.now(),
        )

    async def list_questions(
        self,
        *,
        filters: PresetQuestionFilters,
        page: int,
        size: int,
    ) -> PresetAdminQuestionPage:
        return await self._store.list_questions(
            filters=filters,
            page=page,
            size=size,
        )

    @staticmethod
    def _request_hash(paper_id: UUID, append_weak_count: int) -> str:
        payload = {
            "paper_id": str(paper_id).lower(),
            "append_weak_count": append_weak_count,
        }
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
