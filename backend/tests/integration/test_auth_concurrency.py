from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from app.application.accounts import AccountService, CreateAccount
from app.core.config import Settings
from app.core.security import PasswordHasher
from app.domain.accounts import Role
from app.infrastructure.db import SqlAlchemyAccountStore
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "concurrent refresh integration password"


@dataclass
class MutableClock:
    value: datetime = datetime(2026, 12, 15, 8, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self.value


async def migrate(test_database_url: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = test_database_url
    result = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.asyncio
@pytest.mark.parametrize("round_number", range(5))
async def test_parallel_refresh_has_one_winner_and_revokes_the_whole_family(
    empty_test_database: None,
    test_database_url: str,
    round_number: int,
) -> None:
    await migrate(test_database_url)
    settings = Settings.load().model_copy(update={"database_url": test_database_url})
    app = create_app(settings, clock=MutableClock())
    async with app.state.session_factory() as session:
        service = AccountService(SqlAlchemyAccountStore(session), PasswordHasher())
        await service.create_account(
            CreateAccount(
                f"student{round_number}@example.com",
                Role.STUDENT,
                PASSWORD,
            )
        )
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            login = await client.post(
                "/api/v1/auth/login",
                json={
                    "login": f"student{round_number}@example.com",
                    "password": PASSWORD,
                },
            )
            assert login.status_code == 200
            cookie = login.cookies["refresh_token"]
            client.cookies.clear()
            responses = await asyncio.gather(
                client.post(
                    "/api/v1/auth/refresh",
                    headers={"Cookie": f"refresh_token={cookie}"},
                ),
                client.post(
                    "/api/v1/auth/refresh",
                    headers={"Cookie": f"refresh_token={cookie}"},
                ),
            )
            assert sorted(response.status_code for response in responses) == [200, 401]
            winner = next(response for response in responses if response.status_code == 200)
            winner_cookie = winner.cookies["refresh_token"]
            winner_access = winner.json()["access_token"]

            next_refresh = await client.post(
                "/api/v1/auth/refresh",
                headers={"Cookie": f"refresh_token={winner_cookie}"},
            )
            me = await client.get(
                "/api/v1/me",
                headers={"Authorization": f"Bearer {winner_access}"},
            )
            assert next_refresh.status_code == 401
            assert me.status_code == 401
    finally:
        await app.state.engine.dispose()
