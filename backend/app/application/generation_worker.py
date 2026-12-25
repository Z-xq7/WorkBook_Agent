"""独立生成任务 Worker 循环。"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import socket
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.generation_ports import (
    GenerationJobLost,
    GenerationTaskView,
    SupplementExerciseClosed,
)
from app.application.knowledge_base_ports import (
    DocumentStore,
    EmbeddingProvider,
)
from app.application.llm_ports import LlmProvider
from app.application.model_gateway import resolve_generation_llm
from app.application.question_generation import (
    GenerationRuntimeConfig,
    QuestionGenerator,
)
from app.application.variant_ports import VariantSourceUnavailable
from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.domain.generation import TaskStatus
from app.domain.model_settings import (
    CustomModelUnavailable,
    ModelSettingsInvalid,
)
from app.infrastructure.embedding_providers import create_embedding_provider
from app.infrastructure.generation_store import SqlAlchemyGenerationTaskStore
from app.infrastructure.knowledge_base_store import SqlAlchemyDocumentStore
from app.infrastructure.llm_providers import create_llm_provider

logger = logging.getLogger(__name__)

DEFAULT_POLL_INTERVAL_SECONDS = 1.0
DEFAULT_SCAN_INTERVAL_SECONDS = 15.0
DEFAULT_HEARTBEAT_INTERVAL_SECONDS = 5.0


def default_generation_worker_id() -> str:
    return f"generation-{socket.gethostname()}-{os.getpid()}"


async def run_generation_worker(
    settings: Settings,
    stop_event: asyncio.Event | None = None,
    *,
    worker_id: str | None = None,
    poll_interval: float = DEFAULT_POLL_INTERVAL_SECONDS,
    scan_interval: float = DEFAULT_SCAN_INTERVAL_SECONDS,
    heartbeat_timeout: float | None = None,
    heartbeat_interval: float = DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
    task_timeout_seconds: float | None = None,
    llm_provider: LlmProvider | None = None,
    embeddings: EmbeddingProvider | None = None,
) -> None:
    stop = stop_event or asyncio.Event()
    identity = worker_id or default_generation_worker_id()
    heartbeat_limit = (
        settings.llm_heartbeat_timeout_seconds
        if heartbeat_timeout is None
        else heartbeat_timeout
    )
    task_timeout = (
        settings.llm_task_timeout_seconds
        if task_timeout_seconds is None
        else task_timeout_seconds
    )
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    owned_llm = llm_provider is None
    owned_embeddings = embeddings is None
    llm = llm_provider
    embedding_provider = embeddings
    next_scan = 0.0
    logger.info("generation_worker_started worker_id=%s", identity)
    try:
        while not stop.is_set():
            now = asyncio.get_running_loop().time()
            if now >= next_scan:
                try:
                    async with sessions() as session:
                        expired = await SqlAlchemyGenerationTaskStore(
                            session
                        ).expire_stale_tasks(
                            datetime.now(UTC)
                            - timedelta(seconds=heartbeat_limit)
                        )
                    if expired:
                        logger.info(
                            "generation_worker_expired_tasks worker_id=%s count=%d",
                            identity,
                            expired,
                        )
                except Exception as error:
                    logger.error(
                        "generation_worker_expiry_failed worker_id=%s error_type=%s",
                        identity,
                        type(error).__name__,
                    )
                next_scan = now + scan_interval

            claimed = False
            try:
                async with sessions() as session:
                    store = SqlAlchemyGenerationTaskStore(session)
                    task = await store.claim_task(
                        identity,
                        global_limit=settings.llm_global_task_concurrency,
                        timeout_seconds=task_timeout,
                    )
                    if task is not None:
                        claimed = True
                        if llm is None:
                            llm = await asyncio.to_thread(
                                create_llm_provider,
                                settings,
                            )
                        if embedding_provider is None:
                            embedding_provider = await asyncio.to_thread(
                                create_embedding_provider,
                                settings,
                            )
                        await _process_task(
                            settings=settings,
                            sessions=sessions,
                            session=session,
                            store=store,
                            task=task,
                            worker_id=identity,
                            llm=llm,
                            embeddings=embedding_provider,
                            heartbeat_interval=heartbeat_interval,
                            task_timeout_seconds=task_timeout,
                        )
            except Exception as error:
                logger.error(
                    "generation_worker_cycle_failed worker_id=%s error_type=%s",
                    identity,
                    type(error).__name__,
                )

            if not claimed and not stop.is_set():
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=poll_interval)
    finally:
        if owned_llm and llm is not None:
            await llm.close()
        if owned_embeddings and embedding_provider is not None:
            await embedding_provider.close()
        await engine.dispose()
        logger.info("generation_worker_stopped worker_id=%s", identity)


async def _process_task(
    *,
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    session: AsyncSession,
    store: SqlAlchemyGenerationTaskStore,
    task: GenerationTaskView,
    worker_id: str,
    llm: LlmProvider,
    embeddings: EmbeddingProvider,
    heartbeat_interval: float,
    task_timeout_seconds: float,
) -> None:
    try:
        resolved = await resolve_generation_llm(
            settings=settings,
            sessions=sessions,
            user_id=task.user_id,
            shared_llm=llm,
        )
    except (CustomModelUnavailable, ModelSettingsInvalid):
        await _finish_interrupted_task(
            store,
            task,
            worker_id,
            status_code="CUSTOM_MODEL_UNAVAILABLE",
            message="自定义模型配置不可用，请重新保存模型设置或恢复平台默认模型后重试",
            target=task.progress.get("target", 0),
        )
        return
    documents: DocumentStore = SqlAlchemyDocumentStore(session)
    generator = QuestionGenerator(
        store=store,
        documents=documents,
        embeddings=embeddings,
        llm=resolved.provider,
        config=GenerationRuntimeConfig(
            llm_model=resolved.model,
            embedding_model=settings.embedding_model,
            embedding_dimension=settings.embedding_dimension,
            dedup_threshold=settings.generation_dedup_threshold,
            scorecard_threshold=settings.generation_scorecard_threshold,
            rag_top_k=settings.generation_rag_top_k,
            max_transient_retries=resolved.max_transient_retries,
            question_timeout_seconds=resolved.timeout_seconds,
            input_price_yuan_per_million=resolved.input_price_yuan_per_million,
            output_price_yuan_per_million=resolved.output_price_yuan_per_million,
            model_source=resolved.source.value,
        ),
    )
    heartbeat = asyncio.create_task(
        _heartbeat_loop(
            sessions,
            task.id,
            worker_id,
            heartbeat_interval,
        )
    )
    try:
        await store.set_runtime_model(task.id, worker_id, resolved.model)
        async with asyncio.timeout(task_timeout_seconds):
            await generator.generate(task, worker_id)
    except TimeoutError:
        await _finish_interrupted_task(
            store,
            task,
            worker_id,
            status_code="GENERATION_TIMEOUT",
            message="生成任务超时",
            target=task.progress.get("target", 0),
        )
    except GenerationJobLost:
        logger.info(
            "generation_task_ownership_lost task_id=%s worker_id=%s",
            task.id,
            worker_id,
        )
    except VariantSourceUnavailable as error:
        await _finish_interrupted_task(
            store,
            task,
            worker_id,
            status_code=error.code,
            message=error.message,
            target=task.progress.get("target", 0),
        )
    except SupplementExerciseClosed as error:
        await _finish_interrupted_task(
            store,
            task,
            worker_id,
            status_code=error.code,
            message=error.message,
            target=task.progress.get("target", 0),
        )
    except Exception as error:
        logger.error(
            "generation_task_failed task_id=%s worker_id=%s error_type=%s",
            task.id,
            worker_id,
            type(error).__name__,
        )
        await _finish_interrupted_task(
            store,
            task,
            worker_id,
            status_code="GENERATION_WORKER_FAILED",
            message="生成任务处理失败",
            target=task.progress.get("target", 0),
        )
    finally:
        heartbeat.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await heartbeat
        await resolved.close()


async def _heartbeat_loop(
    sessions: async_sessionmaker[AsyncSession],
    task_id: UUID,
    worker_id: str,
    interval: float,
) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            async with sessions() as session:
                await SqlAlchemyGenerationTaskStore(session).heartbeat(
                    task_id,
                    worker_id,
                    {},
                )
        except GenerationJobLost:
            return
        except Exception as error:
            logger.error(
                "generation_heartbeat_failed task_id=%s worker_id=%s error_type=%s",
                task_id,
                worker_id,
                type(error).__name__,
            )
            return


async def _finish_interrupted_task(
    store: SqlAlchemyGenerationTaskStore,
    task: GenerationTaskView,
    worker_id: str,
    *,
    status_code: str,
    message: str,
    target: object,
) -> None:
    try:
        current = await store.get_task_for_user(task.id, task.user_id)
    except Exception:
        return
    if current.status is not TaskStatus.RUNNING:
        return
    succeeded_raw = current.progress.get("succeeded", 0)
    succeeded = (
        succeeded_raw
        if isinstance(succeeded_raw, int) and not isinstance(succeeded_raw, bool)
        else 0
    )
    target_count = target if isinstance(target, int) and target > 0 else succeeded
    failed = max(0, target_count - succeeded)
    status = (
        TaskStatus.PARTIALLY_SUCCEEDED if succeeded > 0 else TaskStatus.FAILED
    )
    existing_ids = (
        current.result.get("question_ids", []) if current.result is not None else []
    )
    result: dict[str, object] = {
        "exercise_id": str(current.exercise_id),
        "target": target_count,
        "succeeded": succeeded,
        "failed": failed,
        "question_ids": list(existing_ids) if isinstance(existing_ids, list) else [],
        "failures": [
            {
                "index": succeeded + 1,
                "code": status_code,
                "message": message,
            }
        ],
    }
    try:
        await store.finalize_task(
            task.id,
            worker_id,
            status=status,
            result=result,
            error_code=status_code,
            error_message=message,
        )
    except GenerationJobLost:
        return
