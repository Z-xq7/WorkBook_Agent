"""后台知识库资料处理用例。"""

from __future__ import annotations

import logging
import time
from enum import StrEnum
from uuid import UUID

from app.application.knowledge_base_ports import (
    DocumentJobActive,
    DocumentNotFound,
    DocumentParseError,
    DocumentParser,
    DocumentStore,
    DocumentView,
    EmbeddingModelMismatch,
    EmbeddingPermanentError,
    EmbeddingProvider,
    EmbeddingTransientError,
    EmbeddingUsage,
    JobStatus,
    JobView,
    ObjectStorage,
)
from app.domain.knowledge_base import (
    DocumentChunkDraft,
    chunk_pages,
    validate_embedding_vector,
)

logger = logging.getLogger(__name__)

EMBEDDING_FEATURE = "document_ingestion"
EMBEDDING_BATCH_SIZE = 8


class ProcessingStage(StrEnum):
    READING = "reading"
    PARSING = "parsing"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    COMPLETED = "completed"


class DocumentProcessor:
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

    async def process_next(self, worker_id: str) -> bool:
        job = await self._store.claim_job(worker_id)
        if job is None:
            return False
        await self.process_job(job, worker_id)
        return True

    async def process_job(self, job: JobView, worker_id: str) -> None:
        if job.status is not JobStatus.RUNNING or job.worker_id != worker_id:
            raise DocumentJobActive("任务未由当前处理进程持有")
        document = await self._store.get_document_for_processing(job.document_id)
        if document is None:
            raise DocumentNotFound("任务对应资料不存在")

        try:
            point_ids = self._knowledge_point_ids(job.payload)
            self._log_stage(job, worker_id, ProcessingStage.READING)
            content = await self._read_verified(document)

            self._log_stage(job, worker_id, ProcessingStage.PARSING)
            pages = self._parser.parse(document.media_type, content)
            chunks = chunk_pages(list(pages))
            if not chunks:
                raise DocumentParseError("资料中没有可提取文本")

            self._log_stage(
                job,
                worker_id,
                ProcessingStage.CHUNKING,
                chunks=len(chunks),
            )
            await self._store.heartbeat(
                job.id,
                worker_id,
                {"stage": ProcessingStage.CHUNKING.value, "chunks": len(chunks)},
            )
            await self._embed_and_complete(
                job,
                worker_id,
                document,
                chunks,
                point_ids,
            )
        except DocumentJobActive:
            logger.info(
                "document_job_ownership_lost job_id=%s document_id=%s worker_id=%s",
                job.id,
                document.id,
                worker_id,
            )
        except DocumentParseError as error:
            await self._mark_failed(
                job,
                worker_id,
                error.code,
                error.message,
                retry=False,
            )
        except Exception as error:
            logger.error(
                "document_job_unexpected_failure job_id=%s document_id=%s worker_id=%s "
                "error_type=%s",
                job.id,
                document.id,
                worker_id,
                type(error).__name__,
            )
            await self._mark_failed(
                job,
                worker_id,
                "DOCUMENT_PROCESSING_FAILED",
                "资料处理失败，请重新处理或联系管理员",
                retry=False,
            )

    async def _read_verified(self, document: DocumentView) -> bytes:
        try:
            content = await self._storage.read(document.storage_key)
        except OSError:
            raise DocumentParseError("资料原文件不存在或无法读取") from None
        validated = self._parser.validate(
            document.original_filename,
            document.media_type.value,
            content,
        )
        if (
            validated.media is not document.media_type
            or validated.file_size != document.file_size
            or validated.sha256 != document.sha256
        ):
            raise DocumentParseError("资料文件校验失败，内容与上传记录不一致")
        return content

    async def _embed_and_complete(
        self,
        job: JobView,
        worker_id: str,
        document: DocumentView,
        chunks: tuple[DocumentChunkDraft, ...],
        point_ids: tuple[UUID, ...],
    ) -> None:
        clean_chunks = tuple(chunk for chunk in chunks if not chunk.is_quarantined)
        vectors: list[tuple[float, ...]] = []
        prompt_tokens = 0
        cost_yuan = 0.0
        started = time.perf_counter()

        try:
            for offset in range(0, len(clean_chunks), EMBEDDING_BATCH_SIZE):
                batch_chunks = clean_chunks[offset : offset + EMBEDDING_BATCH_SIZE]
                batch_texts = [chunk.content for chunk in batch_chunks]
                try:
                    result = await self._embeddings.embed_texts(batch_texts)
                except (EmbeddingTransientError, EmbeddingPermanentError):
                    raise
                except Exception:
                    raise EmbeddingPermanentError("Embedding 处理失败") from None

                prompt_tokens += result.prompt_tokens
                cost_yuan += result.cost_yuan
                if (
                    result.model != self._embedding_model
                    or result.dimension != self._embedding_dimension
                ):
                    raise EmbeddingModelMismatch()
                if len(result.vectors) != len(batch_chunks):
                    raise EmbeddingPermanentError("Embedding 返回向量数量无效")
                for vector in result.vectors:
                    try:
                        vectors.append(
                            validate_embedding_vector(
                                list(vector),
                                self._embedding_dimension,
                            )
                        )
                    except ValueError:
                        raise EmbeddingPermanentError("Embedding 响应格式无效") from None

                processed = min(offset + len(batch_chunks), len(clean_chunks))
                self._log_stage(
                    job,
                    worker_id,
                    ProcessingStage.EMBEDDING,
                    processed=processed,
                    total=len(clean_chunks),
                )
                try:
                    await self._store.heartbeat(
                        job.id,
                        worker_id,
                        {
                            "stage": ProcessingStage.EMBEDDING.value,
                            "processed": processed,
                            "total": len(clean_chunks),
                        },
                    )
                except DocumentJobActive:
                    latency_ms = round((time.perf_counter() - started) * 1000)
                    await self._record_failure_usage(
                        job,
                        document,
                        prompt_tokens,
                        cost_yuan,
                        latency_ms,
                        "DOCUMENT_JOB_ACTIVE",
                    )
                    raise
        except (
            EmbeddingTransientError,
            EmbeddingPermanentError,
            EmbeddingModelMismatch,
        ) as error:
            latency_ms = round((time.perf_counter() - started) * 1000)
            prompt_tokens += int(getattr(error, "prompt_tokens", 0))
            cost_yuan += float(getattr(error, "cost_yuan", 0.0))
            retry = isinstance(error, EmbeddingTransientError)
            message = self._embedding_failure_message(error)
            await self._record_failure_usage(
                job,
                document,
                prompt_tokens,
                cost_yuan,
                latency_ms,
                error.code,
            )
            await self._mark_failed(
                job,
                worker_id,
                error.code,
                message,
                retry=retry,
            )
            return

        latency_ms = round((time.perf_counter() - started) * 1000)
        usage = EmbeddingUsage(
            feature=EMBEDDING_FEATURE,
            model=self._embedding_model,
            dimension=self._embedding_dimension,
            prompt_tokens=prompt_tokens,
            cost_yuan=cost_yuan,
            latency_ms=latency_ms,
            success=True,
            error_code=None,
            document_id=document.id,
            job_id=job.id,
        )
        try:
            await self._store.complete_job(
                job.id,
                worker_id,
                document.id,
                chunks,
                tuple(vectors),
                self._embedding_model,
                self._embedding_dimension,
                usage,
                point_ids,
            )
        except DocumentJobActive:
            await self._record_failure_usage(
                job,
                document,
                prompt_tokens,
                cost_yuan,
                latency_ms,
                "DOCUMENT_JOB_ACTIVE",
            )
            raise
        logger.info(
            "document_job_stage job_id=%s document_id=%s worker_id=%s stage=%s",
            job.id,
            document.id,
            worker_id,
            ProcessingStage.COMPLETED.value,
        )

    async def _record_failure_usage(
        self,
        job: JobView,
        document: DocumentView,
        prompt_tokens: int,
        cost_yuan: float,
        latency_ms: int,
        error_code: str,
    ) -> None:
        await self._store.record_embedding_usage(
            EmbeddingUsage(
                feature=EMBEDDING_FEATURE,
                model=self._embedding_model,
                dimension=self._embedding_dimension,
                prompt_tokens=prompt_tokens,
                cost_yuan=cost_yuan,
                latency_ms=latency_ms,
                success=False,
                error_code=error_code,
                document_id=document.id,
                job_id=job.id,
            )
        )

    async def _mark_failed(
        self,
        job: JobView,
        worker_id: str,
        error_code: str,
        message: str,
        *,
        retry: bool,
    ) -> None:
        logger.info(
            "document_job_failed job_id=%s document_id=%s worker_id=%s "
            "error_code=%s retry=%s",
            job.id,
            job.document_id,
            worker_id,
            error_code,
            retry,
        )
        try:
            await self._store.fail_job(job.id, worker_id, message, retry=retry)
        except DocumentJobActive:
            logger.info(
                "document_job_failure_ignored job_id=%s worker_id=%s",
                job.id,
                worker_id,
            )

    @staticmethod
    def _knowledge_point_ids(payload: dict[str, object]) -> tuple[UUID, ...]:
        raw = payload.get("knowledge_point_ids", [])
        if not isinstance(raw, list):
            raise DocumentParseError("处理任务参数无效")
        try:
            return tuple(UUID(str(value)) for value in raw)
        except (TypeError, ValueError):
            raise DocumentParseError("处理任务参数无效") from None

    @staticmethod
    def _embedding_failure_message(
        error: EmbeddingTransientError | EmbeddingPermanentError | EmbeddingModelMismatch,
    ) -> str:
        if isinstance(error, EmbeddingModelMismatch):
            return "Embedding 模型或维度与当前配置不一致"
        message = str(error).strip()
        if message:
            return message
        if isinstance(error, EmbeddingTransientError):
            return "Embedding 服务暂时不可用，系统将自动重试"
        return "Embedding 处理失败，请检查模型配置"

    @staticmethod
    def _log_stage(
        job: JobView,
        worker_id: str,
        stage: ProcessingStage,
        *,
        chunks: int | None = None,
        processed: int | None = None,
        total: int | None = None,
    ) -> None:
        logger.info(
            "document_job_stage job_id=%s document_id=%s worker_id=%s stage=%s "
            "chunks=%s processed=%s total=%s",
            job.id,
            job.document_id,
            worker_id,
            stage.value,
            chunks,
            processed,
            total,
        )
