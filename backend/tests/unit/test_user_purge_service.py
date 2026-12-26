"""到期注销清理用例单元测试。"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from app.application.user_purge_service import UserPurgeService


class _FixedClock:
    def now(self) -> datetime:
        return datetime(2026, 12, 26, tzinfo=UTC)


class _FakePurgeStore:
    def __init__(self, due: list[UUID], outcomes: dict[UUID, bool | Exception]) -> None:
        self.due = due
        self.outcomes = outcomes
        self.list_limits: list[int] = []
        self.purge_calls: list[tuple[UUID, datetime]] = []

    async def list_due_user_ids(self, now: datetime, limit: int) -> list[UUID]:
        assert now == datetime(2026, 12, 26, tzinfo=UTC)
        self.list_limits.append(limit)
        return self.due

    async def purge_user(self, user_id: UUID, now: datetime) -> bool:
        self.purge_calls.append((user_id, now))
        outcome = self.outcomes[user_id]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.mark.asyncio
async def test_purge_due_isolates_failures_and_counts_results() -> None:
    ok = uuid4()
    broken = uuid4()
    locked = uuid4()
    store = _FakePurgeStore(
        due=[ok, broken, locked],
        outcomes={ok: True, broken: RuntimeError("boom"), locked: False},
    )
    service = UserPurgeService(store, _FixedClock(), limit=7)  # type: ignore[arg-type]

    summary = await service.purge_due()

    assert (summary.scanned, summary.purged, summary.failed) == (3, 1, 1)
    assert store.list_limits == [7]
    assert [call[0] for call in store.purge_calls] == [ok, broken, locked]


@pytest.mark.asyncio
async def test_purge_due_empty_scan_is_noop() -> None:
    store = _FakePurgeStore(due=[], outcomes={})
    summary = await UserPurgeService(store, _FixedClock()).purge_due()  # type: ignore[arg-type]
    assert (summary.scanned, summary.purged, summary.failed) == (0, 0, 0)
    assert store.purge_calls == []
