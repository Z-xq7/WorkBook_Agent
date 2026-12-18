"""知识库应用层与基础设施之间的契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from app.domain.knowledge_base import DocumentChunkDraft, ParsedTextPage

MAX_DOCUMENT_BYTES = 20 * 1024 * 1024


class MediaType(StrEnum):
    PDF = "application/pdf"
    DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    MARKDOWN = "text/markdown"
    TXT = "text/plain"


class DocumentStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"
    DISABLED = "disabled"


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class DocumentParseError(Exception):
    code = "DOCUMENT_PARSE_FAILED"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class DocumentTooLarge(DocumentParseError):
    code = "DOCUMENT_TOO_LARGE"


class DocumentTypeUnsupported(DocumentParseError):
    code = "DOCUMENT_TYPE_UNSUPPORTED"


class DocumentInvalid(DocumentParseError):
    code = "DOCUMENT_INVALID"


class DocumentScopeInvalid(Exception):
    code = "DOCUMENT_SCOPE_INVALID"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class DocumentNotReprocessable(Exception):
    code = "DOCUMENT_NOT_REPROCESSABLE"

    def __init__(self, message: str = "停用资料不能重新处理") -> None:
        super().__init__(message)
        self.message = message


class EmbeddingServiceError(Exception):
    code = "EMBEDDING_FAILURE"

    def __init__(
        self,
        message: str = "",
        *,
        prompt_tokens: int = 0,
        cost_yuan: float = 0.0,
    ) -> None:
        super().__init__(message)
        self.prompt_tokens = prompt_tokens
        self.cost_yuan = cost_yuan


class EmbeddingTransientError(EmbeddingServiceError):
    code = "EMBEDDING_TEMPORARY_FAILURE"


class EmbeddingPermanentError(EmbeddingServiceError):
    code = "EMBEDDING_PERMANENT_FAILURE"


class EmbeddingModelMismatch(Exception):
    code = "EMBEDDING_MODEL_MISMATCH"


class DocumentDuplicate(Exception):
    code = "DOCUMENT_DUPLICATE"

    def __init__(self, message: str = "该课程中已存在相同资料") -> None:
        super().__init__(message)
        self.message = message


class DocumentNotFound(Exception):
    code = "DOCUMENT_NOT_FOUND"


class DocumentJobActive(Exception):
    code = "DOCUMENT_JOB_ACTIVE"


@dataclass(frozen=True, slots=True)
class NewDocument:
    id: UUID
    subject_id: UUID
    chapter_id: UUID | None
    title: str
    original_filename: str
    media_type: MediaType
    file_size: int
    sha256: str
    storage_key: str
    knowledge_point_ids: tuple[UUID, ...]
    uploaded_by: UUID


@dataclass(frozen=True, slots=True)
class DocumentChanges:
    title: str | None = None
    subject_id: UUID | None = None
    chapter_id: UUID | None = None
    chapter_id_provided: bool = False
    knowledge_point_ids: tuple[UUID, ...] | None = None
    is_active: bool | None = None


@dataclass(frozen=True, slots=True)
class ValidatedUpload:
    media: MediaType
    extension: str
    sha256: str
    file_size: int


@dataclass(frozen=True, slots=True)
class EmbeddingBatch:
    vectors: tuple[tuple[float, ...], ...]
    model: str
    dimension: int
    prompt_tokens: int
    cost_yuan: float


@dataclass(frozen=True, slots=True)
class DocumentView:
    id: UUID
    subject_id: UUID
    chapter_id: UUID | None
    title: str
    original_filename: str
    media_type: MediaType
    file_size: int
    sha256: str
    storage_key: str
    status: DocumentStatus
    parser_version: str
    embedding_model: str | None
    embedding_dimension: int | None
    chunk_count: int
    quarantined_count: int
    processing_error: str | None
    uploaded_by: UUID
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class DocumentChunkView:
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
    knowledge_point_ids: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class JobView:
    id: UUID
    document_id: UUID
    job_type: str
    status: JobStatus
    attempts: int
    payload: dict[str, object]
    error_message: str | None
    worker_id: str | None
    heartbeat_at: datetime | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


@dataclass(frozen=True, slots=True)
class EmbeddingUsage:
    feature: str
    model: str
    dimension: int
    prompt_tokens: int
    cost_yuan: float
    latency_ms: int
    success: bool
    error_code: str | None
    document_id: UUID | None
    job_id: UUID | None


@dataclass(frozen=True, slots=True)
class RetrievalHit:
    chunk_id: UUID
    document_id: UUID
    document_title: str
    page: int | None
    page_end: int | None
    snippet: str
    similarity: float
    knowledge_point_ids: tuple[UUID, ...]
    metadata: dict[str, object]


class EmbeddingProvider(Protocol):
    async def embed_texts(self, texts: list[str]) -> EmbeddingBatch: ...

    async def close(self) -> None: ...


class DocumentParser(Protocol):
    def validate(self, filename: str, media_type: str, content: bytes) -> ValidatedUpload: ...

    def parse(self, media: MediaType, content: bytes) -> tuple[ParsedTextPage, ...]: ...


class ObjectStorage(Protocol):
    async def put(self, key: str, content: bytes) -> None: ...

    async def read(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None: ...


class DocumentStore(Protocol):
    async def create_document(self, document: NewDocument) -> tuple[DocumentView, JobView]: ...

    async def get_document(self, document_id: UUID) -> DocumentView: ...

    async def get_job(self, job_id: UUID) -> JobView: ...

    async def get_latest_job(self, document_id: UUID) -> JobView | None: ...

    async def list_documents(
        self,
        *,
        subject_id: UUID | None,
        chapter_id: UUID | None,
        status: DocumentStatus | None,
        title: str | None,
        page: int,
        page_size: int,
    ) -> tuple[tuple[DocumentView, ...], int]: ...

    async def update_document(
        self,
        document_id: UUID,
        changes: DocumentChanges,
        actor_id: UUID,
    ) -> DocumentView: ...

    async def list_chunks(self, document_id: UUID) -> tuple[DocumentChunkView, ...]: ...

    async def list_chunks_page(
        self,
        document_id: UUID,
        *,
        page: int,
        page_size: int,
    ) -> tuple[tuple[DocumentChunkView, ...], int]: ...

    async def claim_job(self, worker_id: str) -> JobView | None: ...

    async def create_reprocess_job(self, document_id: UUID, actor_id: UUID) -> JobView: ...

    async def expire_stale_jobs(self, heartbeat_before: datetime) -> int: ...

    async def heartbeat(
        self, job_id: UUID, worker_id: str, progress: dict[str, object]
    ) -> None: ...

    async def fail_job(self, job_id: UUID, worker_id: str, message: str, retry: bool) -> None: ...

    async def complete_job(
        self,
        job_id: UUID,
        worker_id: str,
        document_id: UUID,
        chunks: tuple[DocumentChunkDraft, ...],
        vectors: tuple[tuple[float, ...], ...],
        embedding_model: str,
        embedding_dimension: int,
        usage: EmbeddingUsage,
        knowledge_point_ids: tuple[UUID, ...],
    ) -> None: ...

    async def get_document_for_processing(self, document_id: UUID) -> DocumentView | None: ...

    async def record_embedding_usage(self, usage: EmbeddingUsage) -> None: ...

    async def retrieve_chunks(
        self,
        *,
        subject_id: UUID,
        chapter_id: UUID | None,
        knowledge_point_ids: tuple[UUID, ...],
        query_vector: tuple[float, ...],
        embedding_model: str,
        embedding_dimension: int,
        top_k: int,
        min_similarity: float,
    ) -> tuple[RetrievalHit, ...]: ...
