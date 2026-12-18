from __future__ import annotations

from collections.abc import AsyncIterator

import asyncpg
import pytest


@pytest.fixture
async def empty_test_database(test_database_url: str) -> AsyncIterator[None]:
    connection = await asyncpg.connect(
        test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        tables = [
            row["tablename"]
            for row in await connection.fetch(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
            )
        ]
        for table in tables:
            quoted = '"' + table.replace('"', '""') + '"'
            await connection.execute(f"DROP TABLE {quoted} CASCADE")
        yield
    finally:
        await connection.close()
