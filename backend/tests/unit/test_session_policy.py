from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.domain.auth_policy import (
    RefreshSessionState,
    is_refresh_token_format,
    refresh_session_problem,
)

NOW = datetime(2026, 12, 15, 8, 0, tzinfo=UTC)


def test_refresh_token_format_accepts_only_unpadded_urlsafe_32_byte_tokens() -> None:
    assert is_refresh_token_format("a" * 43)
    assert is_refresh_token_format("A0_-" * 10 + "XYZ")
    assert not is_refresh_token_format("a" * 42)
    assert not is_refresh_token_format("a" * 44)
    assert not is_refresh_token_format("a" * 42 + "=")
    assert not is_refresh_token_format("../" + "a" * 40)


def test_refresh_state_reports_reuse_before_expiry_or_other_failures() -> None:
    state = RefreshSessionState(
        expires_at=NOW - timedelta(seconds=1),
        rotated_at=NOW - timedelta(minutes=1),
        revoked_at=None,
    )
    assert refresh_session_problem(state, user_active=True, now=NOW) == "reused"


def test_refresh_state_accepts_a_live_unrotated_session() -> None:
    state = RefreshSessionState(
        expires_at=NOW + timedelta(seconds=1),
        rotated_at=None,
        revoked_at=None,
    )
    assert refresh_session_problem(state, user_active=True, now=NOW) is None


def test_refresh_state_rejects_expired_revoked_and_inactive_sessions() -> None:
    live = RefreshSessionState(
        expires_at=NOW + timedelta(days=1),
        rotated_at=None,
        revoked_at=None,
    )
    expired = RefreshSessionState(
        expires_at=NOW,
        rotated_at=None,
        revoked_at=None,
    )
    revoked = RefreshSessionState(
        expires_at=NOW + timedelta(days=1),
        rotated_at=None,
        revoked_at=NOW,
    )
    assert refresh_session_problem(expired, user_active=True, now=NOW) == "expired"
    assert refresh_session_problem(revoked, user_active=True, now=NOW) == "revoked"
    assert refresh_session_problem(live, user_active=False, now=NOW) == "inactive"
