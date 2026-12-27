"""知识库文档处理 Worker 独立进程入口。"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import signal
import socket
from datetime import UTC, datetime, timedelta
from types import FrameType

from app.application.document_processing import DocumentProcessor
from app.application.export_worker import run_export_worker
from app.application.generation_worker import run_generation_worker
from app.application.reference_grade_worker import run_reference_grade_worker
from app.application.user_purge_worker import run_user_purge_worker
from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.infrastructure.document_parsers import DocumentTextParser
from app.infrastructure.document_storage import LocalDocumentStorage
from app.infrastructure.embedding_providers import create_embedding_provider
from app.infrastructure.knowledge_base_store import SqlAlchemyDocumentStore

logger = logging.getLogger(__name__)

DEFAULT_POLL_INTERVAL_SECONDS = 1.0
DEFAULT_SCAN_INTERVAL_SECONDS = 15.0
DEFAULT_HEARTBEAT_TIMEOUT_SECONDS = 120.0


def default_worker_id() -> str:
    return f"{socket.gethostname()}-{os.getpid()}"


async def _run_document_worker(
    settings: Settings,
    stop_event: asyncio.Event | None = None,
    *,
    worker_id: str | None = None,
    poll_interval: float = DEFAULT_POLL_INTERVAL_SECONDS,
    scan_interval: float = DEFAULT_SCAN_INTERVAL_SECONDS,
    heartbeat_timeout: float = DEFAULT_HEARTBEAT_TIMEOUT_SECONDS,
) -> None:
    stop = stop_event or asyncio.Event()
    identity = worker_id or default_worker_id()
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    embeddings = await asyncio.to_thread(create_embedding_provider, settings)
    storage = LocalDocumentStorage(settings.storage_root)
    parser = DocumentTextParser()
    next_scan = 0.0
    logger.info("worker_started worker_id=%s", identity)
    try:
        while not stop.is_set():
            now = asyncio.get_running_loop().time()
            if now >= next_scan:
                try:
                    async with sessions() as session:
                        store = SqlAlchemyDocumentStore(session)
                        expired = await store.expire_stale_jobs(
                            datetime.now(UTC) - timedelta(seconds=heartbeat_timeout)
                        )
                    if expired:
                        logger.info(
                            "worker_expired_jobs worker_id=%s count=%d",
                            identity,
                            expired,
                        )
                except Exception as error:
                    logger.error(
                        "worker_expiry_scan_failed worker_id=%s error_type=%s",
                        identity,
                        type(error).__name__,
                    )
                next_scan = now + scan_interval

            processed = False
            try:
                async with sessions() as session:
                    processor = DocumentProcessor(
                        store=SqlAlchemyDocumentStore(session),
                        storage=storage,
                        parser=parser,
                        embeddings=embeddings,
                        embedding_model=settings.embedding_model,
                        embedding_dimension=settings.embedding_dimension,
                    )
                    processed = await processor.process_next(identity)
            except Exception as error:
                logger.error(
                    "worker_cycle_failed worker_id=%s error_type=%s",
                    identity,
                    type(error).__name__,
                )

            if not processed and not stop.is_set():
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=poll_interval)
    finally:
        await embeddings.close()
        await engine.dispose()
        logger.info("worker_stopped worker_id=%s", identity)


async def run_worker(
    settings: Settings,
    stop_event: asyncio.Event | None = None,
    *,
    worker_id: str | None = None,
    poll_interval: float = DEFAULT_POLL_INTERVAL_SECONDS,
    scan_interval: float = DEFAULT_SCAN_INTERVAL_SECONDS,
    heartbeat_timeout: float = DEFAULT_HEARTBEAT_TIMEOUT_SECONDS,
) -> None:
    stop = stop_event or asyncio.Event()
    identity = worker_id or default_worker_id()
    async with asyncio.TaskGroup() as group:
        group.create_task(
            _run_document_worker(
                settings,
                stop,
                worker_id=identity,
                poll_interval=poll_interval,
                scan_interval=scan_interval,
                heartbeat_timeout=heartbeat_timeout,
            )
        )
        group.create_task(
            run_generation_worker(
                settings,
                stop,
                worker_id=f"generation-{identity}",
                poll_interval=poll_interval,
                scan_interval=scan_interval,
                heartbeat_timeout=heartbeat_timeout,
            )
        )
        group.create_task(
            run_export_worker(
                settings,
                stop,
                worker_id=f"export-{identity}",
                poll_interval=poll_interval,
                scan_interval=scan_interval,
                heartbeat_timeout=heartbeat_timeout,
            )
        )
        group.create_task(
            run_reference_grade_worker(
                settings,
                stop,
                worker_id=f"reference-grade-{identity}",
                poll_interval=poll_interval,
            )
        )
        group.create_task(run_user_purge_worker(settings, stop))


def install_stop_handlers(stop_event: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()

    def request_stop(_signum: int, _frame: FrameType | None) -> None:
        loop.call_soon_threadsafe(stop_event.set)

    for handled_signal in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(handled_signal, request_stop)
        except (OSError, ValueError):
            continue


async def main() -> None:
    settings = Settings.load()
    stop_event = asyncio.Event()
    install_stop_handlers(stop_event)
    await run_worker(settings, stop_event)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    asyncio.run(main())
