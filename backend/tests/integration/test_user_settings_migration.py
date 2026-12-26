"""用户设置表迁移升级/降级与约束测试。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest

BACKEND = Path(__file__).resolve().parents[2]


def migrate(database_url: str, *arguments: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = database_url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *arguments],
        cwd=BACKEND,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def asyncpg_url(test_database_url: str) -> str:
    return test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def table_exists(connection: asyncpg.Connection, name: str) -> bool:
    row = await connection.fetchrow(
        "SELECT to_regclass($1) AS regclass", f"public.{name}"
    )
    return row is not None and row["regclass"] is not None


@pytest.mark.asyncio
async def test_user_settings_migration_round_trip_and_constraints(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    migrate(test_database_url, "upgrade", "0016_question_feedback")
    connection = await asyncpg.connect(asyncpg_url(test_database_url))
    try:
        user_a = uuid4()
        user_b = uuid4()
        now = datetime.now(UTC)
        accounts = ((user_a, "settings-a@example.com"), (user_b, "settings-b@example.com"))
        for user_id, login in accounts:
            await connection.execute(
                "INSERT INTO users (id, login, password_hash, role, status) "
                "VALUES ($1, $2, $3, 'student', 'active')",
                user_id,
                login,
                "hash",
            )
        migrate(test_database_url, "upgrade", "head")
        assert await table_exists(connection, "user_settings")

        await connection.execute(
            "INSERT INTO user_settings "
            "(user_id, nickname, gender, age, email, student_no, preferences, "
            "created_at, updated_at) "
            "VALUES ($1, '曾同学', 'female', 20, 'bound@example.com', '2023_01', "
            "'{\"daily_goal\": 10}'::jsonb, $2, $2)",
            user_a,
            now,
        )
        stored = await connection.fetchrow(
            "SELECT nickname, gender, age, email, preferences FROM user_settings "
            "WHERE user_id = $1",
            user_a,
        )
        assert stored["nickname"] == "曾同学"
        assert json.loads(stored["preferences"]) == {"daily_goal": 10}

        with pytest.raises(asyncpg.exceptions.UniqueViolationError):
            await connection.execute(
                "INSERT INTO user_settings (user_id, email, created_at, updated_at) "
                "VALUES ($1, 'BOUND@example.com', $2, $2)",
                user_b,
                now,
            )

        await connection.execute(
            "INSERT INTO user_settings (user_id, created_at, updated_at) VALUES ($1, $2, $2)",
            user_b,
            now,
        )
        with pytest.raises(asyncpg.exceptions.CheckViolationError):
            await connection.execute(
                "UPDATE user_settings SET gender = 'unknown' WHERE user_id = $1", user_b
            )
        for bad_age in (9, 101):
            with pytest.raises(asyncpg.exceptions.CheckViolationError):
                await connection.execute(
                    "UPDATE user_settings SET age = $2 WHERE user_id = $1", user_b, bad_age
                )
        with pytest.raises(asyncpg.exceptions.CheckViolationError):
            await connection.execute(
                "UPDATE user_settings SET deletion_requested_at = $2 WHERE user_id = $1",
                user_b,
                now,
            )
        with pytest.raises(asyncpg.exceptions.CheckViolationError):
            await connection.execute(
                "UPDATE user_settings SET deletion_scheduled_at = $2 WHERE user_id = $1",
                user_b,
                now,
            )
        due = now + timedelta(days=30)
        await connection.execute(
            "UPDATE user_settings SET deletion_requested_at = $2, deletion_scheduled_at = $3 "
            "WHERE user_id = $1",
            user_b,
            now,
            due,
        )

        migrate(test_database_url, "downgrade", "0016_question_feedback")
        assert not await table_exists(connection, "user_settings")
        users = await connection.fetchval("SELECT count(*) FROM users")
        assert users == 2

        migrate(test_database_url, "upgrade", "head")
        assert await table_exists(connection, "user_settings")
        await connection.execute(
            "INSERT INTO user_settings (user_id, nickname, created_at, updated_at) "
            "VALUES ($1, '重新升级', $2, $2)",
            user_a,
            now,
        )
        assert (
            await connection.fetchval(
                "SELECT nickname FROM user_settings WHERE user_id = $1", user_a
            )
            == "重新升级"
        )
    finally:
        await connection.close()
