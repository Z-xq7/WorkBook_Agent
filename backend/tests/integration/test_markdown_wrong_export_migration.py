from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import asyncpg
import pytest

BACKEND = Path(__file__).resolve().parents[2]
CHECK_NAMES = (
    "ck_workbooks_source",
    "ck_workbook_files_kind",
    "ck_workbook_files_format",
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


async def _check_defs(url: str) -> dict[str, str]:
    connection = await asyncpg.connect(url)
    try:
        rows = await connection.fetch(
            "SELECT conname, pg_get_constraintdef(oid) AS definition "
            "FROM pg_constraint WHERE conname = ANY($1::text[])",
            list(CHECK_NAMES),
        )
        return {str(row["conname"]): str(row["definition"]) for row in rows}
    finally:
        await connection.close()


async def _nullability(url: str) -> dict[str, str]:
    connection = await asyncpg.connect(url)
    try:
        rows = await connection.fetch(
            "SELECT column_name, is_nullable FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name='workbooks' "
            "AND column_name = ANY($1::text[])",
            ["subject_id", "source_id"],
        )
        return {str(row["column_name"]): str(row["is_nullable"]) for row in rows}
    finally:
        await connection.close()


@pytest.mark.asyncio
async def test_markdown_wrong_export_migration_round_trip(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    url = test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    migrate(test_database_url, "upgrade", "head")
    defs = await _check_defs(url)
    assert set(CHECK_NAMES) <= set(defs)
    assert "wrong_questions" in defs["ck_workbooks_source"]
    assert "'wrong'" in defs["ck_workbook_files_kind"]
    assert "'markdown'" in defs["ck_workbook_files_format"]
    assert await _nullability(url) == {"subject_id": "YES", "source_id": "YES"}

    migrate(test_database_url, "downgrade", "0018_reference_grading")
    defs = await _check_defs(url)
    assert "wrong_questions" not in defs["ck_workbooks_source"]
    assert "'wrong'" not in defs["ck_workbook_files_kind"]
    assert "'markdown'" not in defs["ck_workbook_files_format"]
    assert "preset_paper" in defs["ck_workbooks_source"]
    assert "docx" in defs["ck_workbook_files_format"]
    assert await _nullability(url) == {"subject_id": "NO", "source_id": "NO"}

    migrate(test_database_url, "upgrade", "head")
    defs = await _check_defs(url)
    assert "wrong_questions" in defs["ck_workbooks_source"]
    assert "'markdown'" in defs["ck_workbook_files_format"]
    assert await _nullability(url) == {"subject_id": "YES", "source_id": "YES"}
