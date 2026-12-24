from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import asyncpg
import pytest

BACKEND = Path(__file__).resolve().parents[2]
EXPORT_TABLES = ("workbooks", "workbook_files")
EXPORT_INDEXES = (
    "ix_workbooks_user_time",
    "ix_workbooks_source",
    "ix_workbook_files_workbook",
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
async def test_workbook_exports_migration_round_trip(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    url = test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    migrate(test_database_url, "upgrade", "head")
    tables = await _table_names(url)
    assert set(EXPORT_TABLES) <= tables
    assert {"generation_tasks", "preset_papers", "exercises"} <= tables
    indexes = await _index_names(url)
    assert set(EXPORT_INDEXES) <= indexes
    constraints = await _constraint_names(url)
    assert {
        "fk_workbooks_user",
        "fk_workbooks_subject",
        "fk_workbooks_task",
        "fk_workbook_files_workbook",
        "uq_workbook_files_kind_format",
        "ck_workbooks_source",
        "ck_workbooks_item_count",
        "ck_workbooks_replaced_count",
        "ck_workbook_files_kind",
        "ck_workbook_files_format",
        "ck_workbook_files_size",
    } <= constraints

    migrate(test_database_url, "downgrade", "0011_preset_papers")
    tables = await _table_names(url)
    assert not (set(EXPORT_TABLES) & tables)
    assert {"generation_tasks", "preset_papers", "exercises"} <= tables
    indexes = await _index_names(url)
    assert not (set(EXPORT_INDEXES) & indexes)
    constraints = await _constraint_names(url)
    assert "ck_workbooks_source" not in constraints
    assert "uq_workbook_files_kind_format" not in constraints

    migrate(test_database_url, "upgrade", "head")
    assert set(EXPORT_TABLES) <= await _table_names(url)
    assert "ix_workbooks_user_time" in await _index_names(url)
    assert "fk_workbooks_task" in await _constraint_names(url)
