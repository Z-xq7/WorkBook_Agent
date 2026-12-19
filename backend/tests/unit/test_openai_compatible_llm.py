from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.application.llm_ports import (
    LlmMessage,
    LlmPermanentError,
    LlmTransientError,
    LlmUsage,
)
from app.core.config import Settings
from app.infrastructure.deterministic_llm import DeterministicLlmProvider
from app.infrastructure.llm_providers import create_llm_provider
from app.infrastructure.openai_compatible_llm import OpenAICompatibleLlmProvider


def settings() -> Settings:
    return Settings.load().model_copy(
        update={
            "app_env": "test",
            "llm_provider": "deepseek_flash",
            "llm_api_base": "https://api.deepseek.com",
            "llm_api_key": SecretStr("secret-deepseek-key"),
            "llm_model": "deepseek-flash",
            "llm_timeout_seconds": 30.0,
            "llm_max_concurrency": 3,
        }
    )


def completion(
    content: str,
    *,
    model: str = "deepseek-flash",
    prompt_tokens: int = 20,
    completion_tokens: int = 8,
    cached_tokens: int = 4,
) -> dict[str, object]:
    return {
        "id": "chatcmpl-test-1",
        "object": "chat.completion",
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "prompt_cache_hit_tokens": cached_tokens,
            "prompt_cache_miss_tokens": prompt_tokens - cached_tokens,
        },
    }


@pytest.mark.asyncio
async def test_sends_deepseek_flash_json_request_and_parses_usage() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers["authorization"]
        seen["json"] = json.loads(request.content)
        return httpx.Response(200, json=completion('{"ok":true}'))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleLlmProvider(settings(), client=client)
        result = await provider.chat(
            feature="generate",
            messages=(
                LlmMessage("system", "只输出 JSON"),
                LlmMessage("user", "生成一道题"),
            ),
            temperature=0.2,
            response_format={"type": "json_object"},
            timeout_seconds=8.0,
        )

    assert seen["url"] == "https://api.deepseek.com/chat/completions"
    assert seen["authorization"] == "Bearer secret-deepseek-key"
    assert seen["json"] == {
        "model": "deepseek-flash",
        "messages": [
            {"role": "system", "content": "只输出 JSON"},
            {"role": "user", "content": "生成一道题"},
        ],
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "thinking": {"type": "disabled"},
    }
    assert result.text == '{"ok":true}'
    assert result.model == "deepseek-flash"
    assert result.provider_request_id == "chatcmpl-test-1"
    assert result.usage == LlmUsage(
        input_tokens=20,
        output_tokens=8,
        cached_input_tokens=4,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "error_type"),
    [
        (429, LlmTransientError),
        (503, LlmTransientError),
        (401, LlmPermanentError),
        (404, LlmPermanentError),
    ],
)
async def test_classifies_http_errors_once_without_exposing_secret(
    status: int,
    error_type: type[Exception],
) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            status,
            json={"error": {"message": request.headers["authorization"]}},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleLlmProvider(settings(), client=client)
        with pytest.raises(error_type) as raised:
            await provider.chat(
                feature="generate",
                messages=(LlmMessage("user", "test"),),
                temperature=0.1,
                response_format={"type": "json_object"},
                timeout_seconds=5.0,
            )

    assert calls == 1
    assert "secret-deepseek-key" not in str(raised.value)
    assert raised.value.__cause__ is None


@pytest.mark.asyncio
async def test_classifies_timeout_as_transient_without_exposing_secret() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(
            f"timeout {request.headers['authorization']}",
            request=request,
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleLlmProvider(settings(), client=client)
        with pytest.raises(LlmTransientError) as raised:
            await provider.chat(
                feature="scorecard",
                messages=(LlmMessage("user", "test"),),
                temperature=0.0,
                response_format={"type": "json_object"},
                timeout_seconds=5.0,
            )

    assert "secret-deepseek-key" not in str(raised.value)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"not-json"),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json={"choices": [{"message": {}}]}),
        httpx.Response(200, json=completion("x", prompt_tokens=-1)),
    ],
)
async def test_rejects_invalid_completion_payloads(response: httpx.Response) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return response

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleLlmProvider(settings(), client=client)
        with pytest.raises(LlmPermanentError):
            await provider.chat(
                feature="generate",
                messages=(LlmMessage("user", "test"),),
                temperature=0.0,
                response_format=None,
                timeout_seconds=5.0,
            )


@pytest.mark.asyncio
async def test_missing_usage_is_returned_as_none() -> None:
    payload = completion("plain text")
    payload.pop("usage")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleLlmProvider(settings(), client=client)
        result = await provider.chat(
            feature="generate",
            messages=(LlmMessage("user", "test"),),
            temperature=0.0,
            response_format=None,
            timeout_seconds=5.0,
        )

    assert result.text == "plain text"
    assert result.usage is None


@pytest.mark.asyncio
async def test_limits_in_flight_calls_to_configured_concurrency() -> None:
    active = 0
    maximum_active = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal active, maximum_active
        active += 1
        maximum_active = max(maximum_active, active)
        await asyncio.sleep(0.01)
        active -= 1
        return httpx.Response(200, json=completion("ok"))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleLlmProvider(settings(), client=client)
        await asyncio.gather(
            *[
                provider.chat(
                    feature="generate",
                    messages=(LlmMessage("user", f"test {index}"),),
                    temperature=0.0,
                    response_format=None,
                    timeout_seconds=5.0,
                )
                for index in range(8)
            ]
        )

    assert maximum_active == 3


@pytest.mark.asyncio
async def test_rejects_missing_api_key_without_exposing_configuration() -> None:
    configured = settings().model_copy(update={"llm_api_key": None})
    provider = OpenAICompatibleLlmProvider(configured)
    try:
        with pytest.raises(LlmPermanentError, match="未配置"):
            await provider.chat(
                feature="generate",
                messages=(LlmMessage("user", "test"),),
                temperature=0.0,
                response_format=None,
                timeout_seconds=5.0,
            )
    finally:
        await provider.close()


def test_only_deepseek_flash_is_accepted_and_production_rejects_fake_provider() -> None:
    base = settings().model_dump()

    with pytest.raises(ValidationError):
        Settings.model_validate({**base, "llm_model": "another-model"})

    with pytest.raises(ValidationError):
        Settings.model_validate(
            {
                **base,
                "app_env": "production",
                "cookie_secure": True,
                "llm_provider": "deterministic_fake",
            }
        )


def test_rejects_invalid_generation_and_llm_limits() -> None:
    base = settings().model_dump()
    invalid_updates = [
        {"llm_max_concurrency": 0},
        {"llm_global_task_concurrency": 0},
        {"llm_max_transient_retries": 3},
        {"generation_dedup_threshold": 1.1},
        {"generation_scorecard_threshold": 6.0},
        {"generation_rag_top_k": 11},
    ]

    for update in invalid_updates:
        with pytest.raises(ValidationError):
            Settings.model_validate({**base, **update})


@pytest.mark.asyncio
async def test_factory_selects_only_deepseek_flash_or_deterministic_fake() -> None:
    real = create_llm_provider(settings())
    assert isinstance(real, OpenAICompatibleLlmProvider)
    await real.close()

    fake_settings = settings().model_copy(
        update={"llm_provider": "deterministic_fake"}
    )
    fake = create_llm_provider(fake_settings)
    assert isinstance(fake, DeterministicLlmProvider)
    await fake.close()
