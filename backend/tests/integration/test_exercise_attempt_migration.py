from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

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


@pytest.mark.asyncio
async def test_attempt_migration_creates_tables_constraints_and_round_trips(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    migrate(test_database_url, "upgrade", "head")
    connection = await asyncpg.connect(
        test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        tables = {
            row["tablename"]
            for row in await connection.fetch(
                "SELECT tablename FROM pg_tables WHERE schemaname='public'"
            )
        }
        indexes = {
            row["indexname"]
            for row in await connection.fetch(
                "SELECT indexname FROM pg_indexes WHERE schemaname='public'"
            )
        }
        assert {"answer_drafts", "answer_records"} <= tables
        assert {
            "ix_answer_drafts_user_exercise",
            "ix_answer_records_user_time",
            "uq_answer_records_item",
        } <= indexes
        assert await connection.fetchval(
            "SELECT count(*) FROM pg_constraint "
            "WHERE conname IN ('ck_answer_records_score',"
            "'ck_answer_drafts_duration')"
        ) == 2
    finally:
        await connection.close()

    migrate(test_database_url, "downgrade", "0005_generation_foundation")
    connection = await asyncpg.connect(
        test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        assert await connection.fetchval(
            "SELECT to_regclass('public.answer_records')"
        ) is None
        assert await connection.fetchval(
            "SELECT to_regclass('public.answer_drafts')"
        ) is None
        assert await connection.fetchval(
            "SELECT extversion FROM pg_extension WHERE extname='vector'"
        ) == "1.0.0"
    finally:
        await connection.close()
    migrate(test_database_url, "upgrade", "head")
