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
        await connection.execute("DROP SCHEMA public CASCADE")
        await connection.execute("CREATE SCHEMA public AUTHORIZATION CURRENT_USER")
        yield
    finally:
        await connection.close()
