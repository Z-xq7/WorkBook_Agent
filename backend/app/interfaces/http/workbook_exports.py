"""练习册双卷导出与导出记录接口。"""

from __future__ import annotations

from datetime import timedelta, timezone
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response

from app.application.export_service import WorkbookExportService
from app.domain.accounts import User
from app.domain.export import (
    ExportFormat,
    ExportKind,
    ExportSource,
    build_export_filename,
)
from app.interfaces.http.dependencies import (
    get_current_user,
    get_workbook_export_service,
)
from app.interfaces.http.idempotency import require_idempotency_key
from app.interfaces.http.workbook_export_schemas import (
    ExportFormatsRequest,
    WorkbookExportCreatedResponse,
    WorkbookExportCreateRequest,
    WorkbookExportItemResponse,
    WorkbookExportPageResponse,
    WrongExportCreateRequest,
)

router = APIRouter(prefix="/workbooks", tags=["练习册导出"])
preset_export_router = APIRouter(prefix="/preset-papers", tags=["练习册导出"])
wrong_export_router = APIRouter(prefix="/wrong-questions", tags=["练习册导出"])
_BEIJING_OFFSET_SECONDS = 8 * 3600
_MEDIA_TYPES: dict[ExportFormat, str] = {
    ExportFormat.DOCX: (
        "application/vnd.openxmlformats-officedocument."
        "wordprocessingml.document"
    ),
    ExportFormat.PDF: "application/pdf",
    ExportFormat.MARKDOWN: "text/markdown",
}


@preset_export_router.post(
    "/{paper_id}/export",
    response_model=WorkbookExportCreatedResponse,
    status_code=202,
)
async def export_preset_paper(
    paper_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[WorkbookExportService, Depends(get_workbook_export_service)],
    payload: ExportFormatsRequest | None = None,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> WorkbookExportCreatedResponse:
    key = require_idempotency_key(idempotency_key)
    view = await service.create(
        user_id=user.id,
        source=ExportSource.PRESET_PAPER,
        source_id=paper_id,
        formats=None if payload is None else payload.formats,
        idempotency_key=key,
    )
    return WorkbookExportCreatedResponse.from_view(view)


@wrong_export_router.post(
    "/export",
    response_model=WorkbookExportCreatedResponse,
    status_code=202,
)
async def create_wrong_questions_export(
    payload: WrongExportCreateRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[WorkbookExportService, Depends(get_workbook_export_service)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> WorkbookExportCreatedResponse:
    key = require_idempotency_key(idempotency_key)
    view = await service.create_wrong_export(
        user_id=user.id,
        wrong_ids=payload.wrong_ids,
        formats=payload.formats,
        idempotency_key=key,
    )
    return WorkbookExportCreatedResponse.from_view(view)


@router.post(
    "",
    response_model=WorkbookExportCreatedResponse,
    status_code=202,
)
async def create_workbook_export(
    payload: WorkbookExportCreateRequest,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[WorkbookExportService, Depends(get_workbook_export_service)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> WorkbookExportCreatedResponse:
    key = require_idempotency_key(idempotency_key)
    view = await service.create(
        user_id=user.id,
        source=payload.source,
        source_id=payload.source_id,
        formats=payload.formats,
        idempotency_key=key,
    )
    return WorkbookExportCreatedResponse.from_view(view)


@router.get("", response_model=WorkbookExportPageResponse)
async def list_workbook_exports(
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[WorkbookExportService, Depends(get_workbook_export_service)],
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=50),
) -> WorkbookExportPageResponse:
    result = await service.list_exports(
        user_id=user.id, page=page, size=size
    )
    return WorkbookExportPageResponse.from_page(result)


@router.get("/{workbook_id}", response_model=WorkbookExportItemResponse)
async def get_workbook_export(
    workbook_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[WorkbookExportService, Depends(get_workbook_export_service)],
) -> WorkbookExportItemResponse:
    view = await service.get_export(
        user_id=user.id, workbook_id=workbook_id
    )
    return WorkbookExportItemResponse.from_view(view)


@router.get("/{workbook_id}/download")
async def download_workbook_export(
    workbook_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[WorkbookExportService, Depends(get_workbook_export_service)],
    kind: Annotated[ExportKind, Query()],
    format: Annotated[ExportFormat, Query()],
) -> Response:
    view = await service.download(
        user_id=user.id,
        workbook_id=workbook_id,
        kind=kind,
        fmt=format,
    )
    beijing = view.created_at.astimezone(
        timezone(timedelta(seconds=_BEIJING_OFFSET_SECONDS))
    )
    display_name = build_export_filename(
        kind=view.kind,
        subject_name=view.subject_name,
        export_date=beijing.strftime("%Y-%m-%d"),
        workbook_id=view.workbook_id,
        fmt=view.format,
    )
    ascii_name = (
        f"workbook-{view.workbook_id.hex[:8]}-{view.kind.value}.{view.format.value}"
    )
    disposition = (
        f'attachment; filename="{ascii_name}"; '
        f"filename*=UTF-8''{quote(display_name, safe='')}"
    )
    headers = {
        "Content-Disposition": disposition,
        "Content-Length": str(len(view.content)),
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    return Response(
        content=view.content,
        media_type=_MEDIA_TYPES[view.format],
        headers=headers,
    )


@router.post(
    "/{workbook_id}/retry",
    response_model=WorkbookExportCreatedResponse,
    status_code=202,
)
async def retry_workbook_export(
    workbook_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    service: Annotated[WorkbookExportService, Depends(get_workbook_export_service)],
) -> WorkbookExportCreatedResponse:
    view = await service.retry(user_id=user.id, workbook_id=workbook_id)
    return WorkbookExportCreatedResponse.from_view(view)
