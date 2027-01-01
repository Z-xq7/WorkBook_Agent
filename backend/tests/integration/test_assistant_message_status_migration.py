"""助手消息状态迁移 0022 升级 / 降级 / 再升级回归。"""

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


async def _status_column(url: str) -> dict[str, object]:
    connection = await asyncpg.connect(url)
    try:
        row = await connection.fetchrow(
            "SELECT column_name, is_nullable, column_default, character_maximum_length "
            "FROM information_schema.columns WHERE table_schema='public' "
            "AND table_name='assistant_messages' AND column_name='status'"
        )
        definition = await connection.fetchval(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conname='ck_assistant_messages_status'"
        )
        return {
            "exists": row is not None,
            "nullable": row["is_nullable"] if row is not None else None,
            "default": row["column_default"] if row is not None else None,
            "definition": definition,
        }
    finally:
        await connection.close()


@pytest.mark.asyncio
async def test_assistant_message_status_migration_round_trip(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    url = test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    migrate(test_database_url, "upgrade", "head")
    column = await _status_column(url)
    assert column["exists"] is True
    assert column["nullable"] == "NO"
    assert "complete" in str(column["default"])
    definition = str(column["definition"])
    assert "complete" in definition
    assert "stopped" in definition
    assert "interrupted" in definition

    migrate(
        test_database_url, "downgrade", "0021_assistant_attachments"
    )
    column = await _status_column(url)
    assert column["exists"] is False

    migrate(test_database_url, "upgrade", "head")
    column = await _status_column(url)
    assert column["exists"] is True
    assert "stopped" in str(column["definition"])
