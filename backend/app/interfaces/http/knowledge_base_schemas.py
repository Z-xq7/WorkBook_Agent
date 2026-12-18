"""知识库管理接口的请求与响应模型。"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.application.knowledge_base_ports import (
    DocumentChunkView,
    DocumentStatus,
    DocumentView,
    JobStatus,
    JobView,
    MediaType,
    RetrievalHit,
)


class StrictSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DocumentResponse(BaseModel):
    id: UUID
    subject_id: UUID
    chapter_id: UUID | None
    title: str
    original_filename: str
    media_type: MediaType
    file_size: int
    status: DocumentStatus
    parser_version: str
    embedding_model: str | None
    embedding_dimension: int | None
    chunk_count: int
    quarantined_count: int
    processing_error: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_view(cls, value: DocumentView) -> DocumentResponse:
        return cls(
            id=value.id,
            subject_id=value.subject_id,
            chapter_id=value.chapter_id,
            title=value.title,
            original_filename=value.original_filename,
            media_type=value.media_type,
            file_size=value.file_size,
            status=value.status,
            parser_version=value.parser_version,
            embedding_model=value.embedding_model,
            embedding_dimension=value.embedding_dimension,
            chunk_count=value.chunk_count,
            quarantined_count=value.quarantined_count,
            processing_error=value.processing_error,
            created_at=value.created_at,
            updated_at=value.updated_at,
        )


class JobResponse(BaseModel):
    id: UUID
    document_id: UUID
    job_type: str
    status: JobStatus
    attempts: int
    error_message: str | None
    worker_id: str | None
    heartbeat_at: datetime | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def from_view(cls, value: JobView) -> JobResponse:
        return cls(
            id=value.id,
            document_id=value.document_id,
            job_type=value.job_type,
            status=value.status,
            attempts=value.attempts,
            error_message=value.error_message,
            worker_id=value.worker_id,
            heartbeat_at=value.heartbeat_at,
            created_at=value.created_at,
            started_at=value.started_at,
            finished_at=value.finished_at,
        )


class DocumentJobResponse(BaseModel):
    document: DocumentResponse
    job: JobResponse


class DocumentDetailResponse(BaseModel):
    document: DocumentResponse
    latest_job: JobResponse | None


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int
    page: int
    page_size: int


class DocumentPatch(StrictSchema):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    subject_id: UUID | None = None
    chapter_id: UUID | None = None
    knowledge_point_ids: list[UUID] | None = None
    is_active: bool | None = None


class ChunkResponse(BaseModel):
    id: UUID
    document_id: UUID
    subject_id: UUID
    chapter_id: UUID | None
    sequence: int
    content: str
    page_start: int | None
    page_end: int | None
    metadata: dict[str, object]
    is_quarantined: bool
    quarantine_reason: str | None
    knowledge_point_ids: list[UUID]

    @classmethod
    def from_view(cls, value: DocumentChunkView) -> ChunkResponse:
        return cls(
            id=value.id,
            document_id=value.document_id,
            subject_id=value.subject_id,
            chapter_id=value.chapter_id,
            sequence=value.sequence,
            content=value.content,
            page_start=value.page_start,
            page_end=value.page_end,
            metadata=value.metadata,
            is_quarantined=value.is_quarantined,
            quarantine_reason=value.quarantine_reason,
            knowledge_point_ids=list(value.knowledge_point_ids),
        )


class ChunkListResponse(BaseModel):
    items: list[ChunkResponse]
    total: int
    page: int
    page_size: int


class RetrievalRequest(StrictSchema):
    subject_id: UUID
    query: str = Field(min_length=1, max_length=2000)
    chapter_id: UUID | None = None
    knowledge_point_ids: list[UUID] = Field(default_factory=list, max_length=20)
    top_k: int = Field(default=3, ge=1, le=10)
    min_similarity: float = Field(default=0.30, ge=0.0, le=1.0)

    @field_validator("query")
    @classmethod
    def require_nonblank_query(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("检索问题不能为空")
        return value


class RetrievalResultResponse(BaseModel):
    chunk_id: UUID
    document_id: UUID
    document_title: str
    page: int | None
    page_end: int | None
    snippet: str
    similarity: float
    knowledge_point_ids: list[UUID]
    metadata: dict[str, object]

    @classmethod
    def from_hit(cls, value: RetrievalHit) -> RetrievalResultResponse:
        return cls(
            chunk_id=value.chunk_id,
            document_id=value.document_id,
            document_title=value.document_title,
            page=value.page,
            page_end=value.page_end,
            snippet=value.snippet,
            similarity=value.similarity,
            knowledge_point_ids=list(value.knowledge_point_ids),
            metadata=value.metadata,
        )


class RetrievalResponse(BaseModel):
    subject_id: UUID
    query: str
    chapter_id: UUID | None
    knowledge_point_ids: list[UUID]
    top_k: int
    min_similarity: float
    results: list[RetrievalResultResponse]
