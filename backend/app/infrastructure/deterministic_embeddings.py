"""供自动测试和浏览器端到端测试使用的确定性 Embedding 适配器。"""

from __future__ import annotations

import asyncio
import hashlib
import math

from app.application.knowledge_base_ports import EmbeddingBatch
from app.core.config import Settings


def _features(text: str) -> tuple[str, ...]:
    normalized = "".join(character.casefold() for character in text if character.isalnum())
    if not normalized:
        return ("<empty>",)
    if len(normalized) == 1:
        return (normalized,)
    return (
        normalized,
        *(normalized[index : index + 2] for index in range(len(normalized) - 1)),
    )


def _vector(text: str, dimension: int) -> tuple[float, ...]:
    values = [0.0] * dimension
    for feature in _features(text):
        digest = hashlib.sha256(feature.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "big") % dimension
        values[index] += 1.0 if digest[4] & 1 else -1.0
    norm = math.sqrt(math.fsum(value * value for value in values))
    if norm == 0:
        values[0] = 1.0
        norm = 1.0
    return tuple(value / norm for value in values)


class DeterministicEmbeddingProvider:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def embed_texts(self, texts: list[str]) -> EmbeddingBatch:
        vectors: list[tuple[float, ...]] = []
        prompt_tokens = 0
        for text in texts:
            await asyncio.sleep(0)
            vectors.append(_vector(text, self._settings.embedding_dimension))
            prompt_tokens += max(1, len(text.strip()))
        return EmbeddingBatch(
            vectors=tuple(vectors),
            model=self._settings.embedding_model,
            dimension=self._settings.embedding_dimension,
            prompt_tokens=prompt_tokens,
            cost_yuan=0.0,
        )

    async def close(self) -> None:
        return None
