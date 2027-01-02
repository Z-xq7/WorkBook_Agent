from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True, slots=True)
class ThrottleRule:
    limit: int
    window_seconds: int
    lockout_seconds: int


ACCOUNT_RULE = ThrottleRule(limit=10, window_seconds=3600, lockout_seconds=900)
# 同一来源 IP 对同一账号的失败限制：按“来源 IP + 账号”组合计数，
# 避免共享出口（校园网 NAT、反向代理）下单个攻击者把整站账号一起锁死。
SOURCE_ACCOUNT_RULE = ThrottleRule(limit=5, window_seconds=60, lockout_seconds=900)
REFRESH_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")


@dataclass(frozen=True, slots=True)
class RefreshSessionState:
    expires_at: datetime
    rotated_at: datetime | None
    revoked_at: datetime | None


def is_refresh_token_format(raw_token: str) -> bool:
    return REFRESH_TOKEN_PATTERN.fullmatch(raw_token) is not None


def refresh_session_problem(
    state: RefreshSessionState,
    *,
    user_active: bool,
    now: datetime,
) -> str | None:
    if state.revoked_at is not None:
        return "revoked"
    if state.rotated_at is not None:
        return "reused"
    if state.expires_at <= now:
        return "expired"
    if not user_active:
        return "inactive"
    return None


def lock_expiry(
    timestamps: list[datetime],
    now: datetime,
    rule: ThrottleRule,
) -> datetime | None:
    window_start = now - timedelta(seconds=rule.window_seconds)
    recent_count = sum(window_start < timestamp <= now for timestamp in timestamps)
    if recent_count >= rule.limit:
        return now + timedelta(seconds=rule.lockout_seconds)
    return None
