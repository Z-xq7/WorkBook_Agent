"""参考评分 Worker：领取待评分记录、调用参考评分服务并写回结果。"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import socket
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.knowledge_base_ports import EmbeddingProvider
from app.application.llm_ports import LlmProvider
from app.application.reference_grade_ports import ReferenceGradeJob
from app.application.reference_grade_service import ReferenceGradeService
from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.infrastructure.embedding_providers import create_embedding_provider
from app.infrastructure.llm_providers import create_llm_provider
from app.infrastructure.reference_grade_store import (
    FAILURE_MESSAGE,
    SqlAlchemyReferenceGradeStore,
)

logger = logging.getLogger(__name__)

DEFAULT_POLL_INTERVAL_SECONDS = 1.0
DEFAULT_BATCH_SIZE = 3
DEFAULT_STALE_SECONDS = 180.0


def default_reference_grade_worker_id() -> str:
    return f"reference-grade-{socket.gethostname()}-{os.getpid()}"


async def process_reference_grades_once(
    *,
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    embeddings: EmbeddingProvider,
    llm: LlmProvider,
    worker_id: str,
    batch_size: int = DEFAULT_BATCH_SIZE,
    now: datetime | None = None,
) -> int:
    current = now or datetime.now(UTC)
    async with sessions() as session:
        store = SqlAlchemyReferenceGradeStore(session)
        await store.expire_stale(
            now=current, stale_seconds=DEFAULT_STALE_SECONDS
        )
        jobs = await store.claim_pending(
            worker_id=worker_id, limit=batch_size, now=current
        )
    if not jobs:
        return 0
    service = ReferenceGradeService(
        settings=settings,
        sessions=sessions,
        embeddings=embeddings,
        shared_llm=llm,
    )

    async def handle(job: ReferenceGradeJob) -> None:
        try:
            outcome = await service.grade(
                user_id=job.user_id,
                snapshot=job.snapshot,
                student_text=job.student_text,
            )
        except Exception as error:
            logger.warning(
                "reference_grade_failed grade_id=%s error_type=%s",
                job.grade_id,
                type(error).__name__,
            )
            async with sessions() as session:
                await SqlAlchemyReferenceGradeStore(session).fail(
                    job.grade_id, FAILURE_MESSAGE
                )
            return
        try:
            async with sessions() as session:
                await SqlAlchemyReferenceGradeStore(
                    session,
                    reference_mastery_default=settings.mastery_include_short_answer,
                ).complete(
                    job,
                    outcome,
                    mastery_weight=settings.mastery_short_answer_weight,
                )
        except Exception as error:
            logger.error(
                "reference_grade_complete_failed grade_id=%s error_type=%s",
                job.grade_id,
                type(error).__name__,
            )
            async with sessions() as session:
                await SqlAlchemyReferenceGradeStore(session).fail(
                    job.grade_id, FAILURE_MESSAGE
                )

    await asyncio.gather(*(handle(job) for job in jobs))
    return len(jobs)


async def run_reference_grade_worker(
    settings: Settings,
    stop_event: asyncio.Event | None = None,
    *,
    worker_id: str | None = None,
    poll_interval: float = DEFAULT_POLL_INTERVAL_SECONDS,
    batch_size: int = DEFAULT_BATCH_SIZE,
    embeddings: EmbeddingProvider | None = None,
    llm_provider: LlmProvider | None = None,
) -> None:
    stop = stop_event or asyncio.Event()
    identity = worker_id or default_reference_grade_worker_id()
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    owned_embeddings = embeddings is None
    owned_llm = llm_provider is None
    embedding_provider = embeddings
    llm = llm_provider
    logger.info("reference_grade_worker_started worker_id=%s", identity)
    try:
        while not stop.is_set():
            processed = 0
            try:
                if embedding_provider is None:
                    embedding_provider = await asyncio.to_thread(
                        create_embedding_provider, settings
                    )
                if llm is None:
                    llm = await asyncio.to_thread(create_llm_provider, settings)
                processed = await process_reference_grades_once(
                    settings=settings,
                    sessions=sessions,
                    embeddings=embedding_provider,
                    llm=llm,
                    worker_id=identity,
                    batch_size=batch_size,
                )
            except Exception as error:
                logger.error(
                    "reference_grade_worker_cycle_failed worker_id=%s error_type=%s",
                    identity,
                    type(error).__name__,
                )
            if processed == 0 and not stop.is_set():
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=poll_interval)
    finally:
        if owned_embeddings and embedding_provider is not None:
            await embedding_provider.close()
        if owned_llm and llm is not None:
            await llm.close()
        await engine.dispose()
        logger.info("reference_grade_worker_stopped worker_id=%s", identity)
