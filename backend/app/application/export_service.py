"""练习册导出用例：创建、查询、重试与鉴权下载。"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from uuid import UUID

from app.application.auth_ports import Clock
from app.application.export_ports import (
    ExportSnapshotFreezer,
    ObjectStorage,
    WorkbookDownloadView,
    WorkbookExportCreatedView,
    WorkbookExportItemView,
    WorkbookExportPage,
    WorkbookExportStorePort,
    WorkbookFileNotFound,
)
from app.domain.export import (
    ExportFormat,
    ExportKind,
    ExportSource,
    normalize_formats,
    normalize_source,
)
from app.domain.preset import PresetPaperUnavailable


class WorkbookExportService:
    def __init__(
        self,
        *,
        store: WorkbookExportStorePort,
        preset_store: ExportSnapshotFreezer,
        storage: ObjectStorage,
        clock: Clock,
    ) -> None:
        self._store = store
        self._preset_store = preset_store
        self._storage = storage
        self._clock = clock

    async def create(
        self,
        *,
        user_id: UUID,
        source: str | ExportSource,
        source_id: UUID,
        formats: Sequence[str] | None,
        idempotency_key: str,
    ) -> WorkbookExportCreatedView:
        normalized_source = normalize_source(source)
        normalized_formats = normalize_formats(formats)
        request_hash = self._request_hash(
            normalized_source, source_id, normalized_formats
        )
        now = self._clock.now()
        existing = await self._store.find_idempotency(
            user_id=user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            now=now,
        )
        if existing is not None:
            return existing
        if normalized_source is ExportSource.PRESET_PAPER:
            frozen = await self._preset_store.freeze_export_snapshot(
                source_id, now
            )
            if frozen is None:
                raise PresetPaperUnavailable()
        else:
            frozen = await self._store.freeze_exercise(
                user_id=user_id,
                exercise_id=source_id,
            )
        snapshot, subject_id = frozen
        return await self._store.create_export(
            user_id=user_id,
            subject_id=subject_id,
            snapshot=snapshot,
            formats=normalized_formats,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            now=now,
        )

    async def create_wrong_export(
        self,
        *,
        user_id: UUID,
        wrong_ids: Sequence[UUID],
        formats: Sequence[str] | None,
        idempotency_key: str,
    ) -> WorkbookExportCreatedView:
        unique_ids = tuple(dict.fromkeys(wrong_ids))
        normalized_formats = normalize_formats(formats)
        request_hash = self._wrong_request_hash(unique_ids, normalized_formats)
        now = self._clock.now()
        existing = await self._store.find_idempotency(
            user_id=user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            now=now,
        )
        if existing is not None:
            return existing
        snapshot, subject_id = await self._store.freeze_wrong_questions(
            user_id=user_id,
            wrong_ids=unique_ids,
        )
        return await self._store.create_export(
            user_id=user_id,
            subject_id=subject_id,
            snapshot=snapshot,
            formats=normalized_formats,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            now=now,
        )

    async def list_exports(
        self,
        *,
        user_id: UUID,
        page: int,
        size: int,
    ) -> WorkbookExportPage:
        return await self._store.list_exports(
            user_id=user_id, page=page, size=size
        )

    async def get_export(
        self,
        *,
        user_id: UUID,
        workbook_id: UUID,
    ) -> WorkbookExportItemView:
        return await self._store.get_export(
            user_id=user_id, workbook_id=workbook_id
        )

    async def retry(
        self,
        *,
        user_id: UUID,
        workbook_id: UUID,
    ) -> WorkbookExportCreatedView:
        return await self._store.retry_export(
            user_id=user_id,
            workbook_id=workbook_id,
            now=self._clock.now(),
        )

    async def download(
        self,
        *,
        user_id: UUID,
        workbook_id: UUID,
        kind: ExportKind,
        fmt: ExportFormat,
    ) -> WorkbookDownloadView:
        target = await self._store.get_download_target(
            user_id=user_id,
            workbook_id=workbook_id,
            kind=kind,
            fmt=fmt,
        )
        try:
            content = await self._storage.read(target.storage_key)
        except (FileNotFoundError, OSError, ValueError):
            raise WorkbookFileNotFound() from None
        return WorkbookDownloadView(
            workbook_id=target.workbook_id,
            kind=target.kind,
            format=target.format,
            title=target.title,
            subject_name=target.subject_name,
            created_at=target.created_at,
            content=content,
        )

    @staticmethod
    def _request_hash(
        source: ExportSource,
        source_id: UUID,
        formats: Sequence[ExportFormat],
    ) -> str:
        payload = {
            "source": source.value,
            "source_id": str(source_id),
            "formats": sorted(fmt.value for fmt in formats),
        }
        return _canonical_hash(payload)

    @staticmethod
    def _wrong_request_hash(
        wrong_ids: Sequence[UUID],
        formats: Sequence[ExportFormat],
    ) -> str:
        payload = {
            "source": ExportSource.WRONG_QUESTIONS.value,
            "wrong_ids": sorted(str(value) for value in wrong_ids),
            "formats": sorted(fmt.value for fmt in formats),
        }
        return _canonical_hash(payload)


def _canonical_hash(payload: Mapping[str, object]) -> str:
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
