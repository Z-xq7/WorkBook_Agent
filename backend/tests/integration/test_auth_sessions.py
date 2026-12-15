from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import httpx
import pytest
from sqlalchemy import text

from app.application.accounts import AccountService, CreateAccount
from app.core.config import Settings
from app.core.security import PasswordHasher
from app.domain.accounts import Role
from app.infrastructure.db import SqlAlchemyAccountStore
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "student refresh integration password"


@dataclass
class MutableClock:
    value: datetime = datetime(2026, 12, 15, 8, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self.value


def migrate(test_database_url: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = test_database_url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@pytest.fixture
async def session_client(
    empty_test_database: None,
    test_database_url: str,
):
    migrate(test_database_url)
    settings = Settings.load().model_copy(update={"database_url": test_database_url})
    clock = MutableClock()
    app = create_app(settings, clock=clock)
    async with app.state.session_factory() as session:
        service = AccountService(SqlAlchemyAccountStore(session), PasswordHasher())
        await service.create_account(CreateAccount("student@example.com", Role.STUDENT, PASSWORD))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, app, clock, settings
    await app.state.engine.dispose()


async def login(client: httpx.AsyncClient) -> httpx.Response:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": "student@example.com", "password": PASSWORD},
    )
    assert response.status_code == 200
    return response


async def refresh_with(client: httpx.AsyncClient, cookie: str) -> httpx.Response:
    client.cookies.clear()
    return await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={cookie}"},
    )


