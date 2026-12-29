"""练习册导出 HTTP 请求与响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.application.export_ports import (
    WorkbookExportCreatedView,
    WorkbookExportFileView,
    WorkbookExportItemView,
    WorkbookExportPage,
)
from app.interfaces.http.generation_schemas import StrictSchema

ExportFormatLiteral = Literal["docx", "pdf", "markdown"]


class ExportFormatsRequest(StrictSchema):
    formats: list[ExportFormatLiteral] = Field(
        default=["pdf"],
        min_length=1,
        max_length=3,
    )


class WorkbookExportCreateRequest(StrictSchema):
    source: Literal["preset_paper", "exercise"]
    source_id: UUID
    formats: list[ExportFormatLiteral] = Field(
        default=["pdf"],
        min_length=1,
        max_length=3,
    )


class WrongExportCreateRequest(StrictSchema):
    wrong_ids: list[UUID] = Field(min_length=1, max_length=200)
    formats: list[ExportFormatLiteral] = Field(
        default=["pdf"],
        min_length=1,
        max_length=3,
    )

    @field_validator("wrong_ids")
    @classmethod
    def unique_wrong_ids(cls, values: list[UUID]) -> list[UUID]:
        return list(dict.fromkeys(values))


class WorkbookExportCreatedResponse(BaseModel):
    workbook_id: UUID
    task_id: UUID

    @classmethod
    def from_view(cls, view: WorkbookExportCreatedView) -> WorkbookExportCreatedResponse:
        return cls(workbook_id=view.workbook_id, task_id=view.task_id)


class WorkbookExportFileResponse(BaseModel):
    kind: str
    format: str
    size_bytes: int
    created_at: datetime

    @classmethod
    def from_view(cls, view: WorkbookExportFileView) -> WorkbookExportFileResponse:
        return cls(
            kind=view.kind,
            format=view.format,
            size_bytes=view.size_bytes,
            created_at=view.created_at,
        )


class WorkbookExportItemResponse(BaseModel):
    id: UUID
    task_id: UUID
    source: str
    source_id: UUID | None
    title: str
    subject_name: str
    item_count: int
    replaced_count: int
    formats: list[str]
    status: str
    progress: dict[str, int]
    error_code: str | None
    error_message: str | None
    files: list[WorkbookExportFileResponse]
    created_at: datetime
    finished_at: datetime | None

    @classmethod
    def from_view(cls, view: WorkbookExportItemView) -> WorkbookExportItemResponse:
        return cls(
            id=view.id,
            task_id=view.task_id,
            source=view.source,
            source_id=view.source_id,
            title=view.title,
            subject_name=view.subject_name,
            item_count=view.item_count,
            replaced_count=view.replaced_count,
            formats=list(view.formats),
            status=view.status,
            progress=dict(view.progress),
            error_code=view.error_code,
            error_message=view.error_message,
            files=[
                WorkbookExportFileResponse.from_view(file) for file in view.files
            ],
            created_at=view.created_at,
            finished_at=view.finished_at,
        )


class WorkbookExportPageResponse(BaseModel):
    items: list[WorkbookExportItemResponse]
    total: int
    page: int
    size: int

    @classmethod
    def from_page(cls, page: WorkbookExportPage) -> WorkbookExportPageResponse:
        return cls(
            items=[WorkbookExportItemResponse.from_view(item) for item in page.items],
            total=page.total,
            page=page.page,
            size=page.size,
        )
