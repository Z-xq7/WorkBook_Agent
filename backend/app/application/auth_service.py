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
    RefreshCredential,
    RefreshInvalid,
    RefreshSessionSnapshot,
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
    RefreshSessionState,
    is_refresh_token_format,
    lock_expiry,
    refresh_session_problem,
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
                    access = self._tokens.issue(user, session_id)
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
            identity = self._tokens.subject(access_token)
        except ExpiredAccessToken:
            raise
        except InvalidAccessToken:
            raise
        user = await self._store.get_user_by_id(identity.user_id)
        if user is None or user.status is not AccountStatus.ACTIVE:
            raise InvalidAccessToken
        if not await self._store.is_family_active(
            identity.family_id, identity.user_id, self._clock.now()
        ):
            raise InvalidAccessToken
        return user

    async def refresh(self, raw_token: str | None, trace_id: str) -> LoginResult:
        if raw_token is None or not is_refresh_token_format(raw_token):
            raise RefreshInvalid
        token_hash = self._tokens.refresh_hash(raw_token)
        now = self._clock.now()
        issued: tuple[User, UUID, RefreshCredential] | None = None
        invalid_reason: str | None = None

        async with self._store.refresh_transaction(token_hash) as transaction:
            snapshot = await transaction.get_refresh_session(token_hash)
            if snapshot is None:
                invalid_reason = "unknown"
                await transaction.record_event(
                    event_type="refresh_invalid",
                    trace_id=trace_id,
                    detail={"reason": invalid_reason},
                )
            else:
                user = await transaction.get_user_by_id(snapshot.user_id)
                problem = self._session_problem(
                    snapshot,
                    user_active=user is not None and user.status is AccountStatus.ACTIVE,
                    now=now,
                )
                if problem is not None:
                    invalid_reason = problem
                    event_type = (
                        "refresh_reuse_detected" if problem == "reused" else "refresh_invalid"
                    )
                    if problem in {"reused", "inactive", "expired"}:
                        await transaction.revoke_family(snapshot.family_id, now, problem)
                    await transaction.record_event(
                        event_type=event_type,
                        trace_id=trace_id,
                        user_id=snapshot.user_id,
                        detail={"reason": problem},
                    )
                elif user is not None:
                    replacement = self._tokens.new_refresh()
                    new_session_id = uuid4()
                    await transaction.rotate_session(
                        old_session_id=snapshot.id,
                        new_session_id=new_session_id,
                        family_id=snapshot.family_id,
                        user_id=snapshot.user_id,
                        token_hash=replacement.token_hash,
                        expires_at=replacement.expires_at,
                        rotated_at=now,
                    )
                    await transaction.record_event(
                        event_type="refresh_succeeded",
                        trace_id=trace_id,
                        user_id=snapshot.user_id,
                    )
                    issued = (user, snapshot.family_id, replacement)

        if invalid_reason is not None:
            raise RefreshInvalid
        assert issued is not None
        user, family_id, replacement = issued
        access = self._tokens.issue(user, family_id)
        return LoginResult(
            access_token=access.token,
            expires_in=access.expires_in,
            refresh_token=replacement.raw_token,
            refresh_expires_at=replacement.expires_at,
            user=user,
        )

    async def logout(self, raw_token: str | None, trace_id: str) -> None:
        if raw_token is None or not is_refresh_token_format(raw_token):
            return
        token_hash = self._tokens.refresh_hash(raw_token)
        async with self._store.refresh_transaction(token_hash) as transaction:
            snapshot = await transaction.get_refresh_session(token_hash)
            if snapshot is None:
                return
            await transaction.revoke_family(snapshot.family_id, self._clock.now(), "logout")
            await transaction.record_event(
                event_type="logout",
                trace_id=trace_id,
                user_id=snapshot.user_id,
            )

    @staticmethod
    def _session_problem(
        snapshot: RefreshSessionSnapshot,
        *,
        user_active: bool,
        now: datetime,
    ) -> str | None:
        return refresh_session_problem(
            RefreshSessionState(
                expires_at=snapshot.expires_at,
                rotated_at=snapshot.rotated_at,
                revoked_at=snapshot.revoked_at,
            ),
            user_active=user_active,
            now=now,
        )
