from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import jwt
import pytest
from sqlalchemy import text

from app.application.accounts import AccountService, CreateAccount
from app.application.auth_ports import (
    AuthenticationFailure,
    AuthenticationRateLimited,
)
from app.application.auth_service import AuthService
from app.core.config import Settings
from app.core.security import PasswordHasher
from app.domain.accounts import Role
from app.infrastructure.auth_store import SqlAlchemyAuthStore
from app.infrastructure.db import SqlAlchemyAccountStore
from app.infrastructure.token_issuer import JwtAccessTokens
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
STUDENT_PASSWORD = "student integration password"
ADMIN_PASSWORD = "administrator integration password"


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
async def auth_client(
    empty_test_database: None,
    test_database_url: str,
):
    migrate(test_database_url)
    settings = Settings.load().model_copy(update={"database_url": test_database_url})
    clock = MutableClock()
    app = create_app(settings, clock=clock)
    async with app.state.session_factory() as session:
        service = AccountService(SqlAlchemyAccountStore(session), PasswordHasher())
        await service.create_account(
            CreateAccount("student@example.com", Role.STUDENT, STUDENT_PASSWORD)
        )
        await service.create_account(CreateAccount("admin@example.com", Role.ADMIN, ADMIN_PASSWORD))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, app, clock
    await app.state.engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("login", "password", "role"),
    [
        ("student@example.com", STUDENT_PASSWORD, "student"),
        ("admin@example.com", ADMIN_PASSWORD, "admin"),
    ],
)
async def test_login_and_current_user(auth_client, login: str, password: str, role: str) -> None:
    client, _, _ = auth_client
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": password},
        headers={"X-Trace-ID": "login-trace-123456"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 1800
    assert body["user"]["login"] == login
    assert body["user"]["role"] == role
    assert "refresh_token" not in body
    assert response.headers["x-trace-id"] == "login-trace-123456"
    assert response.headers["set-cookie"].startswith("refresh_token=")
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "SameSite=lax" in response.headers["set-cookie"]

    me = await client.get(
        "/api/v1/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json() == body["user"]


@pytest.mark.asyncio
async def test_wrong_unknown_and_disabled_credentials_are_indistinguishable(
    auth_client,
) -> None:
    client, app, _ = auth_client
    async with app.state.session_factory() as session:
        await session.execute(
            text("UPDATE users SET status = 'disabled' WHERE login = 'admin@example.com'")
        )
        await session.commit()

    responses = [
        await client.post(
            "/api/v1/auth/login",
            json={"login": "student@example.com", "password": "wrong password value"},
        ),
        await client.post(
            "/api/v1/auth/login",
            json={
                "login": "missing@example.com",
                "password": "wrong password value",
            },
        ),
        await client.post(
            "/api/v1/auth/login",
            json={"login": "admin@example.com", "password": ADMIN_PASSWORD},
        ),
    ]
    public_bodies = []
    for response in responses:
        assert response.status_code == 401
        body = response.json()
        assert body["code"] == "AUTH_INVALID_CREDENTIALS"
        body.pop("trace_id")
        public_bodies.append(body)
    assert public_bodies[0] == public_bodies[1] == public_bodies[2]


@pytest.mark.asyncio
async def test_malformed_and_oversized_login_inputs_are_rejected_before_auth(
    auth_client,
) -> None:
    client, _, _ = auth_client
    malformed = await client.post(
        "/api/v1/auth/login",
        content="{not-json",
        headers={"content-type": "application/json"},
    )
    oversized = await client.post(
        "/api/v1/auth/login",
        json={"login": "a" * 255, "password": "x" * 257},
    )
    huge_body = await client.post(
        "/api/v1/auth/login",
        content="x" * 20_000,
        headers={"content-type": "application/json"},
    )

    assert malformed.status_code == 422
    assert malformed.json()["code"] == "VALIDATION_ERROR"
    assert "not-json" not in malformed.text
    assert oversized.status_code == 422
    assert oversized.json()["code"] == "VALIDATION_ERROR"
    assert huge_body.status_code == 413
    assert huge_body.json()["code"] == "REQUEST_TOO_LARGE"


@pytest.mark.asyncio
async def test_chunked_login_body_cannot_bypass_the_size_limit(auth_client) -> None:
    client, _, _ = auth_client

    async def chunks():
        for _ in range(25):
            yield b"x" * 1024

    response = await client.post(
        "/api/v1/auth/login",
        content=chunks(),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["code"] == "REQUEST_TOO_LARGE"


@pytest.mark.asyncio
async def test_access_tokens_require_valid_claims_and_an_active_existing_user(
    auth_client,
) -> None:
    client, app, clock = auth_client
    login = await client.post(
        "/api/v1/auth/login",
        json={"login": "student@example.com", "password": STUDENT_PASSWORD},
    )
    access_token = login.json()["access_token"]
    user_id = login.json()["user"]["id"]
    settings: Settings = app.state.settings

    missing = await client.get("/api/v1/me")
    invalid = await client.get(
        "/api/v1/me", headers={"Authorization": "Bearer definitely-not-a-jwt"}
    )
    wrong_audience = jwt.encode(
        {
            "iss": "workbook-agent",
            "aud": "another-api",
            "token_type": "access",
            "sub": user_id,
            "iat": int(clock.now().timestamp()),
            "exp": int((clock.now() + timedelta(minutes=30)).timestamp()),
            "jti": str(uuid4()),
            "fam": str(uuid4()),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    expired = jwt.encode(
        {
            "iss": "workbook-agent",
            "aud": "workbook-agent-api",
            "token_type": "access",
            "sub": user_id,
            "iat": int((clock.now() - timedelta(minutes=31)).timestamp()),
            "exp": int((clock.now() - timedelta(minutes=1)).timestamp()),
            "jti": str(uuid4()),
            "fam": str(uuid4()),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )

    expired_response = await client.get(
        "/api/v1/me", headers={"Authorization": f"Bearer {expired}"}
    )
    wrong_response = await client.get(
        "/api/v1/me", headers={"Authorization": f"Bearer {wrong_audience}"}
    )
    assert missing.status_code == 401
    assert missing.json()["code"] == "AUTH_REQUIRED"
    assert invalid.status_code == 401
    assert invalid.json()["code"] == "AUTH_TOKEN_INVALID"
    assert expired_response.status_code == 401
    assert expired_response.json()["code"] == "AUTH_TOKEN_EXPIRED"
    assert wrong_response.status_code == 401
    assert wrong_response.json()["code"] == "AUTH_TOKEN_INVALID"

    async with app.state.session_factory() as session:
        await session.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})
        await session.commit()
    deleted = await client.get("/api/v1/me", headers={"Authorization": f"Bearer {access_token}"})
    assert deleted.status_code == 401
    assert deleted.json()["code"] == "AUTH_TOKEN_INVALID"


@pytest.mark.asyncio
async def test_five_ip_failures_lock_the_source_until_time_advances(auth_client) -> None:
    client, _, clock = auth_client
    for _ in range(5):
        failed = await client.post(
            "/api/v1/auth/login",
            json={"login": "student@example.com", "password": "wrong password value"},
        )
        assert failed.status_code == 401

    locked = await client.post(
        "/api/v1/auth/login",
        json={"login": "student@example.com", "password": STUDENT_PASSWORD},
    )
    assert locked.status_code == 429
    assert locked.json()["code"] == "AUTH_RATE_LIMITED"

    clock.value = clock.now() + timedelta(minutes=15, seconds=1)
    allowed = await client.post(
        "/api/v1/auth/login",
        json={"login": "student@example.com", "password": STUDENT_PASSWORD},
    )
    assert allowed.status_code == 200


@pytest.mark.asyncio
async def test_ip_pair_failures_do_not_lock_another_account_from_the_same_source(
    auth_client,
) -> None:
    client, _, _ = auth_client
    for _ in range(5):
        failed = await client.post(
            "/api/v1/auth/login",
            json={"login": "student@example.com", "password": "wrong password value"},
        )
        assert failed.status_code == 401

    student_locked = await client.post(
        "/api/v1/auth/login",
        json={"login": "student@example.com", "password": STUDENT_PASSWORD},
    )
    assert student_locked.status_code == 429

    admin_allowed = await client.post(
        "/api/v1/auth/login",
        json={"login": "admin@example.com", "password": ADMIN_PASSWORD},
    )
    assert admin_allowed.status_code == 200


@pytest.mark.asyncio
async def test_concurrent_failures_cannot_bypass_the_ip_limit(auth_client) -> None:
    client, _, _ = auth_client
    responses = await asyncio.gather(
        *[
            client.post(
                "/api/v1/auth/login",
                json={"login": "student@example.com", "password": "wrong password value"},
            )
            for _ in range(8)
        ]
    )
    statuses = [response.status_code for response in responses]
    assert statuses.count(401) == 5
    assert statuses.count(429) == 3


@pytest.mark.asyncio
async def test_ten_account_failures_lock_it_across_different_source_ips(
    auth_client,
) -> None:
    _, app, clock = auth_client
    settings: Settings = app.state.settings

    async def attempt(source_ip: str, password: str):
        async with app.state.session_factory() as session:
            service = AuthService(
                store=SqlAlchemyAuthStore(session),
                passwords=PasswordHasher(),
                tokens=JwtAccessTokens(settings, clock),
                clock=clock,
            )
            return await service.login(
                "student@example.com",
                password,
                source_ip,
                "account-lock-test",
            )

    for index in range(10):
        with pytest.raises(AuthenticationFailure):
            await attempt(f"10.0.0.{index + 1}", "wrong password value")

    with pytest.raises(AuthenticationRateLimited):
        await attempt("10.0.0.11", STUDENT_PASSWORD)


@pytest.mark.asyncio
async def test_successful_login_clears_only_the_matching_login_and_source_pair(
    auth_client,
) -> None:
    client, _, _ = auth_client
    for _ in range(4):
        response = await client.post(
            "/api/v1/auth/login",
            json={"login": "student@example.com", "password": "wrong password value"},
        )
        assert response.status_code == 401
    assert (
        await client.post(
            "/api/v1/auth/login",
            json={"login": "student@example.com", "password": STUDENT_PASSWORD},
        )
    ).status_code == 200

    for _ in range(3):
        response = await client.post(
            "/api/v1/auth/login",
            json={"login": "student@example.com", "password": "wrong password value"},
        )
        assert response.status_code == 401
    allowed = await client.post(
        "/api/v1/auth/login",
        json={"login": "student@example.com", "password": STUDENT_PASSWORD},
    )
    assert allowed.status_code == 200


@pytest.mark.asyncio
async def test_ready_and_live_health_distinguish_database_availability(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={"database_url": test_database_url.rsplit(":", 1)[0] + ":1/workbook_agent_test"}
    )
    app = create_app(settings, clock=MutableClock())
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            live = await client.get("/healthz")
            ready = await client.get("/readyz")
        assert live.status_code == 200
        assert live.json() == {"status": "ok"}
        assert ready.status_code == 503
        assert ready.json()["code"] == "SERVICE_NOT_READY"
        assert settings.database_url not in ready.text
    finally:
        await app.state.engine.dispose()
