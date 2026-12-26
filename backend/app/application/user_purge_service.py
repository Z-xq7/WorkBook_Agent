"""到期注销账号清理用例。"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.application.auth_ports import Clock
from app.application.user_settings_ports import PurgeSummary

logger = logging.getLogger(__name__)


class UserPurgeStore(Protocol):
    async def list_due_user_ids(self, now: datetime, limit: int) -> list[UUID]: ...

    async def purge_user(self, user_id: UUID, now: datetime) -> bool: ...


class UserPurgeService:
    def __init__(self, store: UserPurgeStore, clock: Clock, limit: int = 20) -> None:
        self._store = store
        self._clock = clock
        self._limit = limit

    async def purge_due(self) -> PurgeSummary:
        now = self._clock.now()
        due_ids = await self._store.list_due_user_ids(now, self._limit)
        purged = 0
        failed = 0
        for user_id in due_ids:
            try:
                if await self._store.purge_user(user_id, now):
                    purged += 1
                    logger.info("user_account_purged user_id=%s", user_id)
            except Exception:
                failed += 1
                logger.exception("user_account_purge_failed user_id=%s", user_id)
        return PurgeSummary(scanned=len(due_ids), purged=purged, failed=failed)
