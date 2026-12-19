"""DeepSeek Flash 的 OpenAI 兼容 Chat Completions 适配器。"""

from __future__ import annotations

import asyncio
import time

import httpx
from pydantic import SecretStr

from app.application.llm_ports import (
    LlmMessage,
    LlmPermanentError,
    LlmResult,
    LlmTransientError,
    LlmUsage,
)
from app.core.config import Settings


class OpenAICompatibleLlmProvider:
    def __init__(
        self,
        settings: Settings,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url=settings.llm_api_base.rstrip("/"),
            timeout=settings.llm_timeout_seconds,
        )
        self._semaphore = asyncio.Semaphore(settings.llm_max_concurrency)

    async def chat(
        self,
        *,
        feature: str,
        messages: tuple[LlmMessage, ...],
        temperature: float,
        response_format: dict[str, object] | None,
        timeout_seconds: float,
    ) -> LlmResult:
        del feature
        raw_key = self._api_key()
        payload: dict[str, object] = {
            "model": "deepseek-flash",
            "messages": [
                {"role": message.role, "content": message.content}
                for message in messages
            ],
            "temperature": temperature,
            "thinking": {"type": "disabled"},
        }
        if response_format is not None:
            payload["response_format"] = response_format

        async with self._semaphore:
            started = time.perf_counter()
            try:
                response = await self._client.post(
                    f"{self._settings.llm_api_base.rstrip('/')}/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json=payload,
                    timeout=timeout_seconds,
                )
            except httpx.TimeoutException:
                raise LlmTransientError("LLM 请求超时") from None
            except httpx.HTTPError:
                raise LlmTransientError("LLM 网络请求失败") from None
        latency_ms = max(0, round((time.perf_counter() - started) * 1000))

        if response.status_code == 429 or response.status_code >= 500:
            raise LlmTransientError("LLM 服务暂时不可用")
        if response.status_code >= 400:
            raise LlmPermanentError("LLM 服务拒绝请求，请检查模型配置")
        try:
            body = response.json()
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
            content = message.get("content")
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
            model=response_model or self._settings.llm_model,
            usage=usage,
            latency_ms=latency_ms,
            provider_request_id=request_id,
        )

    def _api_key(self) -> str:
        configured = self._settings.llm_api_key
        raw_key = (
            configured.get_secret_value()
            if isinstance(configured, SecretStr)
            else str(configured or "")
        )
        if not raw_key:
            raise LlmPermanentError("未配置 LLM API 密钥")
        return raw_key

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
