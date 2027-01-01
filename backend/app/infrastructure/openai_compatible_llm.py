"""OpenAI 兼容 Chat Completions 适配器（官方 DeepSeek 与用户自定义接口）。"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx
from pydantic import SecretStr

from app.application.llm_ports import (
    LlmMessage,
    LlmPermanentError,
    LlmResult,
    LlmStreamChunk,
    LlmToolCall,
    LlmTransientError,
    LlmUsage,
)
from app.core.config import Settings

MAX_RESPONSE_BYTES = 1_048_576


@dataclass(frozen=True, slots=True)
class _ParsedStreamChunk:
    text: str
    tool_calls: tuple[dict[str, object], ...]
    usage: LlmUsage | None
    model: str | None
    request_id: str | None


class OpenAICompatibleLlmProvider:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        client: httpx.AsyncClient | None = None,
        api_base: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float | None = None,
        is_official: bool | None = None,
        max_concurrency: int | None = None,
    ) -> None:
        self._settings = settings
        if api_base is None:
            if settings is None:
                raise ValueError("api_base is required without settings")
            api_base = settings.llm_api_base
        if api_key is None:
            api_key = self._settings_api_key()
        if model is None:
            if settings is None:
                raise ValueError("model is required without settings")
            model = settings.llm_model
        if timeout_seconds is None:
            timeout_seconds = settings.llm_timeout_seconds if settings is not None else 30.0
        self._api_base = api_base.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._is_official = bool(settings is not None) if is_official is None else is_official
        self._owns_client = client is None
        if client is None:
            if self._is_official:
                self._client = httpx.AsyncClient(
                    timeout=timeout_seconds,
                    follow_redirects=False,
                )
            else:
                self._client = httpx.AsyncClient(
                    timeout=timeout_seconds,
                    follow_redirects=False,
                    trust_env=False,
                )
        else:
            self._client = client
        concurrency = (
            max_concurrency
            if max_concurrency is not None
            else (settings.llm_max_concurrency if settings is not None else 2)
        )
        self._semaphore = asyncio.Semaphore(max(1, concurrency))

    def _settings_api_key(self) -> str:
        if self._settings is None:
            return ""
        configured = self._settings.llm_api_key
        return (
            configured.get_secret_value()
            if isinstance(configured, SecretStr)
            else str(configured or "")
        )

    def _request_payload(
        self,
        *,
        messages: tuple[LlmMessage, ...],
        temperature: float,
        response_format: dict[str, object] | None,
        tools: tuple[dict[str, object], ...] | None,
        tool_choice: str | dict[str, object] | None,
        max_tokens: int | None,
    ) -> dict[str, object]:
        payload: dict[str, object] = {
            "model": self._model,
            "messages": [self._message_payload(message) for message in messages],
            "temperature": temperature,
        }
        if self._is_official:
            payload["thinking"] = {"type": "disabled"}
        if response_format is not None:
            payload["response_format"] = response_format
        if tools is not None:
            payload["tools"] = list(tools)
        if tool_choice is not None:
            payload["tool_choice"] = tool_choice
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        return payload

    @staticmethod
    def _raise_for_status(status_code: int) -> None:
        if status_code == 429:
            raise LlmTransientError("LLM 服务请求限流")
        if status_code >= 500:
            raise LlmTransientError("LLM 服务暂时不可用")
        if status_code >= 400:
            raise LlmPermanentError("LLM 服务拒绝请求，请检查模型配置")

    async def chat(
        self,
        *,
        feature: str,
        messages: tuple[LlmMessage, ...],
        temperature: float,
        response_format: dict[str, object] | None,
        timeout_seconds: float,
        tools: tuple[dict[str, object], ...] | None = None,
        tool_choice: str | dict[str, object] | None = None,
        max_tokens: int | None = None,
    ) -> LlmResult:
        del feature
        if not self._api_key:
            raise LlmPermanentError("未配置 LLM API 密钥")
        payload = self._request_payload(
            messages=messages,
            temperature=temperature,
            response_format=response_format,
            tools=tools,
            tool_choice=tool_choice,
            max_tokens=max_tokens,
        )

        async with self._semaphore:
            started = time.perf_counter()
            try:
                async with self._client.stream(
                    "POST",
                    f"{self._api_base}/chat/completions",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json=payload,
                    timeout=timeout_seconds,
                ) as response:
                    status_code = response.status_code
                    chunks: list[bytes] = []
                    size = 0
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > MAX_RESPONSE_BYTES:
                            raise LlmPermanentError("模型响应内容过大")
                        chunks.append(chunk)
            except LlmPermanentError:
                raise
            except httpx.TimeoutException:
                raise LlmTransientError("LLM 请求超时") from None
            except httpx.HTTPError:
                raise LlmTransientError("LLM 网络请求失败") from None
        latency_ms = max(0, round((time.perf_counter() - started) * 1000))

        self._raise_for_status(status_code)
        try:
            body = json.loads(b"".join(chunks).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise LlmPermanentError("LLM 响应格式无效") from None
        try:
            if not isinstance(body, dict):
                raise ValueError("响应必须是对象")
            choices = body.get("choices")
            if not isinstance(choices, list) or not choices:
                raise ValueError("缺少模型输出")
            first = choices[0]
            if not isinstance(first, dict):
                raise ValueError("模型输出结构无效")
            message = first.get("message")
            if not isinstance(message, dict):
                raise ValueError("缺少 assistant 消息")
            tool_calls = self._parse_tool_calls(message.get("tool_calls"))
            content = message.get("content")
            if content is None:
                if not tool_calls:
                    raise ValueError("模型文本无效")
                content = ""
            if not isinstance(content, str):
                raise ValueError("模型文本无效")
            usage = self._parse_usage(body.get("usage"))
            response_model = body.get("model")
            if response_model is not None and not isinstance(response_model, str):
                raise ValueError("模型标识无效")
            request_id = body.get("id")
            if request_id is not None and not isinstance(request_id, str):
                raise ValueError("响应标识无效")
        except (ValueError, TypeError, KeyError):
            raise LlmPermanentError("LLM 响应格式无效") from None

        return LlmResult(
            text=content,
            model=response_model or self._model,
            usage=usage,
            latency_ms=latency_ms,
            provider_request_id=request_id,
            tool_calls=tool_calls,
        )

    async def chat_stream(
        self,
        *,
        feature: str,
        messages: tuple[LlmMessage, ...],
        temperature: float,
        response_format: dict[str, object] | None,
        timeout_seconds: float,
        tools: tuple[dict[str, object], ...] | None = None,
        tool_choice: str | dict[str, object] | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[LlmStreamChunk]:
        """以 stream=true 请求并逐段产出文本增量；终止块携带完整结果与用量。"""

        del feature
        if not self._api_key:
            raise LlmPermanentError("未配置 LLM API 密钥")
        payload = self._request_payload(
            messages=messages,
            temperature=temperature,
            response_format=response_format,
            tools=tools,
            tool_choice=tool_choice,
            max_tokens=max_tokens,
        )
        payload["stream"] = True
        if self._is_official:
            payload["stream_options"] = {"include_usage": True}

        async with self._semaphore:
            started = time.perf_counter()
            text_parts: list[str] = []
            tool_parts: dict[int, dict[str, str]] = {}
            usage: LlmUsage | None = None
            response_model: str | None = None
            request_id: str | None = None
            size = 0
            try:
                async with self._client.stream(
                    "POST",
                    f"{self._api_base}/chat/completions",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json=payload,
                    timeout=timeout_seconds,
                ) as response:
                    if response.status_code >= 400:
                        await response.aread()
                        self._raise_for_status(response.status_code)
                    async for line in response.aiter_lines():
                        size += len(line.encode("utf-8"))
                        if size > MAX_RESPONSE_BYTES:
                            raise LlmPermanentError("模型响应内容过大")
                        stripped = line.strip()
                        if not stripped.startswith("data:"):
                            continue
                        data = stripped[5:].strip()
                        if data == "[DONE]":
                            break
                        chunk = self._parse_stream_chunk(data)
                        if chunk.model:
                            response_model = chunk.model
                        if chunk.request_id:
                            request_id = chunk.request_id
                        if chunk.usage is not None:
                            usage = chunk.usage
                        if chunk.text:
                            text_parts.append(chunk.text)
                            yield LlmStreamChunk(delta=chunk.text)
                        for item in chunk.tool_calls:
                            self._merge_tool_call(tool_parts, item)
            except (LlmPermanentError, LlmTransientError):
                raise
            except httpx.TimeoutException:
                raise LlmTransientError("LLM 请求超时") from None
            except httpx.HTTPError:
                raise LlmTransientError("LLM 网络请求失败") from None
        latency_ms = max(0, round((time.perf_counter() - started) * 1000))
        try:
            tool_calls = self._assemble_tool_calls(tool_parts)
        except (ValueError, KeyError):
            raise LlmPermanentError("LLM 响应格式无效") from None
        text = "".join(text_parts)
        if not text and not tool_calls:
            raise LlmPermanentError("LLM 响应格式无效")
        yield LlmStreamChunk(
            result=LlmResult(
                text=text,
                model=response_model or self._model,
                usage=usage,
                latency_ms=latency_ms,
                provider_request_id=request_id,
                tool_calls=tool_calls,
            )
        )

    def _parse_stream_chunk(self, data: str) -> _ParsedStreamChunk:
        try:
            body = json.loads(data)
        except json.JSONDecodeError:
            raise LlmPermanentError("LLM 响应格式无效") from None
        try:
            if not isinstance(body, dict):
                raise ValueError("分片必须是对象")
            choices = body.get("choices")
            text = ""
            tool_items: list[dict[str, object]] = []
            if isinstance(choices, list) and choices:
                first = choices[0]
                if not isinstance(first, dict):
                    raise ValueError("分片结构无效")
                delta = first.get("delta")
                if isinstance(delta, dict):
                    content = delta.get("content")
                    if content is not None and not isinstance(content, str):
                        raise ValueError("模型文本无效")
                    text = content or ""
                    raw_calls = delta.get("tool_calls")
                    if raw_calls is not None:
                        if not isinstance(raw_calls, list):
                            raise ValueError("tool_calls 无效")
                        for item in raw_calls:
                            if not isinstance(item, dict):
                                raise ValueError("tool_call 无效")
                            tool_items.append(item)
            usage = self._parse_usage(body.get("usage"))
            model = body.get("model")
            if model is not None and not isinstance(model, str):
                raise ValueError("模型标识无效")
            request_id = body.get("id")
            if request_id is not None and not isinstance(request_id, str):
                raise ValueError("响应标识无效")
        except (ValueError, TypeError, KeyError):
            raise LlmPermanentError("LLM 响应格式无效") from None
        return _ParsedStreamChunk(
            text=text,
            tool_calls=tuple(tool_items),
            usage=usage,
            model=model,
            request_id=request_id,
        )

    @staticmethod
    def _merge_tool_call(
        target: dict[int, dict[str, str]], item: dict[str, object]
    ) -> None:
        raw_index = item.get("index", 0)
        if isinstance(raw_index, bool) or not isinstance(raw_index, int):
            raise LlmPermanentError("LLM 响应格式无效")
        entry = target.setdefault(
            raw_index, {"id": "", "name": "", "arguments": ""}
        )
        call_id = item.get("id")
        if isinstance(call_id, str) and call_id:
            entry["id"] = call_id
        function = item.get("function")
        if isinstance(function, dict):
            name = function.get("name")
            if isinstance(name, str) and name:
                entry["name"] = name
            arguments = function.get("arguments")
            if isinstance(arguments, str):
                entry["arguments"] += arguments

    @staticmethod
    def _assemble_tool_calls(
        parts: dict[int, dict[str, str]],
    ) -> tuple[LlmToolCall, ...]:
        calls: list[LlmToolCall] = []
        for index in sorted(parts):
            entry = parts[index]
            call_id = entry["id"].strip()
            name = entry["name"].strip()
            if not call_id or len(call_id) > 128 or not name or len(name) > 64:
                raise ValueError("tool_call 无效")
            calls.append(
                LlmToolCall(id=call_id, name=name, arguments=entry["arguments"])
            )
        return tuple(calls)

    @staticmethod
    def _message_payload(message: LlmMessage) -> dict[str, object]:
        payload: dict[str, object] = {
            "role": message.role,
            "content": message.content,
        }
        if message.role == "tool" and message.tool_call_id is not None:
            payload["tool_call_id"] = message.tool_call_id
        if message.tool_calls:
            payload["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": call.arguments},
                }
                for call in message.tool_calls
            ]
        return payload

    @staticmethod
    def _parse_tool_calls(value: object) -> tuple[LlmToolCall, ...]:
        if value is None:
            return ()
        if not isinstance(value, list):
            raise ValueError("tool_calls 无效")
        parsed: list[LlmToolCall] = []
        for entry in value:
            if not isinstance(entry, dict):
                raise ValueError("tool_call 无效")
            call_id = entry.get("id")
            function = entry.get("function")
            if not isinstance(call_id, str) or not call_id.strip():
                raise ValueError("tool_call id 无效")
            if len(call_id) > 128 or not isinstance(function, dict):
                raise ValueError("tool_call function 无效")
            name = function.get("name")
            arguments = function.get("arguments")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("tool_call name 无效")
            if len(name) > 64 or not isinstance(arguments, str):
                raise ValueError("tool_call arguments 无效")
            parsed.append(LlmToolCall(id=call_id, name=name, arguments=arguments))
        return tuple(parsed)

    @staticmethod
    def _parse_usage(value: object) -> LlmUsage | None:
        if value is None:
            return None
        if not isinstance(value, dict):
            raise ValueError("usage 无效")
        input_tokens = value.get("prompt_tokens")
        output_tokens = value.get("completion_tokens")
        if (
            isinstance(input_tokens, bool)
            or not isinstance(input_tokens, int)
            or input_tokens < 0
            or isinstance(output_tokens, bool)
            or not isinstance(output_tokens, int)
            or output_tokens < 0
        ):
            raise ValueError("token 用量无效")

        cached: object = value.get("prompt_cache_hit_tokens", 0)
        details = value.get("prompt_tokens_details")
        if isinstance(details, dict) and "cached_tokens" in details:
            cached = details["cached_tokens"]
        if (
            isinstance(cached, bool)
            or not isinstance(cached, int)
            or cached < 0
            or cached > input_tokens
        ):
            raise ValueError("缓存 token 用量无效")
        return LlmUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached,
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()
