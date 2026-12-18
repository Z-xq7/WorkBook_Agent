from __future__ import annotations

import pytest

from app.infrastructure.document_storage import LocalDocumentStorage


@pytest.mark.asyncio
async def test_local_storage_round_trip_atomic_and_blocks_escape(tmp_path) -> None:
    storage = LocalDocumentStorage(tmp_path)
    key = "documents/doc-1/source.txt"
    await storage.put(key, b"course")
    assert await storage.read(key) == b"course"
    await storage.put(key, b"updated")
    assert await storage.read(key) == b"updated"
    await storage.delete(key)
    with pytest.raises(FileNotFoundError):
        await storage.read(key)

    for unsafe in ("../secret", "/absolute", "documents/../../secret", ""):
        with pytest.raises(ValueError):
            await storage.put(unsafe, b"x")
