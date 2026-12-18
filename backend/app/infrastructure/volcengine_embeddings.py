"""火山方舟多模态 Embedding 适配器。"""

from __future__ import annotations

import asyncio
import math

import httpx
from pydantic import SecretStr

from app.application.knowledge_base_ports import (
    EmbeddingBatch,
    EmbeddingPermanentError,
    EmbeddingTransientError,
)
from app.core.config import Settings
from app.domain.knowledge_base import validate_embedding_vector


class VolcengineMultimodalEmbeddingProvider:
    def __init__(
        self,
        settings: Settings,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url=str(settings.embedding_api_base).rstrip("/"),
            timeout=settings.embedding_timeout_seconds,
        )
        self._semaphore = asyncio.Semaphore(settings.embedding_max_concurrency)

    async def embed_texts(self, texts: list[str]) -> EmbeddingBatch:
        if not texts:
            return EmbeddingBatch(
                (),
                self._settings.embedding_model,
                self._settings.embedding_dimension,
                0,
                0.0,
            )
        tasks = [asyncio.create_task(self._embed_one(text)) for text in texts]
        try:
            results = await asyncio.gather(*tasks)
        except (Exception, asyncio.CancelledError) as error:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if isinstance(error, (EmbeddingTransientError, EmbeddingPermanentError)):
                partial_tokens = 0
                for task in tasks:
                    if task.done() and not task.cancelled():
                        try:
                            partial_tokens += task.result()[1]
                        except Exception:
                            continue
                error.prompt_tokens += partial_tokens
                error.cost_yuan += (
                    partial_tokens
                    / 1_000_000
                    * self._settings.embedding_input_price_yuan_per_million
                )
            raise
        vectors = tuple(item[0] for item in results)
        tokens = sum(item[1] for item in results)
        cost = tokens / 1_000_000 * self._settings.embedding_input_price_yuan_per_million
        return EmbeddingBatch(
            vectors=vectors,
            model=self._settings.embedding_model,
            dimension=self._settings.embedding_dimension,
            prompt_tokens=tokens,
            cost_yuan=cost,
        )

    async def _embed_one(self, text: str) -> tuple[tuple[float, ...], int]:
        key = self._settings.embedding_api_key
        raw_key = (
            key.get_secret_value()
            if isinstance(key, SecretStr)
            else str(key or "")
        )
        if not raw_key:
            raise EmbeddingPermanentError("未配置 Embedding API 密钥")
        payload = {
            "model": self._settings.embedding_model,
            "dimensions": self._settings.embedding_dimension,
            "encoding_format": "float",
            "input": [{"type": "text", "text": text}],
        }
        async with self._semaphore:
            try:
                response = await self._client.post(
                    f"{str(self._settings.embedding_api_base).rstrip('/')}/embeddings/multimodal",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json=payload,
                )
            except httpx.TimeoutException:
                raise EmbeddingTransientError("Embedding 请求超时") from None
            except httpx.HTTPError:
                raise EmbeddingTransientError("Embedding 网络请求失败") from None
        if response.status_code == 429 or response.status_code >= 500:
            raise EmbeddingTransientError("Embedding 服务暂时不可用")
        if response.status_code >= 400:
            raise EmbeddingPermanentError("Embedding 服务拒绝请求，请检查模型配置")
        try:
            body = response.json()
            if not isinstance(body, dict):
                raise ValueError("响应必须是对象")
            response_model = body.get("model")
            if (
                response_model is not None
                and response_model != self._settings.embedding_model
            ):
                raise EmbeddingPermanentError("Embedding 响应模型与配置不一致")
            data = body.get("data")
            usage = body.get("usage", {})
            if not isinstance(data, dict) or not isinstance(usage, dict):
                raise ValueError("响应结构无效")
            vector = data.get("embedding")
            if not isinstance(vector, list):
                raise ValueError("缺少向量")
            prompt_tokens = usage.get("prompt_tokens", 0)
            if (
                isinstance(prompt_tokens, bool)
                or not isinstance(prompt_tokens, int)
                or prompt_tokens < 0
            ):
                raise ValueError("Token 用量无效")
            if any(
                not isinstance(value, (int, float)) or not math.isfinite(value)
                for value in vector
            ):
                raise ValueError("向量数值无效")
            validated = validate_embedding_vector(vector, self._settings.embedding_dimension)
        except (ValueError, TypeError, KeyError):
            raise EmbeddingPermanentError("Embedding 响应格式无效") from None
        return validated, prompt_tokens

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()
