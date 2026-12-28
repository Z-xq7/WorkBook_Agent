"""用户设置、改密与注销申请的 SQLAlchemy 持久化。"""

from __future__ import annotations

import hashlib
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.user_settings_ports import (
    EmailAlreadyInUse,
    UserSettingsSnapshot,
)
from app.domain.accounts import Role
from app.domain.user_settings import (
    Gender,
    UserPreferences,
    UserProfile,
    UserSettingsError,
    deletion_deadline,
    resolve_preferences,
)
from app.infrastructure.db import (
    RefreshSessionRecord,
    SecurityEventRecord,
    UserRecord,
)
from app.infrastructure.user_settings_models import UserSettingsRecord


def _advisory_key(identity: str) -> int:
    digest = hashlib.sha256(identity.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def _read_preferences(
    raw: object,
    defaults: UserPreferences | None = None,
) -> UserPreferences:
    base = defaults or UserPreferences()
    if not isinstance(raw, dict):
        return base
    try:
        return resolve_preferences(raw, defaults=base)
    except UserSettingsError:
        return base


async def load_user_preferences(
    session: AsyncSession,
    user_id: UUID,
    *,
    defaults: UserPreferences | None = None,
) -> UserPreferences:
    """读取指定用户的偏好；缺少记录或数据异常时回落平台默认值。"""

    base = defaults or UserPreferences()
    raw = await session.scalar(
        select(UserSettingsRecord.preferences).where(
            UserSettingsRecord.user_id == user_id
        )
    )
    return _read_preferences(raw, base)


def _snapshot(
    user: UserRecord,
    record: UserSettingsRecord | None,
    defaults: UserPreferences | None = None,
) -> UserSettingsSnapshot:
    base = defaults or UserPreferences()
    if record is None:
        return UserSettingsSnapshot(
            login=user.login,
            role=Role(user.role),
            created_at=user.created_at,
            nickname=None,
            gender=Gender.UNSPECIFIED,
            age=None,
            email=None,
            student_no=None,
            preferences=base,
            deletion_requested_at=None,
            deletion_scheduled_at=None,
        )
    return UserSettingsSnapshot(
        login=user.login,
        role=Role(user.role),
        created_at=user.created_at,
        nickname=record.nickname,
        gender=Gender(record.gender),
        age=record.age,
        email=record.email,
        student_no=record.student_no,
        preferences=_read_preferences(record.preferences, base),
        deletion_requested_at=record.deletion_requested_at,
        deletion_scheduled_at=record.deletion_scheduled_at,
    )


def _is_email_conflict(error: IntegrityError) -> bool:
    return "uq_user_settings_email_lower" in str(getattr(error, "orig", error))


class SqlAlchemyUserSettingsStore:
    def __init__(
        self,
        session: AsyncSession,
        *,
        default_preferences: UserPreferences | None = None,
    ) -> None:
        self._session = session
        self._default_preferences = default_preferences or UserPreferences()

    async def _end_read_transaction(self) -> None:
        if self._session.in_transaction():
            await self._session.rollback()

    async def _locked_user_and_settings(
        self, user_id: UUID
    ) -> tuple[UserRecord, UserSettingsRecord | None]:
        user = await self._session.scalar(
            select(UserRecord).where(UserRecord.id == user_id).with_for_update()
        )
        if user is None:
            raise LookupError("用户不存在")
        record = await self._session.scalar(
            select(UserSettingsRecord)
            .where(UserSettingsRecord.user_id == user_id)
            .with_for_update()
        )
        return user, record

    def _new_record(self, user_id: UUID, now: datetime) -> UserSettingsRecord:
        return UserSettingsRecord(
            user_id=user_id,
            nickname=None,
            gender=Gender.UNSPECIFIED.value,
            age=None,
            email=None,
            student_no=None,
            preferences=self._default_preferences.to_dict(),
            deletion_requested_at=None,
            deletion_scheduled_at=None,
            created_at=now,
            updated_at=now,
        )

    def _add_event(
        self,
        *,
        user_id: UUID | None,
        login: str | None,
        event_type: str,
        trace_id: str,
        detail: dict[str, object] | None = None,
        now: datetime,
    ) -> None:
        self._session.add(
            SecurityEventRecord(
                id=uuid4(),
                user_id=user_id,
                login_name=login,
                event_type=event_type,
                trace_id=trace_id,
                detail=detail or {},
                created_at=now,
            )
        )

    async def get_snapshot(self, user_id: UUID) -> UserSettingsSnapshot | None:
        row = (
            await self._session.execute(
                select(UserRecord, UserSettingsRecord)
                .outerjoin(
                    UserSettingsRecord,
                    UserSettingsRecord.user_id == UserRecord.id,
                )
                .where(UserRecord.id == user_id)
            )
        ).first()
        if row is None:
            return None
        user, record = row
        return _snapshot(user, record, self._default_preferences)

    async def save_profile(
        self,
        *,
        user_id: UUID,
        profile: UserProfile,
        now: datetime,
        trace_id: str,
        event_detail: dict[str, object],
    ) -> UserSettingsSnapshot:
        await self._end_read_transaction()
        try:
            async with self._session.begin():
                user, record = await self._locked_user_and_settings(user_id)
                if profile.email is not None:
                    await self._session.execute(
                        text("SELECT pg_advisory_xact_lock(:key)"),
                        {"key": _advisory_key(f"email:{profile.email}")},
                    )
                    conflict = await self._session.scalar(
                        select(UserSettingsRecord.user_id).where(
                            func.lower(UserSettingsRecord.email) == profile.email,
                            UserSettingsRecord.user_id != user_id,
                        )
                    )
                    if conflict is not None:
                        raise EmailAlreadyInUse
                if record is None:
                    record = self._new_record(user_id, now)
                    self._session.add(record)
                record.nickname = profile.nickname
                record.gender = profile.gender.value
                record.age = profile.age
                record.email = profile.email
                record.student_no = profile.student_no
                record.updated_at = now
                await self._session.flush()
                self._add_event(
                    user_id=user_id,
                    login=user.login,
                    event_type="profile_updated",
                    trace_id=trace_id,
                    detail=event_detail,
                    now=now,
                )
                await self._session.flush()
                return _snapshot(user, record, self._default_preferences)
        except IntegrityError as error:
            if _is_email_conflict(error):
                raise EmailAlreadyInUse from error
            raise

    async def save_preferences(
        self,
        *,
        user_id: UUID,
        preferences: UserPreferences,
        now: datetime,
        trace_id: str,
    ) -> UserSettingsSnapshot:
        await self._end_read_transaction()
        async with self._session.begin():
            user, record = await self._locked_user_and_settings(user_id)
            if record is None:
                record = self._new_record(user_id, now)
                self._session.add(record)
            record.preferences = preferences.to_dict()
            record.updated_at = now
            await self._session.flush()
            self._add_event(
                user_id=user_id,
                login=user.login,
                event_type="preferences_updated",
                trace_id=trace_id,
                now=now,
            )
            await self._session.flush()
            return _snapshot(user, record, self._default_preferences)

    async def change_password(
        self,
        *,
        user_id: UUID,
        password_hash: str,
        now: datetime,
        trace_id: str,
    ) -> None:
        await self._end_read_transaction()
        async with self._session.begin():
            user, _record = await self._locked_user_and_settings(user_id)
            user.password_hash = password_hash
            user.updated_at = now
            await self._session.execute(
                update(RefreshSessionRecord)
                .where(
                    RefreshSessionRecord.user_id == user_id,
                    RefreshSessionRecord.revoked_at.is_(None),
                )
                .values(revoked_at=now, revocation_reason="password_changed")
            )
            self._add_event(
                user_id=user_id,
                login=user.login,
                event_type="password_changed",
                trace_id=trace_id,
                now=now,
            )
            await self._session.flush()

    async def _revoke_all_sessions(
        self, user_id: UUID, now: datetime, reason: str
    ) -> None:
        await self._session.execute(
            update(RefreshSessionRecord)
            .where(
                RefreshSessionRecord.user_id == user_id,
                RefreshSessionRecord.revoked_at.is_(None),
            )
            .values(revoked_at=now, revocation_reason=reason)
        )

    async def request_deletion(
        self,
        *,
        user_id: UUID,
        now: datetime,
        trace_id: str,
    ) -> tuple[UserSettingsSnapshot, bool]:
        await self._end_read_transaction()
        async with self._session.begin():
            user, record = await self._locked_user_and_settings(user_id)
            if record is None:
                record = self._new_record(user_id, now)
                self._session.add(record)
            newly_requested = record.deletion_requested_at is None
            if newly_requested:
                record.deletion_requested_at = now
                record.deletion_scheduled_at = deletion_deadline(now)
                record.updated_at = now
            await self._revoke_all_sessions(user_id, now, "account_deletion_requested")
            await self._session.flush()
            if newly_requested:
                self._add_event(
                    user_id=user_id,
                    login=user.login,
                    event_type="account_deletion_requested",
                    trace_id=trace_id,
                    now=now,
                )
                await self._session.flush()
            return _snapshot(user, record, self._default_preferences), newly_requested

    async def cancel_deletion(
        self,
        *,
        user_id: UUID,
        now: datetime,
        trace_id: str,
    ) -> tuple[UserSettingsSnapshot, bool]:
        await self._end_read_transaction()
        async with self._session.begin():
            user, record = await self._locked_user_and_settings(user_id)
            cancelled = record is not None and record.deletion_requested_at is not None
            if record is not None and cancelled:
                record.deletion_requested_at = None
                record.deletion_scheduled_at = None
                record.updated_at = now
                await self._session.flush()
                self._add_event(
                    user_id=user_id,
                    login=user.login,
                    event_type="account_deletion_cancelled",
                    trace_id=trace_id,
                    now=now,
                )
                await self._session.flush()
            return _snapshot(user, record, self._default_preferences), cancelled

    async def record_event(
        self,
        *,
        user_id: UUID | None,
        login: str | None,
        event_type: str,
        trace_id: str,
        detail: dict[str, object] | None = None,
    ) -> None:
        await self._end_read_transaction()
        async with self._session.begin():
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
