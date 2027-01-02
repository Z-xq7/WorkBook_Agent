from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import func

from app.application.auth_ports import FailureTimes, RefreshSessionSnapshot
from app.domain.accounts import AccountStatus, Role, User
from app.infrastructure.db import (
    LoginFailureRecord,
    RefreshSessionRecord,
    SecurityEventRecord,
    UserRecord,
)


def _advisory_key(identity: str) -> int:
    digest = hashlib.sha256(identity.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


class SqlAlchemyAuthStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @asynccontextmanager
    async def login_transaction(
        self, login: str, source_ip: str
    ) -> AsyncIterator[SqlAlchemyAuthStore]:
        lock_keys = sorted(
            {
                _advisory_key(f"login:{login}"),
                _advisory_key(f"source-account:{source_ip}:{login}"),
            }
        )
        async with self._session.begin():
            for key in lock_keys:
                await self._session.execute(
                    text("SELECT pg_advisory_xact_lock(:key)"), {"key": key}
                )
            yield self

    async def get_user(self, login: str) -> User | None:
        record = await self._session.scalar(select(UserRecord).where(UserRecord.login == login))
        return self._to_user(record)

    async def get_user_by_id(self, user_id: UUID) -> User | None:
        record = await self._session.get(UserRecord, user_id)
        return self._to_user(record)

    @asynccontextmanager
    async def refresh_transaction(self, token_hash: str) -> AsyncIterator[SqlAlchemyAuthStore]:
        async with self._session.begin():
            yield self

    async def get_refresh_session(self, token_hash: str) -> RefreshSessionSnapshot | None:
        record = await self._session.scalar(
            select(RefreshSessionRecord)
            .where(RefreshSessionRecord.token_hash == token_hash)
            .with_for_update()
        )
        if record is None:
            return None
        return RefreshSessionSnapshot(
            id=record.id,
            user_id=record.user_id,
            family_id=record.family_id,
            expires_at=record.expires_at,
            rotated_at=record.rotated_at,
            revoked_at=record.revoked_at,
        )

    async def rotate_session(
        self,
        *,
        old_session_id: UUID,
        new_session_id: UUID,
        family_id: UUID,
        user_id: UUID,
        token_hash: str,
        expires_at: datetime,
        rotated_at: datetime,
    ) -> None:
        self._session.add(
            RefreshSessionRecord(
                id=new_session_id,
                user_id=user_id,
                family_id=family_id,
                token_hash=token_hash,
                expires_at=expires_at,
                parent_session_id=old_session_id,
                created_at=rotated_at,
            )
        )
        await self._session.flush()
        await self._session.execute(
            update(RefreshSessionRecord)
            .where(RefreshSessionRecord.id == old_session_id)
            .values(
                rotated_at=rotated_at,
                replacement_session_id=new_session_id,
            )
        )

    async def revoke_family(self, family_id: UUID, revoked_at: datetime, reason: str) -> None:
        await self._session.execute(
            update(RefreshSessionRecord)
            .where(
                RefreshSessionRecord.family_id == family_id,
                RefreshSessionRecord.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at, revocation_reason=reason)
        )

    async def is_family_active(self, family_id: UUID, user_id: UUID, now: datetime) -> bool:
        value = await self._session.scalar(
            select(func.count())
            .select_from(RefreshSessionRecord)
            .where(
                RefreshSessionRecord.family_id == family_id,
                RefreshSessionRecord.user_id == user_id,
                RefreshSessionRecord.rotated_at.is_(None),
                RefreshSessionRecord.revoked_at.is_(None),
                RefreshSessionRecord.expires_at > now,
            )
        )
        return bool(value)

    async def is_locked(self, login: str, source_ip: str, now: datetime) -> bool:
        value = await self._session.scalar(
            select(func.count())
            .select_from(LoginFailureRecord)
            .where(
                (
                    (LoginFailureRecord.login_name == login)
                    & (LoginFailureRecord.login_locked_until > now)
                )
                | (
                    (LoginFailureRecord.login_name == login)
                    & (LoginFailureRecord.source_ip == source_ip)
                    & (LoginFailureRecord.source_ip_locked_until > now)
                )
            )
        )
        return bool(value)

    async def failure_times(self, login: str, source_ip: str, since: datetime) -> FailureTimes:
        account = list(
            await self._session.scalars(
                select(LoginFailureRecord.occurred_at)
                .where(
                    LoginFailureRecord.login_name == login,
                    LoginFailureRecord.occurred_at > since,
                )
                .order_by(LoginFailureRecord.occurred_at)
            )
        )
        source_ip_values = list(
            await self._session.scalars(
                select(LoginFailureRecord.occurred_at)
                .where(
                    LoginFailureRecord.login_name == login,
                    LoginFailureRecord.source_ip == source_ip,
                    LoginFailureRecord.occurred_at > since,
                )
                .order_by(LoginFailureRecord.occurred_at)
            )
        )
        return FailureTimes(account=account, source_ip=source_ip_values)

    async def record_failure(
        self,
        login: str,
        source_ip: str,
        now: datetime,
        login_locked_until: datetime | None,
        source_ip_locked_until: datetime | None,
    ) -> None:
        self._session.add(
            LoginFailureRecord(
                login_name=login,
                source_ip=source_ip,
                occurred_at=now,
                login_locked_until=login_locked_until,
                source_ip_locked_until=source_ip_locked_until,
            )
        )

    async def clear_pair_failures(self, login: str, source_ip: str) -> None:
        await self._session.execute(
            delete(LoginFailureRecord).where(
                LoginFailureRecord.login_name == login,
                LoginFailureRecord.source_ip == source_ip,
            )
        )

    async def create_refresh_session(
        self,
        *,
        session_id: UUID,
        user_id: UUID,
        token_hash: str,
        expires_at: datetime,
        created_at: datetime,
    ) -> None:
        self._session.add(
            RefreshSessionRecord(
                id=session_id,
                user_id=user_id,
                family_id=session_id,
                token_hash=token_hash,
                expires_at=expires_at,
                created_at=created_at,
            )
        )

    async def record_event(
        self,
        *,
        event_type: str,
        trace_id: str,
        user_id: UUID | None = None,
        login: str | None = None,
        detail: dict[str, object] | None = None,
    ) -> None:
        self._session.add(
            SecurityEventRecord(
                id=uuid4(),
                user_id=user_id,
                login_name=login,
                event_type=event_type,
                trace_id=trace_id,
                detail=detail or {},
            )
        )

    @staticmethod
    def _to_user(record: UserRecord | None) -> User | None:
        if record is None:
            return None
        return User(
            id=record.id,
            login=record.login,
            password_hash=record.password_hash,
            role=Role(record.role),
            status=AccountStatus(record.status),
        )
