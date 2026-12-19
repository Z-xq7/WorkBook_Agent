"""按运行配置创建 LLM 适配器。"""

from __future__ import annotations

from app.application.llm_ports import LlmProvider
from app.core.config import Settings
from app.infrastructure.deterministic_llm import DeterministicLlmProvider
from app.infrastructure.openai_compatible_llm import OpenAICompatibleLlmProvider


def create_llm_provider(settings: Settings) -> LlmProvider:
    if settings.llm_provider == "deterministic_fake":
        return DeterministicLlmProvider(settings)
    return OpenAICompatibleLlmProvider(settings)
