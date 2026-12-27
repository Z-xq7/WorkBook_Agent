"""参考评分表与题型约束迁移升级/降级测试。"""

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


def asyncpg_url(test_database_url: str) -> str:
    return test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)


@pytest.mark.asyncio
async def test_reference_grading_migration_round_trip(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    migrate(test_database_url, "upgrade", "0017_user_settings")
    migrate(test_database_url, "upgrade", "head")
    connection = await asyncpg.connect(asyncpg_url(test_database_url))
    try:
        row = await connection.fetchrow(
            "SELECT to_regclass('public.reference_grades') AS regclass"
        )
        assert row is not None and row["regclass"] is not None
        constraints = {
            str(name): str(definition)
            for name, definition in await connection.fetch(
                "SELECT conname, pg_get_constraintdef(oid) AS definition "
                "FROM pg_constraint"
            )
        }
        assert "'coding'" in constraints["ck_questions_type"]
        assert "'short_answer'" in constraints["ck_preset_papers_question_type"]
        assert "'coding'" in constraints["ck_preset_papers_question_type"]
        assert "completed" in constraints["ck_reference_grades_status"]
        assert "attempts >= 0" in constraints["ck_reference_grades_attempts"]
        assert "score <= 5" in constraints["ck_reference_grades_score"]
        indexes = {
            str(name)
            for (name,) in await connection.fetch(
                "SELECT indexname FROM pg_indexes WHERE tablename = 'reference_grades'"
            )
        }
        assert {
            "ix_reference_grades_claim",
            "ix_reference_grades_exercise",
            "ix_reference_grades_user",
        } <= indexes
    finally:
        await connection.close()

    migrate(test_database_url, "downgrade", "0017_user_settings")
    connection = await asyncpg.connect(asyncpg_url(test_database_url))
    try:
        row = await connection.fetchrow(
            "SELECT to_regclass('public.reference_grades') AS regclass"
        )
        assert row is None or row["regclass"] is None
        constraints = {
            str(name): str(definition)
            for name, definition in await connection.fetch(
                "SELECT conname, pg_get_constraintdef(oid) AS definition "
                "FROM pg_constraint"
            )
        }
        assert "'coding'" not in constraints["ck_questions_type"]
        assert "'short_answer'" not in constraints["ck_preset_papers_question_type"]
    finally:
        await connection.close()

    migrate(test_database_url, "upgrade", "head")
