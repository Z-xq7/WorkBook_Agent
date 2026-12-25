"""自动组卷预览与确认创建用例。"""

from __future__ import annotations

import hashlib
import json
from uuid import UUID

from app.application.auth_ports import Clock
from app.application.workbook_ports import (
    PaperCandidateFilter,
    PaperCandidatePageView,
    PaperPreviewView,
    PaperRequest,
    WorkbookCreatedView,
    WorkbookStore,
)
from app.domain.paper import PaperStrategy


class WorkbookService:
    def __init__(
        self,
        *,
        store: WorkbookStore,
        clock: Clock,
    ) -> None:
        self._store = store
        self._clock = clock

    async def preview(
        self,
        *,
        user_id: UUID,
        command: PaperRequest,
    ) -> PaperPreviewView:
        now = self._clock.now()
        return await self._store.preview(
            user_id=user_id,
            command=command,
            seed=self._selection_seed(user_id, command),
            now=now,
        )

    async def preview_selection(
        self,
        *,
        user_id: UUID,
        command: PaperRequest,
        question_ids: tuple[UUID, ...],
    ) -> PaperPreviewView:
        now = self._clock.now()
        return await self._store.preview_selection(
            user_id=user_id,
            command=command,
            question_ids=question_ids,
            now=now,
        )

    async def list_candidates(
        self,
        *,
        user_id: UUID,
        command: PaperRequest,
        exclude_question_ids: tuple[UUID, ...],
        filters: PaperCandidateFilter,
    ) -> PaperCandidatePageView:
        now = self._clock.now()
        return await self._store.list_candidates(
            user_id=user_id,
            command=command,
            exclude_question_ids=exclude_question_ids,
            filters=filters,
            now=now,
        )

    async def create(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        command: PaperRequest,
        question_ids: tuple[UUID, ...],
    ) -> WorkbookCreatedView:
        now = self._clock.now()
        return await self._store.create(
            user_id=user_id,
            idempotency_key=idempotency_key,
            request_hash=self._request_hash(command, question_ids),
            command=command,
            question_ids=question_ids,
            selection_seed=self._selection_seed(user_id, command),
            now=now,
        )

    @staticmethod
    def _selection_seed(user_id: UUID, command: PaperRequest) -> int | None:
        if command.strategy is not PaperStrategy.RANDOM:
            return None
        payload: dict[str, object] = {
            "user_id": str(user_id),
            "subject_id": str(command.subject_id),
            "strategy": command.strategy.value,
            "total_count": command.total_count,
            "chapter_ids": sorted({str(value) for value in command.chapter_ids}),
            "knowledge_point_ids": sorted(
                {str(value) for value in command.knowledge_point_ids}
            ),
        }
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(canonical.encode("utf-8")).digest()
        return int.from_bytes(digest[:8], "big") % (2**31)

    @staticmethod
    def _request_hash(
        command: PaperRequest,
        question_ids: tuple[UUID, ...],
    ) -> str:
        payload: dict[str, object] = {
            "subject_id": str(command.subject_id),
            "strategy": command.strategy.value,
            "total_count": command.total_count,
            "chapter_ids": sorted({str(value) for value in command.chapter_ids}),
            "knowledge_point_ids": sorted(
                {str(value) for value in command.knowledge_point_ids}
            ),
            "question_ids": [str(value) for value in question_ids],
        }
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
