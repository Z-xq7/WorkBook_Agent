"""助手消息模型列迁移 0023 升级 / 降级 / 再升级回归。"""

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


async def _model_column(url: str) -> dict[str, object]:
    connection = await asyncpg.connect(url)
    try:
        row = await connection.fetchrow(
            "SELECT column_name, data_type, is_nullable, character_maximum_length "
            "FROM information_schema.columns WHERE table_schema='public' "
            "AND table_name='assistant_messages' AND column_name='model'"
        )
        return {
            "exists": row is not None,
            "type": row["data_type"] if row is not None else None,
            "nullable": row["is_nullable"] if row is not None else None,
            "length": row["character_maximum_length"] if row is not None else None,
        }
    finally:
        await connection.close()


@pytest.mark.asyncio
async def test_assistant_message_model_migration_round_trip(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    url = test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    migrate(test_database_url, "upgrade", "head")
    column = await _model_column(url)
    assert column["exists"] is True
    assert column["type"] == "character varying"
    assert column["nullable"] == "YES"
    assert column["length"] == 64

    migrate(
        test_database_url, "downgrade", "0022_assistant_message_status"
    )
    column = await _model_column(url)
    assert column["exists"] is False

    migrate(test_database_url, "upgrade", "head")
    column = await _model_column(url)
    assert column["exists"] is True