@pytest.mark.asyncio
async def test_refresh_rotates_and_replay_revokes_the_family(
    session_client,
    test_database_url: str,
) -> None:
    client, _, _, _ = session_client
    first = await login(client)
    old_cookie = first.cookies["refresh_token"]

    rotated = await refresh_with(client, old_cookie)
    assert rotated.status_code == 200
    new_cookie = rotated.cookies["refresh_token"]
    assert new_cookie != old_cookie
    assert "refresh_token" not in rotated.json()
    assert "HttpOnly" in rotated.headers["set-cookie"]
    assert "SameSite=lax" in rotated.headers["set-cookie"]
    assert "Path=/api/v1/auth" in rotated.headers["set-cookie"]
    assert "Max-Age=604800" in rotated.headers["set-cookie"]

    connection = await asyncpg.connect(
        test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        sessions = await connection.fetch(
            """
            SELECT token_hash, rotated_at, parent_session_id
            FROM refresh_sessions
            ORDER BY parent_session_id NULLS FIRST
            """
        )
        assert len(sessions) == 2
        assert len({row["token_hash"] for row in sessions}) == 2
        assert all(len(row["token_hash"]) == 64 for row in sessions)
        assert old_cookie not in {row["token_hash"] for row in sessions}
        assert sessions[0]["rotated_at"] is not None
        assert sessions[0]["parent_session_id"] is None
        assert sessions[1]["parent_session_id"] is not None
    finally:
        await connection.close()

    replay = await refresh_with(client, old_cookie)
    assert replay.status_code == 401
    assert replay.json()["code"] == "AUTH_REFRESH_INVALID"
    after_reuse = await refresh_with(client, new_cookie)
    assert after_reuse.status_code == 401

    connection = await asyncpg.connect(
        test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        revoked = await connection.fetchval(
            "SELECT count(*) FROM refresh_sessions WHERE revoked_at IS NOT NULL"
        )
        events = await connection.fetch(
            "SELECT event_type, detail::text AS detail FROM security_events"
        )
        assert revoked == 2
        assert any(row["event_type"] == "refresh_reuse_detected" for row in events)
        serialized_events = " ".join(row["detail"] for row in events)
        assert old_cookie not in serialized_events
        assert new_cookie not in serialized_events
    finally:
        await connection.close()


@pytest.mark.asyncio
async def test_invalid_refresh_forms_have_identical_public_errors(session_client) -> None:
    client, app, clock, _ = session_client
    first = await login(client)
    valid = first.cookies["refresh_token"]

    unknown = await refresh_with(client, "x" * 43)
    malformed = await refresh_with(client, "not-a-token")
    duplicate = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={valid}; refresh_token={'y' * 43}"},
    )
    clock.value = clock.now() + timedelta(days=7, seconds=1)
    expired = await refresh_with(client, valid)

    normalized = []
    for response in (unknown, malformed, duplicate, expired):
        assert response.status_code == 401
        body = response.json()
        assert body["code"] == "AUTH_REFRESH_INVALID"
        body.pop("trace_id")
        normalized.append(body)
    assert all(body == normalized[0] for body in normalized)


@pytest.mark.asyncio
async def test_random_refresh_tokens_cannot_write_unbounded_security_events(
    session_client,
) -> None:
    client, app, _, _ = session_client
    for _ in range(20):
        response = await refresh_with(client, "z" * 43)
        assert response.status_code == 401

    async with app.state.session_factory() as session:
        event_count = await session.scalar(
            text("SELECT count(*) FROM security_events WHERE event_type = 'refresh_invalid'")
        )
    assert event_count == 0


@pytest.mark.asyncio
async def test_disabled_account_cannot_refresh(session_client) -> None:
    client, app, _, _ = session_client
    first = await login(client)
    async with app.state.session_factory() as session:
        await session.execute(
            text("UPDATE users SET status = 'disabled' WHERE login = 'student@example.com'")
        )
        await session.commit()

    response = await refresh_with(client, first.cookies["refresh_token"])
    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_REFRESH_INVALID"


@pytest.mark.asyncio
async def test_multiple_rotations_keep_one_family_and_replay_revokes_the_latest(
    session_client,
) -> None:
    client, app, _, _ = session_client
    initial = await login(client)
    first = await refresh_with(client, initial.cookies["refresh_token"])
    first_cookie = first.cookies["refresh_token"]
    second = await refresh_with(client, first_cookie)
    second_cookie = second.cookies["refresh_token"]
    assert first.status_code == second.status_code == 200
    assert len({initial.cookies["refresh_token"], first_cookie, second_cookie}) == 3

    replay = await refresh_with(client, first_cookie)
    assert replay.status_code == 401
    assert (await refresh_with(client, second_cookie)).status_code == 401
    me = await client.get(
        "/api/v1/me",
        headers={"Authorization": f"Bearer {second.json()['access_token']}"},
    )
    assert me.status_code == 401

    async with app.state.session_factory() as session:
        rows = (
            await session.execute(
                text(
                    """
                    SELECT family_id, count(*) AS session_count
                    FROM refresh_sessions
                    GROUP BY family_id
                    """
                )
            )
        ).all()
        assert len(rows) == 1
        assert rows[0].session_count == 3


@pytest.mark.asyncio
async def test_logout_is_idempotent_and_revokes_both_refresh_and_access(
    session_client,
) -> None:
    client, _, _, _ = session_client
    first = await login(client)
    old_cookie = first.cookies["refresh_token"]
    access_token = first.json()["access_token"]
    rotated = await refresh_with(client, old_cookie)
    new_cookie = rotated.cookies["refresh_token"]

    client.cookies.clear()
    logged_out = await client.post(
        "/api/v1/auth/logout",
        headers={"Cookie": f"refresh_token={old_cookie}"},
    )
    assert logged_out.status_code == 204
    assert "Max-Age=0" in logged_out.headers["set-cookie"]
    assert "Path=/api/v1/auth" in logged_out.headers["set-cookie"]

    repeated = await client.post(
        "/api/v1/auth/logout",
        headers={"Cookie": f"refresh_token={old_cookie}"},
    )
    no_cookie = await client.post("/api/v1/auth/logout")
    assert repeated.status_code == 204
    assert no_cookie.status_code == 204
    assert (await refresh_with(client, new_cookie)).status_code == 401
    me = await client.get(
        "/api/v1/me",
        headers={"Authorization": f"Bearer {rotated.json()['access_token']}"},
    )
    assert me.status_code == 401
    assert access_token


@pytest.mark.asyncio
async def test_production_cookie_has_the_secure_attribute(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={"database_url": test_database_url, "cookie_secure": True}
    )
    clock = MutableClock()
    app = create_app(settings, clock=clock)
    async with app.state.session_factory() as session:
        service = AccountService(SqlAlchemyAccountStore(session), PasswordHasher())
        await service.create_account(CreateAccount("student@example.com", Role.STUDENT, PASSWORD))
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="https://testserver") as client:
            response = await login(client)
        cookie = response.headers["set-cookie"]
        assert "Secure" in cookie
        assert "HttpOnly" in cookie
        assert "SameSite=lax" in cookie
    finally:
        await app.state.engine.dispose()
