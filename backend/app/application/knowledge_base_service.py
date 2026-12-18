"""课程知识库资料管理与证据检索用例。"""

from __future__ import annotations

import logging
import time
from uuid import UUID, uuid4

from app.application.knowledge_base_ports import (
    DocumentChanges,
    DocumentChunkView,
    DocumentInvalid,
    DocumentParser,
    DocumentStatus,
    DocumentStore,
    DocumentTypeUnsupported,
    DocumentView,
    EmbeddingModelMismatch,
    EmbeddingPermanentError,
    EmbeddingProvider,
    EmbeddingServiceError,
    EmbeddingUsage,
    JobView,
    NewDocument,
    ObjectStorage,
    RetrievalHit,
)
from app.domain.knowledge_base import validate_embedding_vector

logger = logging.getLogger(__name__)

RETRIEVAL_FEATURE = "retrieval_test"


class KnowledgeBaseService:
    def __init__(
        self,
        *,
        store: DocumentStore,
        storage: ObjectStorage,
        parser: DocumentParser,
        embeddings: EmbeddingProvider,
        embedding_model: str,
        embedding_dimension: int,
    ) -> None:
        self._store = store
        self._storage = storage
        self._parser = parser
        self._embeddings = embeddings
        self._embedding_model = embedding_model
        self._embedding_dimension = embedding_dimension

    async def upload_document(
        self,
        *,
        title: str,
        filename: str,
        media_type: str,
        content: bytes,
        subject_id: UUID,
        chapter_id: UUID | None,
        knowledge_point_ids: tuple[UUID, ...],
        actor_id: UUID,
    ) -> tuple[DocumentView, JobView]:
        clean_title = title.strip()
        if not clean_title:
            raise DocumentInvalid("资料标题不能为空")
        if not filename:
            raise DocumentTypeUnsupported("文件名不能为空")
        if len(filename) > 255:
            raise DocumentInvalid("文件名不能超过 255 个字符")
        validated = self._parser.validate(filename, media_type, content)
        document_id = uuid4()
        storage_key = f"documents/{document_id}/source{validated.extension}"
        await self._storage.put(storage_key, content)
        command = NewDocument(
            id=document_id,
            subject_id=subject_id,
            chapter_id=chapter_id,
            title=clean_title,
            original_filename=filename,
            media_type=validated.media,
            file_size=validated.file_size,
            sha256=validated.sha256,
            storage_key=storage_key,
            knowledge_point_ids=tuple(dict.fromkeys(knowledge_point_ids)),
            uploaded_by=actor_id,
        )
        try:
            return await self._store.create_document(command)
        except BaseException:
            await self._storage.delete(storage_key)
            raise

    async def list_documents(
        self,
        *,
        subject_id: UUID | None,
        chapter_id: UUID | None,
        status: DocumentStatus | None,
        title: str | None,
        page: int,
        page_size: int,
    ) -> tuple[tuple[DocumentView, ...], int]:
        return await self._store.list_documents(
            subject_id=subject_id,
            chapter_id=chapter_id,
            status=status,
            title=title,
            page=page,
            page_size=page_size,
        )

    async def get_document(self, document_id: UUID) -> DocumentView:
        return await self._store.get_document(document_id)

    async def get_latest_job(self, document_id: UUID) -> JobView | None:
        return await self._store.get_latest_job(document_id)

    async def reprocess_document(self, document_id: UUID, actor_id: UUID) -> JobView:
        return await self._store.create_reprocess_job(document_id, actor_id)

    async def update_document(
        self,
        document_id: UUID,
        changes: DocumentChanges,
        actor_id: UUID,
    ) -> DocumentView:
        if changes.title is not None and not changes.title.strip():
            raise DocumentInvalid("资料标题不能为空")
        return await self._store.update_document(document_id, changes, actor_id)

    async def list_chunks(
        self,
        document_id: UUID,
        *,
        page: int,
        page_size: int,
    ) -> tuple[tuple[DocumentChunkView, ...], int]:
        await self._store.get_document(document_id)
        return await self._store.list_chunks_page(
            document_id,
            page=page,
            page_size=page_size,
        )

    async def retrieve_test(
        self,
        *,
        subject_id: UUID,
        query: str,
        chapter_id: UUID | None,
        knowledge_point_ids: tuple[UUID, ...],
        top_k: int,
        min_similarity: float,
    ) -> tuple[RetrievalHit, ...]:
        clean_query = query.strip()
        if not clean_query:
            raise DocumentInvalid("检索问题不能为空")
        started = time.perf_counter()
        try:
            batch = await self._embeddings.embed_texts([clean_query])
        except EmbeddingServiceError as error:
            await self._record_retrieval_usage(
                success=False,
                prompt_tokens=error.prompt_tokens,
                cost_yuan=error.cost_yuan,
                latency_ms=round((time.perf_counter() - started) * 1000),
                error_code=error.code,
            )
            raise
        except Exception:
            await self._record_retrieval_usage(
                success=False,
                prompt_tokens=0,
                cost_yuan=0.0,
                latency_ms=round((time.perf_counter() - started) * 1000),
                error_code="EMBEDDING_PERMANENT_FAILURE",
            )
            raise EmbeddingPermanentError("Embedding 处理失败") from None

        if (
            batch.model != self._embedding_model
            or batch.dimension != self._embedding_dimension
        ):
            await self._record_retrieval_usage(
                success=False,
                prompt_tokens=batch.prompt_tokens,
                cost_yuan=batch.cost_yuan,
                latency_ms=round((time.perf_counter() - started) * 1000),
                error_code=EmbeddingModelMismatch.code,
            )
            raise EmbeddingModelMismatch()
        if len(batch.vectors) != 1:
            await self._record_retrieval_usage(
                success=False,
                prompt_tokens=batch.prompt_tokens,
                cost_yuan=batch.cost_yuan,
                latency_ms=round((time.perf_counter() - started) * 1000),
                error_code=EmbeddingPermanentError.code,
            )
            raise EmbeddingPermanentError("Embedding 返回向量数量无效")
        try:
            query_vector = validate_embedding_vector(
                list(batch.vectors[0]),
                self._embedding_dimension,
            )
        except ValueError:
            await self._record_retrieval_usage(
                success=False,
                prompt_tokens=batch.prompt_tokens,
                cost_yuan=batch.cost_yuan,
                latency_ms=round((time.perf_counter() - started) * 1000),
                error_code=EmbeddingPermanentError.code,
            )
            raise EmbeddingPermanentError("Embedding 响应格式无效") from None

        try:
            hits = await self._store.retrieve_chunks(
                subject_id=subject_id,
                chapter_id=chapter_id,
                knowledge_point_ids=knowledge_point_ids,
                query_vector=query_vector,
                embedding_model=self._embedding_model,
                embedding_dimension=self._embedding_dimension,
                top_k=top_k,
                min_similarity=min_similarity,
            )
        except EmbeddingModelMismatch:
            await self._record_retrieval_usage(
                success=False,
                prompt_tokens=batch.prompt_tokens,
                cost_yuan=batch.cost_yuan,
                latency_ms=round((time.perf_counter() - started) * 1000),
                error_code=EmbeddingModelMismatch.code,
            )
            raise
        except Exception:
            await self._record_retrieval_usage(
                success=False,
                prompt_tokens=batch.prompt_tokens,
                cost_yuan=batch.cost_yuan,
                latency_ms=round((time.perf_counter() - started) * 1000),
                error_code="RETRIEVAL_QUERY_FAILED",
            )
            raise

        await self._record_retrieval_usage(
            success=True,
            prompt_tokens=batch.prompt_tokens,
            cost_yuan=batch.cost_yuan,
            latency_ms=round((time.perf_counter() - started) * 1000),
            error_code=None,
        )
        logger.info(
            "knowledge_retrieval_test subject_id=%s chapter_id=%s "
            "knowledge_point_count=%d top_k=%d min_similarity=%.3f result_count=%d",
            subject_id,
            chapter_id,
            len(knowledge_point_ids),
            top_k,
            min_similarity,
            len(hits),
        )
        return hits

    async def _record_retrieval_usage(
        self,
        *,
        success: bool,
        prompt_tokens: int,
        cost_yuan: float,
        latency_ms: int,
        error_code: str | None,
    ) -> None:
        await self._store.record_embedding_usage(
            EmbeddingUsage(
                feature=RETRIEVAL_FEATURE,
                model=self._embedding_model,
                dimension=self._embedding_dimension,
                prompt_tokens=prompt_tokens,
                cost_yuan=cost_yuan,
                latency_ms=max(0, latency_ms),
                success=success,
                error_code=error_code,
                document_id=None,
                job_id=None,
            )
        )
