"""用户设置与个人数据用例端口。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.accounts import Role
from app.domain.user_settings import (
    Gender,
    UserPreferences,
    UserProfile,
)


class EmailAlreadyInUse(Exception):
    """绑定邮箱已被其他账号占用。"""

    code = "EMAIL_ALREADY_IN_USE"
    message = "该邮箱已被其他账号绑定"


class CurrentPasswordInvalid(Exception):
    """当前密码校验失败。"""

    code = "CURRENT_PASSWORD_INVALID"
    message = "当前密码不正确"


class PasswordUnchanged(Exception):
    """新密码与当前密码相同。"""

    code = "PASSWORD_UNCHANGED"
    message = "新密码不能与当前密码相同"


class AdminDeletionForbidden(Exception):
    """管理员账号不允许自助注销。"""

    code = "ADMIN_DELETION_FORBIDDEN"
    message = "管理员账号不支持自助注销"


@dataclass(frozen=True, slots=True)
class UserSettingsSnapshot:
    login: str
    role: Role
    created_at: datetime
    nickname: str | None
    gender: Gender
    age: int | None
    email: str | None
    student_no: str | None
    preferences: UserPreferences
    deletion_requested_at: datetime | None
    deletion_scheduled_at: datetime | None


@dataclass(frozen=True, slots=True)
class PurgeSummary:
    scanned: int
    purged: int
    failed: int


class UserSettingsStore(Protocol):
    async def get_snapshot(self, user_id: UUID) -> UserSettingsSnapshot | None: ...

    async def save_profile(
        self,
        *,
        user_id: UUID,
        profile: UserProfile,
        now: datetime,
        trace_id: str,
        event_detail: dict[str, object],
    ) -> UserSettingsSnapshot: ...

    async def save_preferences(
        self,
        *,
        user_id: UUID,
        preferences: UserPreferences,
        now: datetime,
        trace_id: str,
    ) -> UserSettingsSnapshot: ...

    async def change_password(
        self,
        *,
        user_id: UUID,
        password_hash: str,
        now: datetime,
        trace_id: str,
    ) -> None: ...

    async def request_deletion(
        self,
        *,
        user_id: UUID,
        now: datetime,
        trace_id: str,
    ) -> tuple[UserSettingsSnapshot, bool]: ...

    async def cancel_deletion(
        self,
        *,
        user_id: UUID,
        now: datetime,
        trace_id: str,
    ) -> tuple[UserSettingsSnapshot, bool]: ...

    async def record_event(
        self,
        *,
        user_id: UUID | None,
        login: str | None,
        event_type: str,
        trace_id: str,
        detail: dict[str, object] | None = None,
    ) -> None: ...


class UserDataExportStore(Protocol):
    async def collect(self, user_id: UUID, now: datetime) -> dict[str, object]: ...
