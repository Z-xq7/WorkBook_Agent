from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import asyncpg
import pytest

BACKEND = Path(__file__).resolve().parents[2]
PRESET_TABLES = ("preset_papers", "preset_paper_items", "preset_paper_attempts")
PRESET_INDEXES = (
    "ix_preset_papers_shelf",
    "ix_preset_papers_subject_kind",
    "ix_preset_paper_item_question",
    "ix_preset_attempt_user_time",
    "ix_preset_attempt_paper_user",
)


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


async def _table_names(url: str) -> set[str]:
    connection = await asyncpg.connect(url)
    try:
        rows = await connection.fetch(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema='public'"
        )
        return {str(row["table_name"]) for row in rows}
    finally:
        await connection.close()


async def _index_names(url: str) -> set[str]:
    connection = await asyncpg.connect(url)
    try:
        rows = await connection.fetch(
            "SELECT indexname FROM pg_indexes WHERE schemaname='public'"
        )
        return {str(row["indexname"]) for row in rows}
    finally:
        await connection.close()


async def _constraint_names(url: str) -> set[str]:
    connection = await asyncpg.connect(url)
    try:
        rows = await connection.fetch("SELECT conname FROM pg_constraint")
        return {str(row["conname"]) for row in rows}
    finally:
        await connection.close()


@pytest.mark.asyncio
async def test_preset_papers_migration_round_trip(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    url = test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    migrate(test_database_url, "upgrade", "head")
    tables = await _table_names(url)
    assert set(PRESET_TABLES) <= tables
    assert {"subjects", "chapters", "questions", "exercises"} <= tables
    indexes = await _index_names(url)
    assert set(PRESET_INDEXES) <= indexes
    constraints = await _constraint_names(url)
    assert {
        "uq_preset_paper_item_seq",
        "uq_preset_attempt_exercise",
        "fk_preset_paper_items_paper",
        "fk_preset_attempt_paper",
        "ck_preset_papers_kind",
    } <= constraints

    migrate(test_database_url, "downgrade", "0010_variant_parent")
    tables = await _table_names(url)
    assert not (set(PRESET_TABLES) & tables)
    assert {"subjects", "chapters", "questions", "exercises"} <= tables
    indexes = await _index_names(url)
    assert not (set(PRESET_INDEXES) & indexes)
    constraints = await _constraint_names(url)
    assert "ck_preset_papers_kind" not in constraints

    migrate(test_database_url, "upgrade", "head")
    assert set(PRESET_TABLES) <= await _table_names(url)
    assert "ix_preset_papers_shelf" in await _index_names(url)
    assert "fk_preset_attempt_paper" in await _constraint_names(url)
