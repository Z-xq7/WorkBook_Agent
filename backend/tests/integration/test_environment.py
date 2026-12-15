from __future__ import annotations

import os
from urllib.parse import urlparse

import asyncpg  # type: ignore[import-untyped]
import pytest


@pytest.mark.asyncio
async def test_test_database_is_available_and_separate(
    test_database_url: str,
) -> None:
    asyncpg_url = test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    parsed = urlparse(asyncpg_url)
    assert parsed.scheme == "postgresql"
    assert parsed.path.lstrip("/").endswith("_test")

    development_url = os.getenv("DATABASE_URL")
    assert development_url, "DATABASE_URL must be configured for local development"
    assert test_database_url != development_url

    connection = await asyncpg.connect(asyncpg_url)
    try:
        server_version = await connection.fetchval("SHOW server_version")
    finally:
        await connection.close()

    assert isinstance(server_version, str)
    assert server_version
