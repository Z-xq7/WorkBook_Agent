"""本地对象存储适配器。"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path, PurePosixPath
from uuid import uuid4


class LocalDocumentStorage:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def _path(self, key: str) -> Path:
        pure = PurePosixPath(key)
        if not key or pure.is_absolute() or ".." in pure.parts or "\\" in key:
            raise ValueError("对象存储键无效")
        target = (self._root / Path(*pure.parts)).resolve()
        if target == self._root or self._root not in target.parents:
            raise ValueError("对象存储键超出允许目录")
        return target

    async def put(self, key: str, content: bytes) -> None:
        target = self._path(key)
        await asyncio.to_thread(self._write_atomic, target, content)

    async def read(self, key: str) -> bytes:
        target = self._path(key)
        return await asyncio.to_thread(target.read_bytes)

    async def delete(self, key: str) -> None:
        target = self._path(key)
        await asyncio.to_thread(lambda: target.unlink(missing_ok=True))

    @staticmethod
    def _write_atomic(target: Path, content: bytes) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
        try:
            temporary.write_bytes(content)
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
