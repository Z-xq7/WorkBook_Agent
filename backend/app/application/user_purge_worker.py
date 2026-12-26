"""注销账号到期清理后台循环。"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import UTC, datetime

from app.application.auth_ports import Clock
from app.application.user_purge_service import UserPurgeService
from app.application.user_settings_ports import PurgeSummary
from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.infrastructure.document_storage import LocalDocumentStorage
from app.infrastructure.user_purge_store import SqlAlchemyUserPurgeStore

logger = logging.getLogger(__name__)

DEFAULT_PURGE_INTERVAL_SECONDS = 60.0
DEFAULT_PURGE_LIMIT = 20


class _SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


async def purge_due_accounts(
    settings: Settings,
    clock: Clock | None = None,
    *,
    limit: int = DEFAULT_PURGE_LIMIT,
) -> PurgeSummary:
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    storage = LocalDocumentStorage(settings.storage_root)
    try:
        async with sessions() as session:
            service = UserPurgeService(
                SqlAlchemyUserPurgeStore(session, storage),
                clock or _SystemClock(),
                limit=limit,
            )
            return await service.purge_due()
    finally:
        await engine.dispose()


async def run_user_purge_worker(
    settings: Settings,
    stop_event: asyncio.Event | None = None,
    *,
    interval_seconds: float = DEFAULT_PURGE_INTERVAL_SECONDS,
    limit: int = DEFAULT_PURGE_LIMIT,
) -> None:
    stop = stop_event or asyncio.Event()
    while not stop.is_set():
        try:
            summary = await purge_due_accounts(settings, limit=limit)
            if summary.purged or summary.failed:
                logger.info(
                    "user_purge_scan scanned=%d purged=%d failed=%d",
                    summary.scanned,
                    summary.purged,
                    summary.failed,
                )
        except Exception:
            logger.exception("user_purge_scan_failed")
        if not stop.is_set():
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
