"""按作用域与用户配置解析实际使用的模型 Provider。"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.llm_ports import LlmProvider
from app.core.config import Settings
from app.domain.model_settings import (
    CustomModelUnavailable,
    ModelScope,
    ModelSource,
    validate_public_host,
)
from app.infrastructure.deterministic_llm import DeterministicLlmProvider
from app.infrastructure.model_settings_store import SqlAlchemyUserModelSettingsStore
from app.infrastructure.openai_compatible_llm import OpenAICompatibleLlmProvider


@dataclass(frozen=True, slots=True)
class ResolvedLlm:
    provider: LlmProvider
    source: ModelSource
    model: str
    owns_provider: bool
    input_price_yuan_per_million: float
    output_price_yuan_per_million: float
    timeout_seconds: float
    max_transient_retries: int

    async def close(self) -> None:
        if self.owns_provider:
            await self.provider.close()


async def resolve_generation_llm(
    *,
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    user_id: UUID,
    shared_llm: LlmProvider,
) -> ResolvedLlm:
    async with sessions() as session:
        credentials = await SqlAlchemyUserModelSettingsStore(session).enabled_credentials(
            user_id, ModelScope.GENERATION, settings
        )
    if credentials is None:
        return ResolvedLlm(
            provider=shared_llm,
            source=ModelSource.OFFICIAL,
            model=settings.llm_model,
            owns_provider=False,
            input_price_yuan_per_million=settings.llm_input_price_yuan_per_million,
            output_price_yuan_per_million=settings.llm_output_price_yuan_per_million,
            timeout_seconds=settings.llm_question_timeout_seconds,
            max_transient_retries=settings.llm_max_transient_retries,
        )
    if settings.llm_provider == "deterministic_fake":
        return ResolvedLlm(
            provider=DeterministicLlmProvider(settings),
            source=ModelSource.CUSTOM,
            model=credentials.model,
            owns_provider=True,
            input_price_yuan_per_million=0.0,
            output_price_yuan_per_million=0.0,
            timeout_seconds=settings.llm_question_timeout_seconds,
            max_transient_retries=settings.llm_max_transient_retries,
        )
    host = urlsplit(credentials.api_base).hostname or ""
    await asyncio.to_thread(validate_public_host, host)
    provider = OpenAICompatibleLlmProvider(
        api_base=credentials.api_base,
        api_key=credentials.api_key,
        model=credentials.model,
        timeout_seconds=settings.llm_timeout_seconds,
        is_official=False,
    )
    return ResolvedLlm(
        provider=provider,
        source=ModelSource.CUSTOM,
        model=credentials.model,
        owns_provider=True,
        input_price_yuan_per_million=0.0,
        output_price_yuan_per_million=0.0,
        timeout_seconds=settings.llm_question_timeout_seconds,
        max_transient_retries=settings.llm_max_transient_retries,
    )


async def resolve_assistant_llm(
    *,
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    user_id: UUID,
    prefer_source: ModelSource | None = None,
) -> ResolvedLlm:
    """解析助手使用的模型；传入 prefer_source 时按本次消息选择覆盖默认启用开关。"""

    async with sessions() as session:
        store = SqlAlchemyUserModelSettingsStore(session)
        if prefer_source is ModelSource.OFFICIAL:
            credentials = None
        else:
            credentials = await store.enabled_credentials(
                user_id,
                ModelScope.ASSISTANT,
                settings,
                require_enabled=prefer_source is None,
            )
    if prefer_source is ModelSource.CUSTOM and credentials is None:
        raise CustomModelUnavailable("自定义模型尚未配置")
    if credentials is None:
        if settings.llm_provider == "deterministic_fake":
            provider: LlmProvider = DeterministicLlmProvider(settings)
        else:
            configured_key = settings.assistant_llm_api_key
            provider = OpenAICompatibleLlmProvider(
                api_base=settings.assistant_llm_api_base,
                api_key=(
                    configured_key.get_secret_value()
                    if configured_key is not None
                    else ""
                ),
                model=settings.assistant_llm_model,
                timeout_seconds=settings.assistant_llm_timeout_seconds,
                is_official=True,
                max_concurrency=settings.llm_max_concurrency,
            )
        return ResolvedLlm(
            provider=provider,
            source=ModelSource.OFFICIAL,
            model=settings.assistant_llm_model,
            owns_provider=True,
            input_price_yuan_per_million=settings.llm_input_price_yuan_per_million,
            output_price_yuan_per_million=settings.llm_output_price_yuan_per_million,
            timeout_seconds=settings.assistant_llm_timeout_seconds,
            max_transient_retries=settings.llm_max_transient_retries,
        )
    if settings.llm_provider == "deterministic_fake":
        return ResolvedLlm(
            provider=DeterministicLlmProvider(settings),
            source=ModelSource.CUSTOM,
            model=credentials.model,
            owns_provider=True,
            input_price_yuan_per_million=0.0,
            output_price_yuan_per_million=0.0,
            timeout_seconds=settings.assistant_llm_timeout_seconds,
            max_transient_retries=settings.llm_max_transient_retries,
        )
    host = urlsplit(credentials.api_base).hostname or ""
    await asyncio.to_thread(validate_public_host, host)
    provider = OpenAICompatibleLlmProvider(
        api_base=credentials.api_base,
        api_key=credentials.api_key,
        model=credentials.model,
        timeout_seconds=settings.assistant_llm_timeout_seconds,
        is_official=False,
    )
    return ResolvedLlm(
        provider=provider,
        source=ModelSource.CUSTOM,
        model=credentials.model,
        owns_provider=True,
        input_price_yuan_per_million=0.0,
        output_price_yuan_per_million=0.0,
        timeout_seconds=settings.assistant_llm_timeout_seconds,
        max_transient_retries=settings.llm_max_transient_retries,
    )
