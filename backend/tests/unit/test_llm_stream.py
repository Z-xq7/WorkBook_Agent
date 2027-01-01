"""模型流式接口单测：OpenAI 兼容 SSE 聚合与确定性伪流式。"""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import SecretStr

from app.application.llm_ports import (
    LlmMessage,
    LlmPermanentError,
    LlmResult,
    LlmStreamChunk,
    LlmTransientError,
    stream_provider,
)
from app.core.config import Settings
from app.infrastructure.deterministic_llm import (
    STREAM_CHUNK_CHARS,
    DeterministicLlmProvider,
)
from app.infrastructure.openai_compatible_llm import OpenAICompatibleLlmProvider


def _settings() -> Settings:
    return Settings.load().model_copy(
        update={
            "app_env": "test",
            "llm_provider": "deepseek_flash",
            "llm_api_base": "https://api.deepseek.com",
            "llm_api_key": SecretStr("secret-deepseek-key"),
            "llm_model": "deepseek-flash",
            "assistant_llm_model": "deepseek-flash",
        }
    )


def _sse(*payloads: object) -> bytes:
    lines: list[str] = []
    for payload in payloads:
        if isinstance(payload, str):
            lines.append(payload)
        else:
            lines.append(json.dumps(payload, ensure_ascii=False))
    lines.append("[DONE]")
    return ("\n\n".join(f"data: {line}" for line in lines) + "\n\n").encode("utf-8")


def _delta(
    content: str | None = None,
    tool_calls: list[dict[str, object]] | None = None,
    *,
    usage: dict[str, object] | None = None,
    model: str = "deepseek-flash",
    chunk_id: str = "chatcmpl-stream-1",
) -> dict[str, object]:
    delta: dict[str, object] = {"role": "assistant"}
    if content is not None:
        delta["content"] = content
    if tool_calls is not None:
        delta["tool_calls"] = tool_calls
    body: dict[str, object] = {
        "id": chunk_id,
        "model": model,
        "choices": [{"index": 0, "delta": delta, "finish_reason": None}],
    }
    if usage is not None:
        body["usage"] = usage
    return body


async def _collect(
    provider: OpenAICompatibleLlmProvider,
    *,
    tools: tuple[dict[str, object], ...] | None = None,
) -> list[LlmStreamChunk]:
    chunks: list[LlmStreamChunk] = []
    async for chunk in provider.chat_stream(
        feature="assistant",
        messages=(LlmMessage("user", "你好"),),
        temperature=0.2,
        response_format=None,
        timeout_seconds=8.0,
        tools=tools,
        tool_choice="auto",
    ):
        chunks.append(chunk)
    return chunks


@pytest.mark.asyncio
async def test_openai_stream_emits_text_deltas_and_final_usage() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["json"] = json.loads(request.content)
        return httpx.Response(
            200,
            content=_sse(
                _delta("你"),
                _delta("好，"),
                _delta("世界"),
                {
                    "id": "chatcmpl-stream-1",
                    "model": "deepseek-flash",
                    "choices": [],
                    "usage": {
                        "prompt_tokens": 12,
                        "completion_tokens": 5,
                        "prompt_cache_hit_tokens": 2,
                    },
                },
            ),
            headers={"content-type": "text/event-stream"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleLlmProvider(_settings(), client=client)
        chunks = await _collect(provider)

    payload = seen["json"]
    assert isinstance(payload, dict)
    assert payload["stream"] is True
    assert payload["stream_options"] == {"include_usage": True}
    assert [chunk.delta for chunk in chunks[:-1]] == ["你", "好，", "世界"]
    final = chunks[-1].result
    assert isinstance(final, LlmResult)
    assert final.text == "你好，世界"
    assert final.model == "deepseek-flash"
    assert final.provider_request_id == "chatcmpl-stream-1"
    assert final.usage is not None
    assert final.usage.input_tokens == 12
    assert final.usage.output_tokens == 5
    assert final.usage.cached_input_tokens == 2
    assert final.tool_calls == ()


@pytest.mark.asyncio
async def test_openai_stream_aggregates_tool_call_fragments() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["tools"]
        return httpx.Response(
            200,
            content=_sse(
                _delta(
                    tool_calls=[
                        {
                            "index": 0,
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "query_learning_state", "arguments": "{"},
                        }
                    ]
                ),
                _delta(
                    tool_calls=[
                        {
                            "index": 0,
                            "function": {
                                "name": "",
                                "arguments": '"subject_code":"python"}',
                            },
                        }
                    ]
                ),
                _delta("", usage={"prompt_tokens": 30, "completion_tokens": 9}),
            ),
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleLlmProvider(_settings(), client=client)
        chunks: list[LlmStreamChunk] = []
        async for chunk in provider.chat_stream(
            feature="assistant",
            messages=(LlmMessage("user", "查学情"),),
            temperature=0.2,
            response_format=None,
            timeout_seconds=8.0,
            tools=({"type": "function", "function": {"name": "query_learning_state"}},),
            tool_choice="auto",
        ):
            chunks.append(chunk)

    assert [chunk.delta for chunk in chunks[:-1]] == []
    final = chunks[-1].result
    assert isinstance(final, LlmResult)
    assert final.text == ""
    assert len(final.tool_calls) == 1
    call = final.tool_calls[0]
    assert call.id == "call_1"
    assert call.name == "query_learning_state"
    assert call.arguments == '{"subject_code":"python"}'
    assert final.usage is not None
    assert final.usage.output_tokens == 9


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "error_type"),
    [
        (429, LlmTransientError),
        (503, LlmTransientError),
        (401, LlmPermanentError),
    ],
)
async def test_openai_stream_maps_http_errors(
    status: int, error_type: type[Exception]
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": "x"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleLlmProvider(_settings(), client=client)
        with pytest.raises(error_type):
            await _collect(provider)


@pytest.mark.asyncio
async def test_openai_stream_rejects_malformed_chunk() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=_sse("{bad json"))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleLlmProvider(_settings(), client=client)
        with pytest.raises(LlmPermanentError):
            await _collect(provider)


@pytest.mark.asyncio
async def test_deterministic_stream_matches_chat_text_in_chunks() -> None:
    provider = DeterministicLlmProvider(_settings())
    messages = (
        LlmMessage("system", "assistant.system.v2"),
        LlmMessage("user", "你可以帮我做什么"),
    )
    direct = await provider.chat(
        feature="assistant",
        messages=messages,
        temperature=0.2,
        response_format=None,
        timeout_seconds=8.0,
    )
    chunks = [
        chunk
        async for chunk in provider.chat_stream(
            feature="assistant",
            messages=messages,
            temperature=0.2,
            response_format=None,
            timeout_seconds=8.0,
        )
    ]
    deltas = [chunk.delta for chunk in chunks[:-1]]
    assert len(deltas) > 1
    assert all(0 < len(item) <= STREAM_CHUNK_CHARS for item in deltas)
    assert "".join(deltas) == direct.text
    assert chunks[-1].result is not None
    assert chunks[-1].result.text == direct.text
    assert chunks[-1].result.usage == direct.usage


def test_stream_provider_detects_capability() -> None:
    class ChatOnly:
        async def chat(self, **kwargs: object) -> LlmResult:
            raise NotImplementedError

        async def close(self) -> None:
            return None

    class WithStream(ChatOnly):
        async def chat_stream(self, **kwargs: object) -> object:
            raise NotImplementedError

    assert stream_provider(ChatOnly()) is None  # type: ignore[arg-type]
    assert stream_provider(WithStream()) is not None  # type: ignore[arg-type]
