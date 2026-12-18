from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import asyncpg
import httpx
import pytest

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent
PASSWORD = "full journey integration password 2026"


@pytest.fixture
def empty_journey_database(test_database_url: str) -> None:
    async def reset() -> None:
        connection = await asyncpg.connect(
            test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
        )
        try:
            tables = [
                row["tablename"]
                for row in await connection.fetch(
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                )
            ]
            for table in tables:
                quoted = '"' + table.replace('"', '""') + '"'
                await connection.execute(f"DROP TABLE {quoted} CASCADE")
        finally:
            await connection.close()

    asyncio.run(reset())


def environment(test_database_url: str, **updates: str) -> dict[str, str]:
    values = os.environ.copy()
    values["DATABASE_URL"] = test_database_url
    values.update(updates)
    return values


def run(command: list[str], test_database_url: str, **updates: str) -> None:
    result = subprocess.run(
        command,
        cwd=BACKEND,
        env=environment(test_database_url, **updates),
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def available_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def stop(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


def test_real_http_auth_journey(
    empty_journey_database: None,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    run([sys.executable, "-m", "alembic", "upgrade", "head"], test_database_url)
    run(
        [
            sys.executable,
            "-m",
            "app.manage",
            "create-account",
            "--role",
            "student",
            "--login",
            "journey.student@example.com",
        ],
        test_database_url,
        ACCOUNT_PASSWORD=PASSWORD,
    )

    port = available_port()
    stdout_path = tmp_path / "uvicorn.stdout.log"
    stderr_path = tmp_path / "uvicorn.stderr.log"
    with (
        stdout_path.open("w", encoding="utf-8") as stdout_file,
        stderr_path.open("w", encoding="utf-8") as stderr_file,
    ):
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--no-access-log",
            ],
            cwd=BACKEND,
            env=environment(test_database_url),
            stdout=stdout_file,
            stderr=stderr_file,
            text=True,
        )
        try:
            base_url = f"http://127.0.0.1:{port}"
            with httpx.Client(base_url=base_url, timeout=5.0) as client:
                for _ in range(100):
                    try:
                        if client.get("/readyz").status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
                else:
                    pytest.fail("Uvicorn did not become ready")

                login = client.post(
                    "/api/v1/auth/login",
                    json={
                        "login": "journey.student@example.com",
                        "password": PASSWORD,
                    },
                )
                assert login.status_code == 200
                first_access = login.json()["access_token"]
                first_refresh = client.cookies.get("refresh_token")
                assert first_refresh

                me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {first_access}"})
                assert me.status_code == 200
                assert me.json()["role"] == "student"

                refreshed = client.post("/api/v1/auth/refresh")
                assert refreshed.status_code == 200
                second_access = refreshed.json()["access_token"]
                second_refresh = client.cookies.get("refresh_token")
                assert second_refresh and second_refresh != first_refresh

                logged_out = client.post("/api/v1/auth/logout")
                assert logged_out.status_code == 204
                assert (
                    client.get(
                        "/api/v1/me",
                        headers={"Authorization": f"Bearer {second_access}"},
                    ).status_code
                    == 401
                )
                assert client.post("/api/v1/auth/refresh").status_code == 401
        finally:
            stop(process)

    server_output = stdout_path.read_text(encoding="utf-8") + stderr_path.read_text(
        encoding="utf-8"
    )
    for secret in (PASSWORD, first_access, second_access, first_refresh, second_refresh):
        assert secret not in server_output
