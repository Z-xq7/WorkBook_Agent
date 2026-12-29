"""练习册导出的应用层契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.export import (
    ExportFormat,
    ExportKind,
    ExportSnapshot,
)


class WorkbookNotFound(Exception):
    code = "WORKBOOK_NOT_FOUND"
    message = "导出记录不存在"


class WrongQuestionNotFound(Exception):
    code = "WRONG_QUESTION_NOT_FOUND"
    message = "错题不存在"


class WorkbookFileNotFound(Exception):
    code = "WORKBOOK_FILE_NOT_FOUND"
    message = "导出文件不存在"


class WorkbookSourceInvalid(Exception):
    code = "WORKBOOK_SOURCE_INVALID"
    message = "当前题源不支持导出"

    def __init__(self, message: str | None = None) -> None:
        self.message = message or type(self).message
        super().__init__(self.message)


class ExportActiveExists(Exception):
    code = "EXPORT_ACTIVE_EXISTS"
    message = "已有进行中的导出任务，请完成后再试"


class WorkbookStateInvalid(Exception):
    code = "WORKBOOK_STATE_INVALID"
    message = "当前导出状态不能执行该操作"

    def __init__(self, message: str | None = None) -> None:
        self.message = message or type(self).message
        super().__init__(self.message)


class ExportNotReady(Exception):
    code = "EXPORT_NOT_READY"
    message = "导出任务尚未完成"


class ExportFailed(Exception):
    code = "EXPORT_FAILED"
    message = "导出失败，请重试"


@dataclass(frozen=True, slots=True)
class WorkbookExportCreatedView:
    workbook_id: UUID
    task_id: UUID


@dataclass(frozen=True, slots=True)
class WorkbookExportFileView:
    kind: str
    format: str
    size_bytes: int
    created_at: datetime


@dataclass(frozen=True, slots=True)
class WorkbookExportItemView:
    id: UUID
    task_id: UUID
    source: str
    source_id: UUID | None
    title: str
    subject_name: str
    item_count: int
    replaced_count: int
    formats: tuple[str, ...]
    status: str
    progress: dict[str, int]
    error_code: str | None
    error_message: str | None
    files: tuple[WorkbookExportFileView, ...]
    created_at: datetime
    finished_at: datetime | None


@dataclass(frozen=True, slots=True)
class WorkbookExportPage:
    items: tuple[WorkbookExportItemView, ...]
    total: int
    page: int
    size: int


@dataclass(frozen=True, slots=True)
class WorkbookDownloadTarget:
    workbook_id: UUID
    kind: ExportKind
    format: ExportFormat
    storage_key: str
    title: str
    subject_name: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class WorkbookDownloadView:
    workbook_id: UUID
    kind: ExportKind
    format: ExportFormat
    title: str
    subject_name: str
    created_at: datetime
    content: bytes


class ObjectStorage(Protocol):
    async def put(self, key: str, content: bytes) -> None: ...

    async def read(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None: ...


class PdfRendererPort(Protocol):
    name: str

    def available(self) -> bool: ...

    def render(self, html: str) -> bytes: ...


class ExportSnapshotFreezer(Protocol):
    async def freeze_export_snapshot(
        self,
        paper_id: UUID,
        now: datetime,
    ) -> tuple[ExportSnapshot, UUID] | None: ...


class WorkbookExportStorePort(Protocol):
    async def find_idempotency(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> WorkbookExportCreatedView | None: ...

    async def freeze_exercise(
        self,
        *,
        user_id: UUID,
        exercise_id: UUID,
    ) -> tuple[ExportSnapshot, UUID]: ...

    async def freeze_wrong_questions(
        self,
        *,
        user_id: UUID,
        wrong_ids: tuple[UUID, ...],
    ) -> tuple[ExportSnapshot, UUID | None]: ...

    async def create_export(
        self,
        *,
        user_id: UUID,
        subject_id: UUID | None,
        snapshot: ExportSnapshot,
        formats: tuple[ExportFormat, ...],
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> WorkbookExportCreatedView: ...

    async def list_exports(
        self,
        *,
        user_id: UUID,
        page: int,
        size: int,
    ) -> WorkbookExportPage: ...

    async def get_export(
        self,
        *,
        user_id: UUID,
        workbook_id: UUID,
    ) -> WorkbookExportItemView: ...

    async def retry_export(
        self,
        *,
        user_id: UUID,
        workbook_id: UUID,
        now: datetime,
    ) -> WorkbookExportCreatedView: ...

    async def get_download_target(
        self,
        *,
        user_id: UUID,
        workbook_id: UUID,
        kind: ExportKind,
        fmt: ExportFormat,
    ) -> WorkbookDownloadTarget: ...
