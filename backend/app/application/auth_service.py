from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from app.application.auth_ports import (
    AccessTokens,
    AuthenticationFailure,
    AuthenticationRateLimited,
    AuthStore,
    Clock,
    ExpiredAccessToken,
    InvalidAccessToken,
    LoginAttempt,
    LoginResult,
)
from app.core.security import PasswordHasher
from app.domain.accounts import (
    AccountStatus,
    InvalidLoginName,
    User,
    normalize_login_name,
)
from app.domain.auth_policy import (
    ACCOUNT_RULE,
    SOURCE_IP_RULE,
    lock_expiry,
)


class AuthService:
    def __init__(
        self,
        store: AuthStore,
        passwords: PasswordHasher,
        tokens: AccessTokens,
        clock: Clock,
    ) -> None:
        self._store = store
        self._passwords = passwords
        self._tokens = tokens
        self._clock = clock

    async def login(
        self,
        login: str,
        password: str,
        source_ip: str,
        trace_id: str,
    ) -> LoginResult:
        try:
            normalized = normalize_login_name(login)
        except InvalidLoginName as error:
            raise AuthenticationFailure from error
        now = self._clock.now()
        result: LoginResult | None = None
        failure: Exception | None = None

        async with self._store.login_transaction(normalized, source_ip) as attempt:
            if await attempt.is_locked(normalized, source_ip, now):
                failure = AuthenticationRateLimited()
            else:
                user = await attempt.get_user(normalized)
                encoded_hash = user.password_hash if user is not None else None
                valid_password = await self._verify_password(encoded_hash, password)
                credentials_valid = (
                    user is not None and user.status is AccountStatus.ACTIVE and valid_password
                )
                if not credentials_valid:
                    await self._record_failure(
                        attempt,
                        normalized,
                        source_ip,
                        now,
                        trace_id,
                        user,
                    )
                    failure = AuthenticationFailure()
                else:
                    assert user is not None
                    refresh = self._tokens.new_refresh()
                    session_id = uuid4()
                    await attempt.clear_pair_failures(normalized, source_ip)
                    await attempt.create_refresh_session(
                        session_id=session_id,
                        user_id=user.id,
                        token_hash=refresh.token_hash,
                        expires_at=refresh.expires_at,
                        created_at=now,
                    )
                    await attempt.record_event(
                        event_type="login_succeeded",
                        trace_id=trace_id,
                        user_id=user.id,
                        login=normalized,
                    )
                    access = self._tokens.issue(user)
                    result = LoginResult(
                        access_token=access.token,
                        expires_in=access.expires_in,
                        refresh_token=refresh.raw_token,
                        refresh_expires_at=refresh.expires_at,
                        user=user,
                    )

        if failure is not None:
            raise failure
        assert result is not None
        return result

    async def _verify_password(
        self,
        encoded_hash: str | None,
        password: str,
    ) -> bool:
        if encoded_hash is None:
            return await asyncio.to_thread(self._passwords.verify_unknown, password)
        return await asyncio.to_thread(self._passwords.verify, encoded_hash, password)

    async def _record_failure(
        self,
        attempt: LoginAttempt,
        login: str,
        source_ip: str,
        now: datetime,
        trace_id: str,
        user: User | None,
    ) -> None:
        since = now - timedelta(seconds=ACCOUNT_RULE.window_seconds)
        times = await attempt.failure_times(login, source_ip, since)
        login_locked_until = lock_expiry([*times.account, now], now, ACCOUNT_RULE)
        source_ip_locked_until = lock_expiry([*times.source_ip, now], now, SOURCE_IP_RULE)
        await attempt.record_failure(
            login,
            source_ip,
            now,
            login_locked_until,
            source_ip_locked_until,
        )
        await attempt.record_event(
            event_type="login_failed",
            trace_id=trace_id,
            user_id=user.id if user is not None else None,
            login=login,
            detail={
                "credentials_matched": False,
                "account_locked": login_locked_until is not None,
                "source_ip_locked": source_ip_locked_until is not None,
            },
        )

    async def current_user(self, access_token: str) -> User:
        try:
            user_id: UUID = self._tokens.subject(access_token)
        except ExpiredAccessToken:
            raise
        except InvalidAccessToken:
            raise
        user = await self._store.get_user_by_id(user_id)
        if user is None or user.status is not AccountStatus.ACTIVE:
            raise InvalidAccessToken
        return user
