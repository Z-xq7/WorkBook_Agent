from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.accounts import User


@dataclass(frozen=True, slots=True)
class AccessCredential:
    token: str
    expires_in: int


@dataclass(frozen=True, slots=True)
class RefreshCredential:
    raw_token: str
    token_hash: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class LoginResult:
    access_token: str
    expires_in: int
    refresh_token: str
    refresh_expires_at: datetime
    user: User


@dataclass(frozen=True, slots=True)
class FailureTimes:
    account: list[datetime]
    source_ip: list[datetime]


class Clock(Protocol):
    def now(self) -> datetime: ...


class AccessTokens(Protocol):
    def issue(self, user: User) -> AccessCredential: ...

    def subject(self, token: str) -> UUID: ...

    def new_refresh(self) -> RefreshCredential: ...


class LoginAttempt(Protocol):
    async def get_user(self, login: str) -> User | None: ...

    async def is_locked(self, login: str, source_ip: str, now: datetime) -> bool: ...

    async def failure_times(self, login: str, source_ip: str, since: datetime) -> FailureTimes: ...

    async def record_failure(
        self,
        login: str,
        source_ip: str,
        now: datetime,
        login_locked_until: datetime | None,
        source_ip_locked_until: datetime | None,
    ) -> None: ...

    async def clear_pair_failures(self, login: str, source_ip: str) -> None: ...

    async def create_refresh_session(
        self,
        *,
        session_id: UUID,
        user_id: UUID,
        token_hash: str,
        expires_at: datetime,
        created_at: datetime,
    ) -> None: ...

    async def record_event(
        self,
        *,
        event_type: str,
        trace_id: str,
        user_id: UUID | None = None,
        login: str | None = None,
        detail: dict[str, object] | None = None,
    ) -> None: ...


class AuthStore(Protocol):
    def login_transaction(
        self, login: str, source_ip: str
    ) -> AbstractAsyncContextManager[LoginAttempt]: ...

    async def get_user_by_id(self, user_id: UUID) -> User | None: ...


class AuthenticationFailure(Exception):
    code = "AUTH_INVALID_CREDENTIALS"
    message = "登录名或密码错误"


class AuthenticationRateLimited(Exception):
    code = "AUTH_RATE_LIMITED"
    message = "登录尝试过于频繁，请稍后再试"


class InvalidAccessToken(Exception):
    code = "AUTH_TOKEN_INVALID"
    message = "登录凭证无效"


class ExpiredAccessToken(Exception):
    code = "AUTH_TOKEN_EXPIRED"
    message = "登录已过期"


class MissingAccessToken(Exception):
    code = "AUTH_REQUIRED"
    message = "请先登录"


class ServiceNotReady(Exception):
    code = "SERVICE_NOT_READY"
    message = "服务暂时不可用"
