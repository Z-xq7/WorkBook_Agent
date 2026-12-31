"""助手消息附件迁移 0021 升级 / 降级 / 再升级回归。"""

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


async def _table_and_indexes(url: str) -> dict[str, object]:
    connection = await asyncpg.connect(url)
    try:
        table = await connection.fetchval(
            "SELECT to_regclass('public.assistant_attachments')"
        )
        indexes = {
            row["indexname"]
            for row in await connection.fetch(
                "SELECT indexname FROM pg_indexes "
                "WHERE schemaname = 'public' AND tablename = 'assistant_attachments'"
            )
        }
        constraints = {
            row["conname"]
            for row in await connection.fetch(
                "SELECT conname FROM pg_constraint WHERE conrelid = "
                "to_regclass('public.assistant_attachments')"
            )
        }
        return {"exists": table is not None, "indexes": indexes, "constraints": constraints}
    finally:
        await connection.close()


@pytest.mark.asyncio
async def test_assistant_attachment_migration_round_trip(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    url = test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    migrate(test_database_url, "upgrade", "head")
    state = await _table_and_indexes(url)
    assert state["exists"] is True
    assert "ix_assistant_attachments_message" in state["indexes"]
    assert "ix_assistant_attachments_user_time" in state["indexes"]
    assert "ck_assistant_attachments_size" in state["constraints"]
    assert "fk_assistant_attachments_message" in state["constraints"]

    migrate(test_database_url, "downgrade", "0020_exercise_mode")
    state = await _table_and_indexes(url)
    assert state["exists"] is False

    migrate(test_database_url, "upgrade", "head")
    state = await _table_and_indexes(url)
    assert state["exists"] is True
