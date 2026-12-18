"""管理员知识库资料管理与检索测试接口。"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile

from app.application.knowledge_base_ports import (
    MAX_DOCUMENT_BYTES,
    DocumentChanges,
    DocumentStatus,
)
from app.application.knowledge_base_service import KnowledgeBaseService
from app.domain.accounts import User
from app.interfaces.http.dependencies import get_knowledge_base_service, require_admin
from app.interfaces.http.errors import ApiError
from app.interfaces.http.knowledge_base_schemas import (
    ChunkListResponse,
    ChunkResponse,
    DocumentDetailResponse,
    DocumentJobResponse,
    DocumentListResponse,
    DocumentPatch,
    DocumentResponse,
    JobResponse,
    RetrievalRequest,
    RetrievalResponse,
    RetrievalResultResponse,
)

router = APIRouter(prefix="/admin/knowledge-base", tags=["知识库"])


async def _read_upload(file: UploadFile) -> bytes:
    content = bytearray()
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        if len(content) + len(chunk) > MAX_DOCUMENT_BYTES:
            raise ApiError(413, "DOCUMENT_TOO_LARGE", "资料文件不能超过 20 MiB")
        content.extend(chunk)
    return bytes(content)


def _require_patch_fields(payload: DocumentPatch) -> None:
    if not payload.model_fields_set:
        raise ApiError(422, "VALIDATION_ERROR", "至少需要修改一个字段")
    for field_name in ("title", "subject_id", "knowledge_point_ids", "is_active"):
        if field_name in payload.model_fields_set and getattr(payload, field_name) is None:
            raise ApiError(422, "VALIDATION_ERROR", f"{field_name} 不能为 null")


@router.post("/documents", response_model=DocumentJobResponse, status_code=202)
async def upload_document(
    file: Annotated[UploadFile, File()],
    title: Annotated[str, Form(min_length=1, max_length=200)],
    subject_id: Annotated[UUID, Form()],
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeBaseService, Depends(get_knowledge_base_service)],
    chapter_id: Annotated[UUID | None, Form()] = None,
    knowledge_point_ids: Annotated[list[UUID] | None, Form()] = None,
) -> DocumentJobResponse:
    content = await _read_upload(file)
    document, job = await service.upload_document(
        title=title,
        filename=file.filename or "",
        media_type=file.content_type or "",
        content=content,
        subject_id=subject_id,
        chapter_id=chapter_id,
        knowledge_point_ids=tuple(knowledge_point_ids or []),
        actor_id=user.id,
    )
    return DocumentJobResponse(
        document=DocumentResponse.from_view(document),
        job=JobResponse.from_view(job),
    )


@router.get("/documents", response_model=DocumentListResponse)
async def list_documents(
    _user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeBaseService, Depends(get_knowledge_base_service)],
    subject_id: UUID | None = None,
    chapter_id: UUID | None = None,
    title: Annotated[str | None, Query(max_length=200)] = None,
    document_status: Annotated[DocumentStatus | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> DocumentListResponse:
    documents, total = await service.list_documents(
        subject_id=subject_id,
        chapter_id=chapter_id,
        status=document_status,
        title=title,
        page=page,
        page_size=page_size,
    )
    return DocumentListResponse(
        items=[DocumentResponse.from_view(value) for value in documents],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/documents/{document_id}", response_model=DocumentDetailResponse)
async def get_document(
    document_id: UUID,
    _user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeBaseService, Depends(get_knowledge_base_service)],
) -> DocumentDetailResponse:
    document = await service.get_document(document_id)
    latest_job = await service.get_latest_job(document_id)
    return DocumentDetailResponse(
        document=DocumentResponse.from_view(document),
        latest_job=None if latest_job is None else JobResponse.from_view(latest_job),
    )


@router.post(
    "/documents/{document_id}/reprocess",
    response_model=DocumentJobResponse,
    status_code=202,
)
async def reprocess_document(
    document_id: UUID,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeBaseService, Depends(get_knowledge_base_service)],
) -> DocumentJobResponse:
    job = await service.reprocess_document(document_id, user.id)
    document = await service.get_document(document_id)
    return DocumentJobResponse(
        document=DocumentResponse.from_view(document),
        job=JobResponse.from_view(job),
    )


@router.patch("/documents/{document_id}", response_model=DocumentResponse)
async def update_document(
    document_id: UUID,
    payload: DocumentPatch,
    user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeBaseService, Depends(get_knowledge_base_service)],
) -> DocumentResponse:
    _require_patch_fields(payload)
    fields = payload.model_fields_set
    document = await service.update_document(
        document_id,
        DocumentChanges(
            title=payload.title if "title" in fields else None,
            subject_id=payload.subject_id if "subject_id" in fields else None,
            chapter_id=payload.chapter_id if "chapter_id" in fields else None,
            chapter_id_provided="chapter_id" in fields,
            knowledge_point_ids=(
                tuple(payload.knowledge_point_ids or [])
                if "knowledge_point_ids" in fields
                else None
            ),
            is_active=payload.is_active if "is_active" in fields else None,
        ),
        user.id,
    )
    return DocumentResponse.from_view(document)


@router.get("/documents/{document_id}/chunks", response_model=ChunkListResponse)
async def list_chunks(
    document_id: UUID,
    _user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeBaseService, Depends(get_knowledge_base_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ChunkListResponse:
    chunks, total = await service.list_chunks(
        document_id,
        page=page,
        page_size=page_size,
    )
    return ChunkListResponse(
        items=[ChunkResponse.from_view(value) for value in chunks],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/retrieve-test", response_model=RetrievalResponse)
async def retrieve_test(
    payload: RetrievalRequest,
    _user: Annotated[User, Depends(require_admin)],
    service: Annotated[KnowledgeBaseService, Depends(get_knowledge_base_service)],
) -> RetrievalResponse:
    hits = await service.retrieve_test(
        subject_id=payload.subject_id,
        query=payload.query,
        chapter_id=payload.chapter_id,
        knowledge_point_ids=tuple(payload.knowledge_point_ids),
        top_k=payload.top_k,
        min_similarity=payload.min_similarity,
    )
    return RetrievalResponse(
        subject_id=payload.subject_id,
        query=payload.query,
        chapter_id=payload.chapter_id,
        knowledge_point_ids=list(payload.knowledge_point_ids),
        top_k=payload.top_k,
        min_similarity=payload.min_similarity,
        results=[RetrievalResultResponse.from_hit(value) for value in hits],
    )
