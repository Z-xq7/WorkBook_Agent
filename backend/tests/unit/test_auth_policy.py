from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.auth_policy import (
    ACCOUNT_RULE,
    SOURCE_ACCOUNT_RULE,
    ThrottleRule,
    lock_expiry,
)

NOW = datetime(2026, 12, 15, 8, 0, tzinfo=UTC)


def test_policy_uses_the_documented_independent_thresholds() -> None:
    assert (ACCOUNT_RULE.limit, ACCOUNT_RULE.window_seconds) == (10, 3600)
    assert (SOURCE_ACCOUNT_RULE.limit, SOURCE_ACCOUNT_RULE.window_seconds) == (5, 60)
    assert ACCOUNT_RULE.lockout_seconds == SOURCE_ACCOUNT_RULE.lockout_seconds == 900


def test_window_excludes_an_event_exactly_on_the_boundary() -> None:
    timestamps = [NOW - timedelta(seconds=60), NOW - timedelta(seconds=1)]
    assert lock_expiry(timestamps, NOW, ThrottleRule(2, 60, 900)) is None


def test_window_includes_an_event_just_inside_the_boundary() -> None:
    timestamps = [
        NOW - timedelta(seconds=59, microseconds=999_999),
        NOW - timedelta(seconds=1),
    ]
    assert lock_expiry(timestamps, NOW, ThrottleRule(2, 60, 900)) == NOW + timedelta(minutes=15)


@pytest.mark.parametrize(
    ("rule", "before"),
    [
        (ThrottleRule(5, 60, 900), timedelta(seconds=61)),
        (ThrottleRule(10, 3600, 900), timedelta(hours=1, seconds=1)),
    ],
)
def test_limit_triggers_for_the_documented_windows(
    rule: ThrottleRule,
    before: timedelta,
) -> None:
    timestamps = [NOW - before] * rule.limit
    assert lock_expiry(timestamps, NOW, rule) is None

    recent = [NOW - timedelta(seconds=1)] * (rule.limit - 1) + [NOW]
    assert lock_expiry(recent, NOW, rule) == NOW + timedelta(minutes=15)
