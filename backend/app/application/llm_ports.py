"""题目生成与后续 AI 功能使用的大语言模型端口。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol, cast


@dataclass(frozen=True, slots=True)
class LlmToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True, slots=True)
class LlmMessage:
    role: str
    content: str
    tool_call_id: str | None = None
    tool_calls: tuple[LlmToolCall, ...] = ()


@dataclass(frozen=True, slots=True)
class LlmUsage:
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int = 0


@dataclass(frozen=True, slots=True)
class LlmResult:
    text: str
    model: str
    usage: LlmUsage | None
    latency_ms: int
    provider_request_id: str | None = None
    tool_calls: tuple[LlmToolCall, ...] = ()


class LlmServiceError(Exception):
    code = "LLM_FAILURE"

    def __init__(
        self,
        message: str = "",
        *,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cached_input_tokens: int = 0,
    ) -> None:
        super().__init__(message)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cached_input_tokens = cached_input_tokens


class LlmTransientError(LlmServiceError):
    code = "LLM_TEMPORARY_FAILURE"


class LlmPermanentError(LlmServiceError):
    code = "LLM_PERMANENT_FAILURE"


class LlmProvider(Protocol):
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
    ) -> LlmResult: ...

    async def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class LlmStreamChunk:
    """流式输出分片：文本增量块只带 delta，终止块带完整 LlmResult。"""

    delta: str = ""
    result: LlmResult | None = None


class LlmStreamProvider(Protocol):
    def chat_stream(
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
    ) -> AsyncIterator[LlmStreamChunk]: ...


def stream_provider(provider: LlmProvider) -> LlmStreamProvider | None:
    """返回支持流式的 Provider；只实现 chat 的适配器返回 None（调用方退回整段输出）。"""

    if callable(getattr(provider, "chat_stream", None)):
        return cast(LlmStreamProvider, provider)
    return None
