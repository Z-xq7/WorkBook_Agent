"""知识库文档、任务、片段与向量的 PostgreSQL 仓储。"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import delete, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.knowledge_base_ports import (
    DocumentChanges,
    DocumentChunkView,
    DocumentDuplicate,
    DocumentJobActive,
    DocumentNotFound,
    DocumentNotReprocessable,
    DocumentScopeInvalid,
    DocumentStatus,
    DocumentView,
    EmbeddingModelMismatch,
    EmbeddingUsage,
    JobStatus,
    JobView,
    MediaType,
    NewDocument,
    RetrievalHit,
)
from app.domain.knowledge_base import DocumentChunkDraft
from app.infrastructure.knowledge_base_models import (
    DocumentChunkKnowledgePointRecord,
    DocumentChunkRecord,
    DocumentProcessingJobRecord,
    EmbeddingUsageRecord,
    KnowledgeDocumentRecord,
)
from app.infrastructure.knowledge_models import (
    AuditLogRecord,
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)


class SqlAlchemyDocumentStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_document(self, document: NewDocument) -> tuple[DocumentView, JobView]:
        try:
            async with self._session.begin():
                await self._validate_scope(
                    document.subject_id,
                    document.chapter_id,
                    document.knowledge_point_ids,
                )
                duplicate = await self._session.scalar(
                    select(KnowledgeDocumentRecord.id).where(
                        KnowledgeDocumentRecord.subject_id == document.subject_id,
                        KnowledgeDocumentRecord.sha256 == document.sha256,
                        KnowledgeDocumentRecord.status.in_(["pending", "processing", "ready"]),
                    )
                )
                if duplicate is not None:
                    raise DocumentDuplicate()
                now = datetime.now(UTC)
                record = KnowledgeDocumentRecord(
                    id=document.id,
                    subject_id=document.subject_id,
                    chapter_id=document.chapter_id,
                    title=document.title,
                    original_filename=document.original_filename,
                    media_type=document.media_type.value,
                    file_size=document.file_size,
                    sha256=document.sha256,
                    storage_key=document.storage_key,
                    status=DocumentStatus.PENDING.value,
                    parser_version="1",
                    embedding_model=None,
                    embedding_dimension=None,
                    chunk_count=0,
                    quarantined_count=0,
                    processing_error=None,
                    uploaded_by=document.uploaded_by,
                    created_at=now,
                    updated_at=now,
                )
                job = DocumentProcessingJobRecord(
                    id=uuid4(),
                    document_id=document.id,
                    job_type="ingest",
                    status=JobStatus.PENDING.value,
                    attempts=0,
                    payload={
                        "knowledge_point_ids": [
                            str(value) for value in document.knowledge_point_ids
                        ]
                    },
                    created_at=now,
                )
                self._session.add(record)
                await self._session.flush()
                self._session.add(job)
                await self._session.flush()
                await self._audit(
                    document.uploaded_by,
                    "document_upload",
                    record.id,
                    None,
                    {"title": record.title, "status": record.status, "job_id": str(job.id)},
                )
        except IntegrityError as error:
            raise DocumentDuplicate() from error
        return self._map_document(record), self._map_job(job)

    async def get_document(self, document_id: UUID) -> DocumentView:
        async with self._session.begin():
            record = await self._session.get(KnowledgeDocumentRecord, document_id)
            if record is None:
                raise DocumentNotFound("资料不存在")
            return self._map_document(record)

    async def get_document_for_processing(self, document_id: UUID) -> DocumentView | None:
        async with self._session.begin():
            record = await self._session.get(KnowledgeDocumentRecord, document_id)
            return None if record is None else self._map_document(record)

    async def get_job(self, job_id: UUID) -> JobView:
        async with self._session.begin():
            record = await self._session.get(DocumentProcessingJobRecord, job_id)
            if record is None:
                raise DocumentNotFound("处理任务不存在")
            return self._map_job(record)

    async def get_latest_job(self, document_id: UUID) -> JobView | None:
        async with self._session.begin():
            record = await self._session.scalar(
                select(DocumentProcessingJobRecord)
                .where(DocumentProcessingJobRecord.document_id == document_id)
                .order_by(
                    DocumentProcessingJobRecord.created_at.desc(),
                    DocumentProcessingJobRecord.id.desc(),
                )
                .limit(1)
            )
            return None if record is None else self._map_job(record)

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
        conditions = []
        if subject_id is not None:
            conditions.append(KnowledgeDocumentRecord.subject_id == subject_id)
        if chapter_id is not None:
            conditions.append(KnowledgeDocumentRecord.chapter_id == chapter_id)
        if status is not None:
            conditions.append(KnowledgeDocumentRecord.status == status.value)
        if title is not None and title.strip():
            conditions.append(
                KnowledgeDocumentRecord.title.icontains(
                    title.strip(),
                    autoescape=True,
                )
            )
        async with self._session.begin():
            total = (
                await self._session.scalar(
                    select(func.count())
                    .select_from(KnowledgeDocumentRecord)
                    .where(*conditions)
                )
                or 0
            )
            records = list(
                await self._session.scalars(
                    select(KnowledgeDocumentRecord)
                    .where(*conditions)
                    .order_by(
                        KnowledgeDocumentRecord.updated_at.desc(),
                        KnowledgeDocumentRecord.id.desc(),
                    )
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
            return tuple(self._map_document(record) for record in records), int(total)

    async def update_document(
        self,
        document_id: UUID,
        changes: DocumentChanges,
        actor_id: UUID,
    ) -> DocumentView:
        async with self._session.begin():
            document = await self._session.scalar(
                select(KnowledgeDocumentRecord)
                .where(KnowledgeDocumentRecord.id == document_id)
                .with_for_update()
            )
            if document is None:
                raise DocumentNotFound("资料不存在")
            active_job = await self._session.scalar(
                select(DocumentProcessingJobRecord.id).where(
                    DocumentProcessingJobRecord.document_id == document_id,
                    DocumentProcessingJobRecord.status.in_(["pending", "running"]),
                )
            )
            ownership_changed = (
                changes.subject_id is not None
                or changes.chapter_id_provided
                or changes.knowledge_point_ids is not None
            )
            if active_job is not None and (
                ownership_changed or changes.is_active is False
            ):
                raise DocumentJobActive()

            new_subject_id = changes.subject_id or document.subject_id
            if changes.chapter_id_provided:
                new_chapter_id = changes.chapter_id
            elif changes.subject_id is not None and changes.subject_id != document.subject_id:
                new_chapter_id = None
            else:
                new_chapter_id = document.chapter_id
            existing_point_ids = await self._document_point_ids(document_id)
            if changes.knowledge_point_ids is not None:
                new_point_ids = tuple(dict.fromkeys(changes.knowledge_point_ids))
            elif changes.subject_id is not None and changes.subject_id != document.subject_id:
                raise DocumentScopeInvalid("变更所属课程时必须同时重新选择考点")
            else:
                new_point_ids = existing_point_ids
            if ownership_changed:
                await self._validate_scope(
                    new_subject_id,
                    new_chapter_id,
                    new_point_ids,
                )

            before: dict[str, object] = {
                "title": document.title,
                "subject_id": str(document.subject_id),
                "chapter_id": str(document.chapter_id) if document.chapter_id else None,
                "status": document.status,
                "knowledge_point_ids": [str(value) for value in existing_point_ids],
            }
            if changes.title is not None:
                document.title = changes.title.strip()
            if changes.is_active is False:
                document.status = DocumentStatus.DISABLED.value
            elif changes.is_active is True and document.status == DocumentStatus.DISABLED.value:
                document.status = (
                    DocumentStatus.READY.value
                    if document.chunk_count > 0
                    else DocumentStatus.FAILED.value
                )
                if document.status == DocumentStatus.READY.value:
                    document.processing_error = None
            if ownership_changed:
                document.subject_id = new_subject_id
                document.chapter_id = new_chapter_id
                await self._replace_chunk_ownership(
                    document_id,
                    new_subject_id,
                    new_chapter_id,
                    new_point_ids,
                )
                latest_job = await self._session.scalar(
                    select(DocumentProcessingJobRecord)
                    .where(DocumentProcessingJobRecord.document_id == document_id)
                    .order_by(
                        DocumentProcessingJobRecord.created_at.desc(),
                        DocumentProcessingJobRecord.id.desc(),
                    )
                    .limit(1)
                )
                if latest_job is not None:
                    latest_job.payload = {
                        **latest_job.payload,
                        "knowledge_point_ids": [str(value) for value in new_point_ids],
                    }
            document.updated_at = datetime.now(UTC)
            await self._audit(
                actor_id,
                "document_updated",
                document_id,
                before,
                {
                    "title": document.title,
                    "subject_id": str(document.subject_id),
                    "chapter_id": (
                        str(document.chapter_id) if document.chapter_id else None
                    ),
                    "status": document.status,
                    "knowledge_point_ids": [str(value) for value in new_point_ids],
                },
            )
            return self._map_document(document)

    async def list_chunks(self, document_id: UUID) -> tuple[DocumentChunkView, ...]:
        async with self._session.begin():
            records = list(
                await self._session.scalars(
                    select(DocumentChunkRecord)
                    .where(DocumentChunkRecord.document_id == document_id)
                    .order_by(DocumentChunkRecord.sequence)
                )
            )
            return await self._chunk_views(records)

    async def list_chunks_page(
        self,
        document_id: UUID,
        *,
        page: int,
        page_size: int,
    ) -> tuple[tuple[DocumentChunkView, ...], int]:
        async with self._session.begin():
            total = (
                await self._session.scalar(
                    select(func.count())
                    .select_from(DocumentChunkRecord)
                    .where(DocumentChunkRecord.document_id == document_id)
                )
                or 0
            )
            records = list(
                await self._session.scalars(
                    select(DocumentChunkRecord)
                    .where(DocumentChunkRecord.document_id == document_id)
                    .order_by(DocumentChunkRecord.sequence)
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
            return await self._chunk_views(records), int(total)

    async def claim_job(self, worker_id: str) -> JobView | None:
        async with self._session.begin():
            job = await self._session.scalar(
                select(DocumentProcessingJobRecord)
                .where(DocumentProcessingJobRecord.status == JobStatus.PENDING.value)
                .order_by(DocumentProcessingJobRecord.created_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if job is None:
                return None
            now = datetime.now(UTC)
            job.status = JobStatus.RUNNING.value
            job.worker_id = worker_id
            job.attempts += 1
            job.heartbeat_at = now
            job.started_at = job.started_at or now
            job.error_message = None
            document = await self._session.get(KnowledgeDocumentRecord, job.document_id)
            if document is not None:
                document.status = DocumentStatus.PROCESSING.value
                document.processing_error = None
                document.updated_at = now
            return self._map_job(job)

    async def create_reprocess_job(self, document_id: UUID, actor_id: UUID) -> JobView:
        async with self._session.begin():
            document = await self._session.scalar(
                select(KnowledgeDocumentRecord)
                .where(KnowledgeDocumentRecord.id == document_id)
                .with_for_update()
            )
            if document is None:
                raise DocumentNotFound("资料不存在")
            if document.status == DocumentStatus.DISABLED.value:
                raise DocumentNotReprocessable()
            active = await self._session.scalar(
                select(DocumentProcessingJobRecord.id).where(
                    DocumentProcessingJobRecord.document_id == document_id,
                    DocumentProcessingJobRecord.status.in_(["pending", "running"]),
                )
            )
            if active is not None:
                raise DocumentJobActive()
            previous = await self._session.scalar(
                select(DocumentProcessingJobRecord)
                .where(DocumentProcessingJobRecord.document_id == document_id)
                .order_by(DocumentProcessingJobRecord.created_at.desc())
                .limit(1)
            )
            point_ids = self._payload_point_ids(previous.payload if previous is not None else {})
            now = datetime.now(UTC)
            previous_status = document.status
            job = DocumentProcessingJobRecord(
                id=uuid4(),
                document_id=document_id,
                job_type="reprocess",
                status=JobStatus.PENDING.value,
                attempts=0,
                payload={"knowledge_point_ids": point_ids},
                created_at=now,
            )
            document.status = DocumentStatus.PENDING.value
            document.processing_error = None
            document.updated_at = now
            self._session.add(job)
            await self._session.flush()
            await self._audit(
                actor_id,
                "document_reprocess_requested",
                document_id,
                {"status": previous_status},
                {"status": document.status, "job_id": str(job.id)},
            )
            return self._map_job(job)

    async def heartbeat(self, job_id: UUID, worker_id: str, progress: dict[str, object]) -> None:
        async with self._session.begin():
            job = await self._job_for_worker(job_id, worker_id)
            job.heartbeat_at = datetime.now(UTC)
            job.payload = {**job.payload, **progress}

    async def expire_stale_jobs(self, heartbeat_before: datetime) -> int:
        async with self._session.begin():
            jobs = list(
                await self._session.scalars(
                    select(DocumentProcessingJobRecord)
                    .where(
                        DocumentProcessingJobRecord.status == JobStatus.RUNNING.value,
                        func.coalesce(
                            DocumentProcessingJobRecord.heartbeat_at,
                            DocumentProcessingJobRecord.started_at,
                            DocumentProcessingJobRecord.created_at,
                        )
                        < heartbeat_before,
                    )
                    .with_for_update(skip_locked=True)
                )
            )
            now = datetime.now(UTC)
            message = "处理进程心跳超时，任务已终止"
            for job in jobs:
                job.status = JobStatus.FAILED.value
                job.error_message = message
                job.finished_at = now
                document = await self._session.get(KnowledgeDocumentRecord, job.document_id)
                if document is not None:
                    document.processing_error = message
                    document.updated_at = now
                    if job.job_type == "reprocess" and document.chunk_count > 0:
                        document.status = DocumentStatus.READY.value
                    else:
                        document.status = DocumentStatus.FAILED.value
            return len(jobs)

    async def fail_job(
        self,
        job_id: UUID,
        worker_id: str,
        message: str,
        retry: bool,
    ) -> None:
        async with self._session.begin():
            job = await self._job_for_worker(job_id, worker_id)
            document = await self._session.get(KnowledgeDocumentRecord, job.document_id)
            assert document is not None
            now = datetime.now(UTC)
            if retry and job.attempts < 3:
                job.status = JobStatus.PENDING.value
                job.worker_id = None
                job.error_message = message
                job.heartbeat_at = None
                document.status = DocumentStatus.PENDING.value
                document.processing_error = message
            else:
                job.status = JobStatus.FAILED.value
                job.error_message = message
                job.finished_at = now
                if job.job_type == "reprocess" and document.chunk_count > 0:
                    document.status = DocumentStatus.READY.value
                else:
                    document.status = DocumentStatus.FAILED.value
                document.processing_error = message
            document.updated_at = now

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
    ) -> None:
        clean_chunks = [chunk for chunk in chunks if not chunk.is_quarantined]
        if len(clean_chunks) != len(vectors):
            raise ValueError("向量数量与正常片段数量不一致")
        async with self._session.begin():
            job = await self._job_for_worker(job_id, worker_id)
            document = await self._session.get(KnowledgeDocumentRecord, document_id)
            if document is None or job.document_id != document_id:
                raise DocumentNotFound("任务对应资料不存在")
            await self._session.execute(
                delete(DocumentChunkRecord).where(DocumentChunkRecord.document_id == document_id)
            )
            vector_index = 0
            tag_rows: list[tuple[UUID, UUID, UUID]] = []
            for draft in chunks:
                chunk_id = uuid4()
                embedding = None
                if not draft.is_quarantined:
                    embedding = list(vectors[vector_index])
                    vector_index += 1
                self._session.add(
                    DocumentChunkRecord(
                        id=chunk_id,
                        document_id=document_id,
                        subject_id=document.subject_id,
                        chapter_id=document.chapter_id,
                        sequence=draft.sequence,
                        content=draft.content,
                        page_start=draft.page_start,
                        page_end=draft.page_end,
                        char_start=draft.char_start,
                        char_end=draft.char_end,
                        content_hash=draft.content_hash,
                        metadata_json=draft.metadata,
                        is_quarantined=draft.is_quarantined,
                        quarantine_reason=draft.quarantine_reason,
                        embedding=embedding,
                    )
                )
                for point_id in knowledge_point_ids:
                    tag_rows.append((chunk_id, point_id, document.subject_id))
            await self._session.flush()
            for chunk_id, point_id, subject_id in tag_rows:
                self._session.add(
                    DocumentChunkKnowledgePointRecord(
                        chunk_id=chunk_id,
                        knowledge_point_id=point_id,
                        subject_id=subject_id,
                    )
                )
            now = datetime.now(UTC)
            document.status = DocumentStatus.READY.value
            document.embedding_model = embedding_model
            document.embedding_dimension = embedding_dimension
            document.chunk_count = len(chunks)
            document.quarantined_count = len(chunks) - len(clean_chunks)
            document.processing_error = None
            document.updated_at = now
            job.status = JobStatus.SUCCEEDED.value
            job.error_message = None
            job.finished_at = now
            self._session.add(
                EmbeddingUsageRecord(
                    id=uuid4(),
                    feature=usage.feature,
                    model=usage.model,
                    dimension=usage.dimension,
                    prompt_tokens=usage.prompt_tokens,
                    cost_yuan=Decimal(str(usage.cost_yuan)),
                    latency_ms=usage.latency_ms,
                    success=usage.success,
                    error_code=usage.error_code,
                    document_id=usage.document_id,
                    job_id=usage.job_id,
                )
            )
            await self._audit(
                document.uploaded_by,
                "document_processed",
                document.id,
                {"status": DocumentStatus.PROCESSING.value},
                {
                    "status": DocumentStatus.READY.value,
                    "chunks": len(chunks),
                    "quarantined": len(chunks) - len(clean_chunks),
                },
            )

    async def record_embedding_usage(self, usage: EmbeddingUsage) -> None:
        async with self._session.begin():
            self._session.add(
                EmbeddingUsageRecord(
                    id=uuid4(),
                    feature=usage.feature,
                    model=usage.model,
                    dimension=usage.dimension,
                    prompt_tokens=usage.prompt_tokens,
                    cost_yuan=Decimal(str(usage.cost_yuan)),
                    latency_ms=usage.latency_ms,
                    success=usage.success,
                    error_code=usage.error_code,
                    document_id=usage.document_id,
                    job_id=usage.job_id,
                )
            )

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
    ) -> tuple[RetrievalHit, ...]:
        async with self._session.begin():
            mismatch = await self._session.scalar(
                select(KnowledgeDocumentRecord.id)
                .where(
                    KnowledgeDocumentRecord.subject_id == subject_id,
                    KnowledgeDocumentRecord.status == DocumentStatus.READY.value,
                    or_(
                        KnowledgeDocumentRecord.embedding_model.is_(None),
                        KnowledgeDocumentRecord.embedding_model != embedding_model,
                        KnowledgeDocumentRecord.embedding_dimension.is_(None),
                        KnowledgeDocumentRecord.embedding_dimension != embedding_dimension,
                    ),
                )
                .limit(1)
            )
            if mismatch is not None:
                raise EmbeddingModelMismatch()

            distance = DocumentChunkRecord.embedding.cosine_distance(list(query_vector))
            statement = (
                select(
                    DocumentChunkRecord.id.label("chunk_id"),
                    DocumentChunkRecord.document_id.label("document_id"),
                    KnowledgeDocumentRecord.title.label("document_title"),
                    DocumentChunkRecord.page_start.label("page_start"),
                    DocumentChunkRecord.page_end.label("page_end"),
                    DocumentChunkRecord.content.label("content"),
                    DocumentChunkRecord.metadata_json.label("metadata"),
                    distance.label("distance"),
                )
                .join(
                    KnowledgeDocumentRecord,
                    KnowledgeDocumentRecord.id == DocumentChunkRecord.document_id,
                )
                .where(
                    KnowledgeDocumentRecord.status == DocumentStatus.READY.value,
                    KnowledgeDocumentRecord.subject_id == subject_id,
                    KnowledgeDocumentRecord.embedding_model == embedding_model,
                    KnowledgeDocumentRecord.embedding_dimension == embedding_dimension,
                    DocumentChunkRecord.subject_id == subject_id,
                    DocumentChunkRecord.embedding.is_not(None),
                    DocumentChunkRecord.is_quarantined.is_(False),
                    distance <= 1.0 - min_similarity,
                )
                .order_by(distance)
                .limit(top_k)
            )
            if chapter_id is not None:
                statement = statement.where(DocumentChunkRecord.chapter_id == chapter_id)
            if knowledge_point_ids:
                statement = statement.where(
                    exists(
                        select(DocumentChunkKnowledgePointRecord.chunk_id).where(
                            DocumentChunkKnowledgePointRecord.chunk_id
                            == DocumentChunkRecord.id,
                            DocumentChunkKnowledgePointRecord.knowledge_point_id.in_(
                                knowledge_point_ids
                            ),
                        )
                    )
                )
            rows = (await self._session.execute(statement)).mappings().all()
            chunk_ids = [row["chunk_id"] for row in rows]
            tags: dict[UUID, list[UUID]] = {chunk_id: [] for chunk_id in chunk_ids}
            if chunk_ids:
                tag_rows = (
                    await self._session.execute(
                        select(
                            DocumentChunkKnowledgePointRecord.chunk_id,
                            DocumentChunkKnowledgePointRecord.knowledge_point_id,
                        ).where(DocumentChunkKnowledgePointRecord.chunk_id.in_(chunk_ids))
                    )
                ).all()
                for chunk_id, point_id in tag_rows:
                    tags[chunk_id].append(point_id)
            return tuple(
                RetrievalHit(
                    chunk_id=row["chunk_id"],
                    document_id=row["document_id"],
                    document_title=row["document_title"],
                    page=row["page_start"],
                    page_end=row["page_end"],
                    snippet=row["content"],
                    similarity=max(-1.0, min(1.0, 1.0 - float(row["distance"]))),
                    knowledge_point_ids=tuple(tags[row["chunk_id"]]),
                    metadata=dict(row["metadata"]),
                )
                for row in rows
            )

    async def _job_for_worker(self, job_id: UUID, worker_id: str) -> DocumentProcessingJobRecord:
        job = await self._session.scalar(
            select(DocumentProcessingJobRecord)
            .where(
                DocumentProcessingJobRecord.id == job_id,
                DocumentProcessingJobRecord.worker_id == worker_id,
                DocumentProcessingJobRecord.status == JobStatus.RUNNING.value,
            )
            .with_for_update()
        )
        if job is None:
            raise DocumentJobActive("任务已不再由当前处理进程持有")
        return job

    async def _validate_scope(
        self,
        subject_id: UUID,
        chapter_id: UUID | None,
        knowledge_point_ids: tuple[UUID, ...],
    ) -> tuple[UUID, ...]:
        subject = await self._session.get(SubjectRecord, subject_id)
        if subject is None or not subject.is_active:
            raise DocumentScopeInvalid("所属课程不存在或已停用")
        if chapter_id is not None:
            chapter_id_found = await self._session.scalar(
                select(ChapterRecord.id).where(
                    ChapterRecord.id == chapter_id,
                    ChapterRecord.subject_id == subject_id,
                    ChapterRecord.is_active.is_(True),
                )
            )
            if chapter_id_found is None:
                raise DocumentScopeInvalid("所选章节不存在、已停用或不属于该课程")
        unique_points = tuple(dict.fromkeys(knowledge_point_ids))
        if unique_points:
            count = (
                await self._session.scalar(
                    select(func.count())
                    .select_from(KnowledgePointRecord)
                    .where(
                        KnowledgePointRecord.id.in_(unique_points),
                        KnowledgePointRecord.subject_id == subject_id,
                        KnowledgePointRecord.is_active.is_(True),
                    )
                )
                or 0
            )
            if int(count) != len(unique_points):
                raise DocumentScopeInvalid("所选考点不存在、已停用或不属于该课程")
        return unique_points

    async def _document_point_ids(self, document_id: UUID) -> tuple[UUID, ...]:
        tagged = list(
            await self._session.scalars(
                select(DocumentChunkKnowledgePointRecord.knowledge_point_id)
                .join(
                    DocumentChunkRecord,
                    DocumentChunkRecord.id == DocumentChunkKnowledgePointRecord.chunk_id,
                )
                .where(DocumentChunkRecord.document_id == document_id)
            )
        )
        if tagged:
            return tuple(dict.fromkeys(tagged))
        latest_job = await self._session.scalar(
            select(DocumentProcessingJobRecord)
            .where(DocumentProcessingJobRecord.document_id == document_id)
            .order_by(
                DocumentProcessingJobRecord.created_at.desc(),
                DocumentProcessingJobRecord.id.desc(),
            )
            .limit(1)
        )
        if latest_job is None:
            return ()
        return tuple(
            UUID(value)
            for value in self._payload_point_ids(latest_job.payload)
        )

    async def _replace_chunk_ownership(
        self,
        document_id: UUID,
        subject_id: UUID,
        chapter_id: UUID | None,
        knowledge_point_ids: tuple[UUID, ...],
    ) -> None:
        chunk_ids_expression = select(DocumentChunkRecord.id).where(
            DocumentChunkRecord.document_id == document_id
        )
        await self._session.execute(
            delete(DocumentChunkKnowledgePointRecord).where(
                DocumentChunkKnowledgePointRecord.chunk_id.in_(chunk_ids_expression)
            )
        )
        await self._session.execute(
            update(DocumentChunkRecord)
            .where(DocumentChunkRecord.document_id == document_id)
            .values(subject_id=subject_id, chapter_id=chapter_id)
        )
        chunk_ids = list(await self._session.scalars(chunk_ids_expression))
        for chunk_id in chunk_ids:
            for point_id in knowledge_point_ids:
                self._session.add(
                    DocumentChunkKnowledgePointRecord(
                        chunk_id=chunk_id,
                        knowledge_point_id=point_id,
                        subject_id=subject_id,
                    )
                )

    async def _chunk_views(
        self,
        records: list[DocumentChunkRecord],
    ) -> tuple[DocumentChunkView, ...]:
        result: list[DocumentChunkView] = []
        for record in records:
            tags = list(
                await self._session.scalars(
                    select(DocumentChunkKnowledgePointRecord.knowledge_point_id).where(
                        DocumentChunkKnowledgePointRecord.chunk_id == record.id
                    )
                )
            )
            result.append(
                DocumentChunkView(
                    id=record.id,
                    document_id=record.document_id,
                    subject_id=record.subject_id,
                    chapter_id=record.chapter_id,
                    sequence=record.sequence,
                    content=record.content,
                    page_start=record.page_start,
                    page_end=record.page_end,
                    metadata=record.metadata_json,
                    is_quarantined=record.is_quarantined,
                    quarantine_reason=record.quarantine_reason,
                    knowledge_point_ids=tuple(tags),
                )
            )
        return tuple(result)

    async def _audit(
        self,
        actor_id: UUID | None,
        action: str,
        target_id: UUID,
        before: dict[str, object] | None,
        after: dict[str, object] | None,
    ) -> None:
        self._session.add(
            AuditLogRecord(
                id=uuid4(),
                actor_id=actor_id,
                action=action,
                target_type="knowledge_document",
                target_id=target_id,
                before=before,
                after=after,
            )
        )

    @staticmethod
    def _map_document(record: KnowledgeDocumentRecord) -> DocumentView:
        return DocumentView(
            id=record.id,
            subject_id=record.subject_id,
            chapter_id=record.chapter_id,
            title=record.title,
            original_filename=record.original_filename,
            media_type=MediaType(record.media_type),
            file_size=record.file_size,
            sha256=record.sha256,
            storage_key=record.storage_key,
            status=DocumentStatus(record.status),
            parser_version=record.parser_version,
            embedding_model=record.embedding_model,
            embedding_dimension=record.embedding_dimension,
            chunk_count=record.chunk_count,
            quarantined_count=record.quarantined_count,
            processing_error=record.processing_error,
            uploaded_by=record.uploaded_by,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    @staticmethod
    def _map_job(record: DocumentProcessingJobRecord) -> JobView:
        return JobView(
            id=record.id,
            document_id=record.document_id,
            job_type=record.job_type,
            status=JobStatus(record.status),
            attempts=record.attempts,
            payload=record.payload,
            error_message=record.error_message,
            worker_id=record.worker_id,
            heartbeat_at=record.heartbeat_at,
            created_at=record.created_at,
            started_at=record.started_at,
            finished_at=record.finished_at,
        )

    @staticmethod
    def _payload_point_ids(payload: dict[str, object]) -> list[str]:
        raw = payload.get("knowledge_point_ids")
        if not isinstance(raw, list):
            return []
        return [str(value) for value in raw if isinstance(value, (str, UUID))]
