"""练习册导出 Worker：领取任务、渲染校验、原子写盘与失败回收。"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import socket
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.export_ports import ObjectStorage, PdfRendererPort
from app.application.generation_ports import GenerationJobLost
from app.core.beijing_time import BEIJING
from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.domain.export import (
    ExportFormat,
    ExportKind,
    ExportSnapshot,
    build_export_view,
    export_storage_key,
    kinds_for_source,
)
from app.infrastructure.document_storage import LocalDocumentStorage
from app.infrastructure.export.docx_renderer import render_docx
from app.infrastructure.export.html_renderer import render_html
from app.infrastructure.export.markdown_renderer import render_markdown
from app.infrastructure.export.pdf_renderer import create_pdf_renderer
from app.infrastructure.export.validation import (
    ExportRenderFailed,
    validate_rendered_export,
)
from app.infrastructure.workbook_export_store import (
    SqlAlchemyWorkbookExportStore,
)

logger = logging.getLogger(__name__)

DEFAULT_POLL_INTERVAL_SECONDS = 1.0
DEFAULT_SCAN_INTERVAL_SECONDS = 15.0
DEFAULT_HEARTBEAT_INTERVAL_SECONDS = 5.0
DEFAULT_HEARTBEAT_TIMEOUT_SECONDS = 30.0
DEFAULT_TASK_TIMEOUT_SECONDS = 120.0
PDF_UNAVAILABLE_MESSAGE = "PDF 渲染器不可用，请检查运行环境"
GENERIC_FAILURE_MESSAGE = "导出失败，请重试"
TIMEOUT_FAILURE_MESSAGE = "导出超时，请重试"


class _RenderedFile:
    __slots__ = ("content", "fmt", "kind")

    def __init__(
        self, *, kind: ExportKind, fmt: ExportFormat, content: bytes
    ) -> None:
        self.kind = kind
        self.fmt = fmt
        self.content = content


def default_export_worker_id() -> str:
    return f"export-{socket.gethostname()}-{os.getpid()}"


async def _render_file(
    *,
    snapshot: ExportSnapshot,
    kind: ExportKind,
    fmt: ExportFormat,
    export_date: str,
    pdf_renderer: PdfRendererPort | None,
) -> bytes:
    view = build_export_view(snapshot, kind, export_date)
    if fmt is ExportFormat.DOCX:
        content = render_docx(view)
    elif fmt is ExportFormat.MARKDOWN:
        content = render_markdown(view)
    else:
        if pdf_renderer is None:
            raise ExportRenderFailed(PDF_UNAVAILABLE_MESSAGE)
        html = render_html(view)
        content = await asyncio.to_thread(pdf_renderer.render, html)
    validate_rendered_export(kind, fmt, content, view)
    return content


async def _delete_keys(
    storage: ObjectStorage,
    keys: Sequence[str],
) -> None:
    for key in keys:
        with contextlib.suppress(Exception):
            await storage.delete(key)


async def _fail_task(
    sessions: async_sessionmaker[AsyncSession],
    *,
    task_id: UUID,
    worker_id: str,
    message: str,
) -> None:
    with contextlib.suppress(Exception):
        async with sessions() as session:
            await SqlAlchemyWorkbookExportStore(session).fail_export(
                task_id=task_id,
                worker_id=worker_id,
                message=message,
                now=datetime.now(UTC),
            )


async def _heartbeat_loop(
    sessions: async_sessionmaker[AsyncSession],
    *,
    task_id: UUID,
    worker_id: str,
    interval: float,
    lost: asyncio.Event,
) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            async with sessions() as session:
                await SqlAlchemyWorkbookExportStore(session).heartbeat(
                    task_id=task_id,
                    worker_id=worker_id,
                    now=datetime.now(UTC),
                )
        except GenerationJobLost:
            lost.set()
            return
        except Exception as error:
            logger.error(
                "export_heartbeat_failed task_id=%s worker_id=%s error_type=%s",
                task_id,
                worker_id,
                type(error).__name__,
            )
            continue


async def process_next_export_task(
    *,
    sessions: async_sessionmaker[AsyncSession],
    storage: ObjectStorage,
    worker_id: str,
    pdf_renderer: PdfRendererPort | None,
    timeout_seconds: float = DEFAULT_TASK_TIMEOUT_SECONDS,
    heartbeat_interval: float = DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
    now: datetime | None = None,
) -> bool:
    current = now or datetime.now(UTC)
    try:
        async with sessions() as session:
            claimed = await SqlAlchemyWorkbookExportStore(
                session
            ).claim_export_task(
                worker_id=worker_id,
                timeout_seconds=timeout_seconds,
                now=current,
            )
    except Exception as error:
        logger.error(
            "export_claim_failed worker_id=%s error_type=%s",
            worker_id,
            type(error).__name__,
        )
        return False
    if claimed is None:
        return False
    task, snapshot, formats = claimed
    task_id = task.id
    user_id = task.user_id
    raw_workbook_id = task.params.get("workbook_id")
    try:
        workbook_id = UUID(str(raw_workbook_id))
    except ValueError:
        await _fail_task(
            sessions,
            task_id=task_id,
            worker_id=worker_id,
            message=GENERIC_FAILURE_MESSAGE,
        )
        return True
    total = len(kinds_for_source(snapshot.source)) * len(formats)
    done = 0
    written_keys: list[str] = []
    lost = asyncio.Event()
    heartbeat = asyncio.create_task(
        _heartbeat_loop(
            sessions,
            task_id=task_id,
            worker_id=worker_id,
            interval=heartbeat_interval,
            lost=lost,
        )
    )
    try:
        async with asyncio.timeout(timeout_seconds):
            export_date = current.astimezone(BEIJING).strftime("%Y-%m-%d")
            rendered: list[_RenderedFile] = []
            for kind in kinds_for_source(snapshot.source):
                for fmt in formats:
                    if lost.is_set():
                        raise GenerationJobLost()
                    content = await _render_file(
                        snapshot=snapshot,
                        kind=kind,
                        fmt=fmt,
                        export_date=export_date,
                        pdf_renderer=pdf_renderer,
                    )
                    rendered.append(
                        _RenderedFile(kind=kind, fmt=fmt, content=content)
                    )
                    done += 1
                    if lost.is_set():
                        raise GenerationJobLost()
                    async with sessions() as session:
                        await SqlAlchemyWorkbookExportStore(
                            session
                        ).update_progress(
                            task_id=task_id,
                            worker_id=worker_id,
                            done=done,
                            total=total,
                            now=datetime.now(UTC),
                        )
            if lost.is_set():
                raise GenerationJobLost()
            artifacts: list[
                tuple[UUID, ExportKind, ExportFormat, str, int]
            ] = []
            result_files: list[tuple[str, str]] = []
            for item in rendered:
                if lost.is_set():
                    raise GenerationJobLost()
                key = export_storage_key(
                    user_id=user_id,
                    workbook_id=workbook_id,
                    kind=item.kind,
                    fmt=item.fmt,
                )
                await _put(storage, key, item.content)
                written_keys.append(key)
                artifacts.append(
                    (user_id, item.kind, item.fmt, key, len(item.content))
                )
                result_files.append((item.kind.value, item.fmt.value))
            async with sessions() as session:
                await SqlAlchemyWorkbookExportStore(session).complete_export(
                    task_id=task_id,
                    worker_id=worker_id,
                    artifacts=artifacts,
                    result_files=result_files,
                    now=datetime.now(UTC),
                )
            written_keys.clear()
        return True
    except GenerationJobLost:
        # 所有权已丢失时不得删除固定键，避免误删新任务重试后写入的产物。
        logger.info(
            "export_task_ownership_lost task_id=%s worker_id=%s",
            task_id,
            worker_id,
        )
        return True
    except TimeoutError:
        await _delete_keys(storage, written_keys)
        await _fail_task(
            sessions,
            task_id=task_id,
            worker_id=worker_id,
            message=TIMEOUT_FAILURE_MESSAGE,
        )
        return True
    except ExportRenderFailed as error:
        await _delete_keys(storage, written_keys)
        message = str(error)
        if message != PDF_UNAVAILABLE_MESSAGE:
            message = GENERIC_FAILURE_MESSAGE
        await _fail_task(
            sessions,
            task_id=task_id,
            worker_id=worker_id,
            message=message,
        )
        return True
    except Exception as error:
        await _delete_keys(storage, written_keys)
        logger.error(
            "export_task_failed task_id=%s worker_id=%s error_type=%s",
            task_id,
            worker_id,
            type(error).__name__,
        )
        await _fail_task(
            sessions,
            task_id=task_id,
            worker_id=worker_id,
            message=GENERIC_FAILURE_MESSAGE,
        )
        return True
    finally:
        heartbeat.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await heartbeat


async def _put(storage: ObjectStorage, key: str, content: bytes) -> None:
    await storage.put(key, content)


async def _expire_and_cleanup(
    sessions: async_sessionmaker[AsyncSession],
    storage: ObjectStorage,
    *,
    now: datetime,
    heartbeat_timeout_seconds: float,
) -> int:
    async with sessions() as session:
        expired = await SqlAlchemyWorkbookExportStore(
            session
        ).expire_stale_exports(
            now=now,
            heartbeat_timeout_seconds=heartbeat_timeout_seconds,
        )
    keys: list[str] = []
    for user_id, workbook_id, source, formats in expired:
        for raw_format in formats:
            try:
                fmt = ExportFormat(raw_format)
            except ValueError:
                continue
            for kind in kinds_for_source(source):
                keys.append(
                    export_storage_key(
                        user_id=user_id,
                        workbook_id=workbook_id,
                        kind=kind,
                        fmt=fmt,
                    )
                )
    await _delete_keys(storage, keys)
    return len(expired)


async def run_export_worker(
    settings: Settings,
    stop_event: asyncio.Event | None = None,
    *,
    worker_id: str | None = None,
    poll_interval: float = DEFAULT_POLL_INTERVAL_SECONDS,
    scan_interval: float = DEFAULT_SCAN_INTERVAL_SECONDS,
    heartbeat_interval: float = DEFAULT_HEARTBEAT_INTERVAL_SECONDS,
    heartbeat_timeout: float = DEFAULT_HEARTBEAT_TIMEOUT_SECONDS,
    task_timeout_seconds: float = DEFAULT_TASK_TIMEOUT_SECONDS,
    pdf_renderer: PdfRendererPort | None = None,
    storage: ObjectStorage | None = None,
    clock: Callable[[], datetime] | None = None,
) -> None:
    stop = stop_event or asyncio.Event()
    identity = worker_id or default_export_worker_id()
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    object_storage = storage or LocalDocumentStorage(settings.storage_root)
    renderer = pdf_renderer
    if renderer is None:
        renderer = create_pdf_renderer(settings)
    now_fn = clock or (lambda: datetime.now(UTC))
    next_scan = 0.0
    logger.info("export_worker_started worker_id=%s", identity)
    try:
        while not stop.is_set():
            loop_now = asyncio.get_running_loop().time()
            if loop_now >= next_scan:
                try:
                    expired = await _expire_and_cleanup(
                        sessions,
                        object_storage,
                        now=now_fn(),
                        heartbeat_timeout_seconds=heartbeat_timeout,
                    )
                    if expired:
                        logger.info(
                            "export_worker_expired worker_id=%s count=%d",
                            identity,
                            expired,
                        )
                except Exception as error:
                    logger.error(
                        "export_expiry_scan_failed worker_id=%s error_type=%s",
                        identity,
                        type(error).__name__,
                    )
                next_scan = loop_now + scan_interval
            processed = False
            try:
                processed = await process_next_export_task(
                    sessions=sessions,
                    storage=object_storage,
                    worker_id=identity,
                    pdf_renderer=renderer,
                    timeout_seconds=task_timeout_seconds,
                    heartbeat_interval=heartbeat_interval,
                    now=now_fn(),
                )
            except Exception as error:
                logger.error(
                    "export_worker_cycle_failed worker_id=%s error_type=%s",
                    identity,
                    type(error).__name__,
                )
            if not processed and not stop.is_set():
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=poll_interval)
    finally:
        await engine.dispose()
        logger.info("export_worker_stopped worker_id=%s", identity)


__all__ = [
    "DEFAULT_HEARTBEAT_INTERVAL_SECONDS",
    "DEFAULT_POLL_INTERVAL_SECONDS",
    "DEFAULT_SCAN_INTERVAL_SECONDS",
    "DEFAULT_TASK_TIMEOUT_SECONDS",
    "process_next_export_task",
    "run_export_worker",
]
