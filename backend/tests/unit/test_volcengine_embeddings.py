from __future__ import annotations

import asyncio
import json
import math

import httpx
import pytest
from pydantic import ValidationError

from app.application.knowledge_base_ports import (
    EmbeddingPermanentError,
    EmbeddingTransientError,
)
from app.core.config import Settings
from app.infrastructure.volcengine_embeddings import VolcengineMultimodalEmbeddingProvider


def settings() -> Settings:
    return Settings.load().model_copy(
        update={
            "embedding_api_key": "secret-test-key",
            "embedding_model": "doubao-embedding-vision-251215",
            "embedding_dimension": 1024,
        }
    )


@pytest.mark.asyncio
async def test_sends_documented_single_text_request_and_parses_vector() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["json"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "embedding-id",
                "model": "doubao-embedding-vision-251215",
                "data": {"embedding": [0.1] * 1024},
                "usage": {"prompt_tokens": 7, "total_tokens": 7},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = VolcengineMultimodalEmbeddingProvider(settings(), client=client)
        result = await provider.embed_texts(["循环结构"])

    assert seen["url"] == (
        "https://ark.cn-beijing.volces.com/api/v3/embeddings/multimodal"
    )
    assert seen["auth"] == "Bearer secret-test-key"
    body = seen["json"]
    assert body == {
        "model": "doubao-embedding-vision-251215",
        "dimensions": 1024,
        "encoding_format": "float",
        "input": [{"type": "text", "text": "循环结构"}],
    }
    assert result.dimension == 1024
    assert result.prompt_tokens == 7
    assert result.cost_yuan == pytest.approx(7 / 1_000_000 * 0.5)
    assert math.isclose(result.vectors[0][0], 0.1)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "error_type"),
    [
        (429, EmbeddingTransientError),
        (503, EmbeddingTransientError),
        (401, EmbeddingPermanentError),
        (404, EmbeddingPermanentError),
    ],
)
async def test_classifies_http_errors_without_exposing_key(status, error_type) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"message": request.headers["authorization"]}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = VolcengineMultimodalEmbeddingProvider(settings(), client=client)
        with pytest.raises(error_type) as raised:
            await provider.embed_texts(["text"])
    assert "secret-test-key" not in str(raised.value)


@pytest.mark.asyncio
async def test_classifies_timeout_as_transient_without_exposing_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(
            f"timeout for {request.headers['authorization']}",
            request=request,
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = VolcengineMultimodalEmbeddingProvider(settings(), client=client)
        with pytest.raises(EmbeddingTransientError) as raised:
            await provider.embed_texts(["text"])

    assert "secret-test-key" not in str(raised.value)
    assert raised.value.__cause__ is None


@pytest.mark.asyncio
async def test_partial_batch_failure_propagates_typed_error_without_key() -> None:
    seen: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        text = body["input"][0]["text"]
        seen.append(text)
        if text == "失败文本":
            await asyncio.sleep(0.02)
            return httpx.Response(
                400,
                json={"error": {"message": request.headers["authorization"]}},
            )
        return httpx.Response(
            200,
            json={
                "data": {"embedding": [0.1] * 1024},
                "usage": {"prompt_tokens": 2},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = VolcengineMultimodalEmbeddingProvider(settings(), client=client)
        with pytest.raises(EmbeddingPermanentError) as raised:
            await provider.embed_texts(["成功一", "成功二", "失败文本"])

    assert "失败文本" in seen
    assert len(seen) >= 2
    assert "secret-test-key" not in str(raised.value)
    assert raised.value.prompt_tokens == 4
    assert raised.value.cost_yuan == pytest.approx(4 / 1_000_000 * 0.5)


@pytest.mark.asyncio
async def test_limits_in_flight_requests_to_configured_concurrency() -> None:
    active = 0
    maximum_active = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal active, maximum_active
        active += 1
        maximum_active = max(maximum_active, active)
        await asyncio.sleep(0.01)
        active -= 1
        return httpx.Response(
            200,
            json={"data": {"embedding": [0.1] * 1024}, "usage": {"prompt_tokens": 1}},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = VolcengineMultimodalEmbeddingProvider(settings(), client=client)
        result = await provider.embed_texts([f"文本 {index}" for index in range(8)])

    assert len(result.vectors) == 8
    assert maximum_active == 3


@pytest.mark.asyncio
async def test_rejects_a_response_model_that_differs_from_configuration() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "another-embedding-model",
                "data": {"embedding": [0.1] * 1024},
                "usage": {"prompt_tokens": 2},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = VolcengineMultimodalEmbeddingProvider(settings(), client=client)
        with pytest.raises(EmbeddingPermanentError, match="模型"):
            await provider.embed_texts(["text"])


@pytest.mark.asyncio
async def test_rejects_missing_api_key_without_exposing_configuration() -> None:
    configured = settings().model_copy(update={"embedding_api_key": None})
    provider = VolcengineMultimodalEmbeddingProvider(configured)
    try:
        with pytest.raises(EmbeddingPermanentError, match="未配置 Embedding API 密钥"):
            await provider.embed_texts(["text"])
    finally:
        await provider.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"not-json"),
        httpx.Response(200, json={"data": {"embedding": [0.1, 0.2]}}),
        httpx.Response(200, content=b'{"data":{"embedding":[NaN]}}'),
        httpx.Response(
            200,
            json={"data": {"embedding": [0.1] * 1024}, "usage": None},
        ),
        httpx.Response(
            200,
            json={
                "data": {"embedding": [0.1] * 1024},
                "usage": {"prompt_tokens": -1},
            },
        ),
    ],
)
async def test_rejects_invalid_response_payloads(response: httpx.Response) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return response

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = VolcengineMultimodalEmbeddingProvider(settings(), client=client)
        with pytest.raises(EmbeddingPermanentError):
            await provider.embed_texts(["text"])


@pytest.mark.asyncio
async def test_deterministic_fake_returns_normalized_lexically_similar_vectors() -> None:
    from app.infrastructure.deterministic_embeddings import DeterministicEmbeddingProvider

    provider = DeterministicEmbeddingProvider(settings())
    result = await provider.embed_texts(["循环结构", "循环 结构", "递归算法"])

    assert result.model == "doubao-embedding-vision-251215"
    assert result.dimension == 1024
    assert result.cost_yuan == 0.0
    assert result.vectors[0] == result.vectors[1]
    assert math.isclose(sum(value * value for value in result.vectors[0]), 1.0)
    query = (await provider.embed_texts(["什么是循环结构"])).vectors[0]
    related = sum(left * right for left, right in zip(result.vectors[0], query, strict=True))
    unrelated = sum(left * right for left, right in zip(result.vectors[2], query, strict=True))
    assert related > unrelated


@pytest.mark.asyncio
async def test_deterministic_fake_returns_empty_batch_for_no_texts() -> None:
    from app.infrastructure.deterministic_embeddings import DeterministicEmbeddingProvider

    provider = DeterministicEmbeddingProvider(settings())
    result = await provider.embed_texts([])

    assert result.vectors == ()
    assert result.prompt_tokens == 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("embedding_dimension", 768),
        ("embedding_max_concurrency", 0),
        ("embedding_max_concurrency", 4),
        ("embedding_timeout_seconds", 0),
        ("embedding_input_price_yuan_per_million", -0.1),
    ],
)
def test_rejects_invalid_embedding_configuration(field: str, value: object) -> None:
    configured = settings().model_dump()
    configured[field] = value

    with pytest.raises(ValidationError):
        Settings.model_validate(configured)
