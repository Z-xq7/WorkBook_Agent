from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True, slots=True)
class ThrottleRule:
    limit: int
    window_seconds: int
    lockout_seconds: int


ACCOUNT_RULE = ThrottleRule(limit=10, window_seconds=3600, lockout_seconds=900)
SOURCE_IP_RULE = ThrottleRule(limit=5, window_seconds=60, lockout_seconds=900)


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
