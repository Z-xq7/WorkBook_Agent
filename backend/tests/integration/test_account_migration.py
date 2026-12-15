from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import asyncpg
import pytest

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "a unique integration password 2026"


def command_env(test_database_url: str) -> dict[str, str]:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = test_database_url
    return environment


def run_command(
    arguments: list[str],
    test_database_url: str,
    **updates: str,
) -> subprocess.CompletedProcess[str]:
    environment = command_env(test_database_url)
    environment.update(updates)
    return subprocess.run(
        arguments,
        cwd=BACKEND,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )


async def connect(test_database_url: str) -> asyncpg.Connection:
    return await asyncpg.connect(
        test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )


@pytest.mark.asyncio
async def test_migration_round_trip_and_account_creation(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    upgrade = run_command([sys.executable, "-m", "alembic", "upgrade", "head"], test_database_url)
    assert upgrade.returncode == 0, upgrade.stderr

    connection = await connect(test_database_url)
    try:
        tables = {
            row["tablename"]
            for row in await connection.fetch(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
            )
        }
        assert {"users", "refresh_sessions", "login_failures", "security_events"} <= tables

        constraints = {
            row["conname"]
            for row in await connection.fetch(
                """
                SELECT conname
                FROM pg_constraint
                WHERE connamespace = 'public'::regnamespace
                """
            )
        }
        assert "ck_users_role" in constraints
        assert "ck_users_status" in constraints
        assert "uq_users_login" in constraints
        assert "fk_refresh_sessions_user" in constraints

        arguments = [
            sys.executable,
            "-m",
            "app.manage",
            "create-account",
            "--role",
            "student",
            "--login",
            "  Student@Example.COM ",
        ]
        created = run_command(arguments, test_database_url, ACCOUNT_PASSWORD=PASSWORD)
        assert created.returncode == 0, created.stderr
        assert PASSWORD not in created.stdout + created.stderr
        assert "$argon2" not in created.stdout + created.stderr

        before = await connection.fetchrow("SELECT login, password_hash, role, status FROM users")
        assert before["login"] == "student@example.com"
        assert before["password_hash"] != PASSWORD
        assert before["role"] == "student"
        assert before["status"] == "active"

        duplicate = run_command(arguments, test_database_url, ACCOUNT_PASSWORD=PASSWORD)
        assert duplicate.returncode != 0
        after = await connection.fetch("SELECT login, password_hash FROM users")
        assert len(after) == 1
        assert after[0]["login"] == before["login"]
        assert after[0]["password_hash"] == before["password_hash"]
    finally:
        await connection.close()

    downgrade = run_command(
        [sys.executable, "-m", "alembic", "downgrade", "base"], test_database_url
    )
    assert downgrade.returncode == 0, downgrade.stderr
    connection = await connect(test_database_url)
    try:
        remaining = await connection.fetchval("SELECT to_regclass('public.users')")
        assert remaining is None
    finally:
        await connection.close()

    reupgrade = run_command([sys.executable, "-m", "alembic", "upgrade", "head"], test_database_url)
    assert reupgrade.returncode == 0, reupgrade.stderr
