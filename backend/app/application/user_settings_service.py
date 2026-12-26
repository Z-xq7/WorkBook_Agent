"""用户设置、改密、导出与注销用例。"""

from __future__ import annotations

import asyncio
import json
from uuid import UUID

from app.application.auth_ports import Clock
from app.application.user_settings_ports import (
    AdminDeletionForbidden,
    CurrentPasswordInvalid,
    PasswordUnchanged,
    UserDataExportStore,
    UserSettingsSnapshot,
    UserSettingsStore,
)
from app.core.beijing_time import BEIJING
from app.core.security import PasswordHasher
from app.domain.accounts import InvalidPassword, Role, User
from app.domain.user_settings import (
    UserPreferences,
    display_name,
    validate_new_password,
    validate_preferences,
    validate_profile,
)


def settings_view(snapshot: UserSettingsSnapshot) -> dict[str, object]:
    deletion: dict[str, object] | None = None
    if snapshot.deletion_requested_at is not None and snapshot.deletion_scheduled_at is not None:
        deletion = {
            "requested_at": snapshot.deletion_requested_at.isoformat(),
            "scheduled_at": snapshot.deletion_scheduled_at.isoformat(),
        }
    return {
        "account": {"login": snapshot.login, "role": snapshot.role.value},
        "profile": {
            "nickname": snapshot.nickname,
            "display_name": display_name(snapshot.nickname, snapshot.login),
            "gender": snapshot.gender.value,
            "age": snapshot.age,
            "email": snapshot.email,
            "student_no": snapshot.student_no,
        },
        "preferences": snapshot.preferences.to_dict(),
        "deletion": deletion,
    }


class UserSettingsService:
    def __init__(
        self,
        store: UserSettingsStore,
        export_store: UserDataExportStore,
        passwords: PasswordHasher,
        clock: Clock,
    ) -> None:
        self._store = store
        self._export_store = export_store
        self._passwords = passwords
        self._clock = clock

    async def _snapshot(self, user_id: UUID) -> UserSettingsSnapshot:
        snapshot = await self._store.get_snapshot(user_id)
        if snapshot is None:
            raise LookupError("用户不存在")
        return snapshot

    async def get_settings(self, user: User) -> dict[str, object]:
        return settings_view(await self._snapshot(user.id))

    async def update_profile(
        self,
        user: User,
        *,
        nickname: str | None,
        gender: str,
        age: int | None,
        email: str | None,
        student_no: str | None,
        trace_id: str,
    ) -> dict[str, object]:
        profile = validate_profile(
            nickname=nickname,
            gender=gender,
            age=age,
            email=email,
            student_no=student_no,
        )
        before = await self._snapshot(user.id)
        changed: list[str] = []
        if before.nickname != profile.nickname:
            changed.append("nickname")
        if before.gender is not profile.gender:
            changed.append("gender")
        if before.age != profile.age:
            changed.append("age")
        if before.email != profile.email:
            changed.append("email")
        if before.student_no != profile.student_no:
            changed.append("student_no")
        snapshot = await self._store.save_profile(
            user_id=user.id,
            profile=profile,
            now=self._clock.now(),
            trace_id=trace_id,
            event_detail={
                "changed_fields": changed,
                "email_bound": profile.email is not None,
            },
        )
        return settings_view(snapshot)

    async def update_preferences(
        self,
        user: User,
        raw: dict[str, object],
        trace_id: str,
    ) -> dict[str, object]:
        preferences: UserPreferences = validate_preferences(raw)
        snapshot = await self._store.save_preferences(
            user_id=user.id,
            preferences=preferences,
            now=self._clock.now(),
            trace_id=trace_id,
        )
        return settings_view(snapshot)

    async def _verify_current_password(self, user: User, password: str) -> bool:
        return await asyncio.to_thread(self._passwords.verify, user.password_hash, password)

    async def change_password(
        self,
        user: User,
        *,
        current_password: str,
        new_password: str,
        trace_id: str,
    ) -> None:
        validate_new_password(new_password)
        if new_password == current_password:
            raise PasswordUnchanged
        if not await self._verify_current_password(user, current_password):
            await self._store.record_event(
                user_id=user.id,
                login=user.login,
                event_type="password_change_failed",
                trace_id=trace_id,
            )
            raise CurrentPasswordInvalid
        try:
            password_hash = await asyncio.to_thread(self._passwords.hash, new_password)
        except InvalidPassword as error:
            raise InvalidPassword("密码格式无效") from error
        await self._store.change_password(
            user_id=user.id,
            password_hash=password_hash,
            now=self._clock.now(),
            trace_id=trace_id,
        )

    async def export_data(self, user: User, trace_id: str) -> tuple[str, bytes]:
        snapshot = await self._snapshot(user.id)
        now = self._clock.now()
        data = await self._export_store.collect(user.id, now)
        payload: dict[str, object] = {
            "exported_at": now.isoformat(),
            "account": {
                "login": snapshot.login,
                "role": snapshot.role.value,
                "created_at": snapshot.created_at.isoformat(),
            },
            "profile": {
                "nickname": snapshot.nickname,
                "display_name": display_name(snapshot.nickname, snapshot.login),
                "gender": snapshot.gender.value,
                "age": snapshot.age,
                "email": snapshot.email,
                "student_no": snapshot.student_no,
            },
            "preferences": snapshot.preferences.to_dict(),
            "deletion": (
                {
                    "requested_at": snapshot.deletion_requested_at.isoformat(),
                    "scheduled_at": snapshot.deletion_scheduled_at.isoformat(),
                }
                if snapshot.deletion_requested_at is not None
                and snapshot.deletion_scheduled_at is not None
                else None
            ),
            **data,
        }
        await self._store.record_event(
            user_id=user.id,
            login=user.login,
            event_type="data_exported",
            trace_id=trace_id,
        )
        content = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        date_label = now.astimezone(BEIJING).strftime("%Y%m%d")
        return f"workbook-data-{date_label}.json", content

    async def request_deletion(
        self,
        user: User,
        *,
        password: str,
        trace_id: str,
    ) -> dict[str, object]:
        if user.role is Role.ADMIN:
            raise AdminDeletionForbidden
        if not await self._verify_current_password(user, password):
            await self._store.record_event(
                user_id=user.id,
                login=user.login,
                event_type="account_deletion_request_failed",
                trace_id=trace_id,
            )
            raise CurrentPasswordInvalid
        snapshot, _newly = await self._store.request_deletion(
            user_id=user.id,
            now=self._clock.now(),
            trace_id=trace_id,
        )
        return settings_view(snapshot)

    async def cancel_deletion(self, user: User, trace_id: str) -> dict[str, object]:
        snapshot, _cancelled = await self._store.cancel_deletion(
            user_id=user.id,
            now=self._clock.now(),
            trace_id=trace_id,
        )
        return settings_view(snapshot)
