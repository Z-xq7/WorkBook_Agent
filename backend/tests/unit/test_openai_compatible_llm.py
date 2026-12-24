from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.application.llm_ports import (
    LlmMessage,
    LlmPermanentError,
    LlmToolCall,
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
    if status == 429:
        assert "限流" in str(raised.value)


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


@pytest.mark.asyncio
async def test_custom_endpoint_supports_tools_without_deepseek_thinking() -> None:
    seen: dict[str, object] = {}
    tools = (
        {
            "type": "function",
            "function": {
                "name": "search_questions",
                "description": "检索题目",
                "parameters": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                    "additionalProperties": False,
                },
            },
        },
    )

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers["authorization"]
        seen["json"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-tool-1",
                "model": "my-model",
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "search_questions",
                                        "arguments": '{"query":"循环"}',
                                    },
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {
                    "prompt_tokens": 12,
                    "completion_tokens": 5,
                    "total_tokens": 17,
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleLlmProvider(
            api_base="https://api.example.com/v1",
            api_key="sk-custom-key",
            model="my-model",
            client=client,
            is_official=False,
        )
        result = await provider.chat(
            feature="assistant",
            messages=(LlmMessage("system", "sys"), LlmMessage("user", "搜题")),
            temperature=0.2,
            response_format=None,
            timeout_seconds=5.0,
            tools=tools,
            tool_choice="auto",
            max_tokens=800,
        )

    assert seen["url"] == "https://api.example.com/v1/chat/completions"
    assert seen["authorization"] == "Bearer sk-custom-key"
    assert seen["json"] == {
        "model": "my-model",
        "messages": [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "搜题"},
        ],
        "temperature": 0.2,
        "tools": list(tools),
        "tool_choice": "auto",
        "max_tokens": 800,
    }
    assert "thinking" not in seen["json"]
    assert result.text == ""
    assert result.model == "my-model"
    assert result.tool_calls == (
        LlmToolCall(
            id="call_1",
            name="search_questions",
            arguments='{"query":"循环"}',
        ),
    )
    assert result.usage == LlmUsage(input_tokens=12, output_tokens=5)


@pytest.mark.asyncio
async def test_serializes_assistant_tool_calls_and_tool_messages() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["json"] = json.loads(request.content)
        return httpx.Response(200, json=completion("整理后的回答"))

    call = LlmToolCall(id="call_9", name="query_learning_state", arguments="{}")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleLlmProvider(
            api_base="https://api.example.com/v1",
            api_key="sk-custom-key",
            model="my-model",
            client=client,
            is_official=False,
        )
        result = await provider.chat(
            feature="assistant",
            messages=(
                LlmMessage("user", "查一下学情"),
                LlmMessage("assistant", "", tool_calls=(call,)),
                LlmMessage("tool", "薄弱考点：无", tool_call_id="call_9"),
            ),
            temperature=0.2,
            response_format=None,
            timeout_seconds=5.0,
        )

    assert seen["json"] == {
        "model": "my-model",
        "messages": [
            {"role": "user", "content": "查一下学情"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_9",
                        "type": "function",
                        "function": {
                            "name": "query_learning_state",
                            "arguments": "{}",
                        },
                    }
                ],
            },
            {"role": "tool", "content": "薄弱考点：无", "tool_call_id": "call_9"},
        ],
        "temperature": 0.2,
    }
    assert result.text == "整理后的回答"
    assert result.tool_calls == ()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message",
    [
        {"role": "assistant", "content": None},
        {"role": "assistant", "content": "x", "tool_calls": "invalid"},
        {
            "role": "assistant",
            "content": "x",
            "tool_calls": [{"id": "", "function": {"name": "x", "arguments": "{}"}}],
        },
        {
            "role": "assistant",
            "content": "x",
            "tool_calls": [{"id": "call_1", "function": {"name": "x"}}],
        },
        {
            "role": "assistant",
            "content": "x",
            "tool_calls": [
                {
                    "id": "call_1",
                    "function": {"name": "x", "arguments": {"not": "str"}},
                }
            ],
        },
    ],
)
async def test_rejects_invalid_tool_call_payloads(message: dict[str, object]) -> None:
    payload = completion("x")
    payload["choices"] = [
        {
            "index": 0,
            "message": message,
            "finish_reason": "tool_calls",
        }
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleLlmProvider(
            api_base="https://api.example.com/v1",
            api_key="sk-custom-key",
            model="my-model",
            client=client,
            is_official=False,
        )
        with pytest.raises(LlmPermanentError, match="响应格式无效"):
            await provider.chat(
                feature="assistant",
                messages=(LlmMessage("user", "test"),),
                temperature=0.2,
                response_format=None,
                timeout_seconds=5.0,
            )
