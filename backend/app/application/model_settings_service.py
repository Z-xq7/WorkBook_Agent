"""用户自定义模型配置读写与测试连接用例。"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.auth_ports import Clock
from app.application.llm_ports import (
    LlmMessage,
    LlmPermanentError,
    LlmServiceError,
    LlmTransientError,
)
from app.core.config import Settings
from app.domain.model_settings import (
    CustomModelUnavailable,
    ModelScope,
    ModelSettingsIncomplete,
    ModelSettingsInvalid,
    ModelSettingView,
    ModelSource,
    ModelTestRateLimited,
    normalize_api_base,
    normalize_api_key,
    normalize_model_name,
    validate_public_host,
)
from app.infrastructure.model_crypto import decrypt_api_key, encrypt_api_key
from app.infrastructure.model_settings_models import UserModelSettingRecord
from app.infrastructure.model_settings_store import SqlAlchemyUserModelSettingsStore
from app.infrastructure.openai_compatible_llm import OpenAICompatibleLlmProvider


@dataclass(frozen=True, slots=True)
class ModelTestResult:
    ok: bool
    message: str
    model: str | None = None
    latency_ms: int | None = None

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {"ok": self.ok, "message": self.message}
        if self.model is not None:
            payload["model"] = self.model
        if self.latency_ms is not None:
            payload["latency_ms"] = self.latency_ms
        return payload


class ModelSettingsService:
    def __init__(
        self,
        *,
        settings: Settings,
        store: SqlAlchemyUserModelSettingsStore,
        clock: Clock,
        sessions: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self._settings = settings
        self._store = store
        self._clock = clock
        self._sessions = sessions

    def _official_model(self, scope: ModelScope) -> str:
        if scope is ModelScope.ASSISTANT:
            return self._settings.assistant_llm_model
        return self._settings.llm_model

    def _view(
        self,
        scope: ModelScope,
        record: UserModelSettingRecord | None,
    ) -> ModelSettingView:
        complete = bool(
            record is not None
            and record.api_base
            and record.model
            and record.api_key_ciphertext is not None
        )
        custom = bool(record is not None and record.enabled and complete)
        return ModelSettingView(
            scope=scope,
            enabled=bool(record.enabled) if record is not None else False,
            api_base=record.api_base if record is not None else None,
            model=record.model if record is not None else None,
            api_key_configured=bool(
                record is not None and record.api_key_ciphertext is not None
            ),
            last_tested_at=record.last_tested_at if record is not None else None,
            updated_at=record.updated_at if record is not None else None,
            effective=ModelSource.CUSTOM if custom else ModelSource.OFFICIAL,
            effective_model=(
                str(record.model) if custom and record is not None else self._official_model(scope)
            ),
        )

    async def list_views(self, user_id: UUID) -> dict[ModelScope, ModelSettingView]:
        records = {
            record.scope: record
            for record in await self._store.list_records(user_id)
        }
        return {
            scope: self._view(scope, records.get(scope.value))
            for scope in ModelScope
        }

    async def get_view(self, user_id: UUID, scope: ModelScope) -> ModelSettingView:
        return self._view(scope, await self._store.get_record(user_id, scope))

    async def update(
        self,
        *,
        user_id: UUID,
        scope: ModelScope,
        enabled: bool,
        api_base: str | None,
        model: str | None,
        api_key: str | None,
    ) -> ModelSettingView:
        existing = await self._store.get_record(user_id, scope)
        new_base = existing.api_base if existing is not None else None
        new_model = existing.model if existing is not None else None
        cipher = existing.api_key_ciphertext if existing is not None else None
        reset_tested = False
        if api_base is not None and api_base.strip():
            normalized_base = normalize_api_base(api_base)
            reset_tested = reset_tested or normalized_base != new_base
            new_base = normalized_base
        if model is not None and model.strip():
            normalized_model = normalize_model_name(model)
            reset_tested = reset_tested or normalized_model != new_model
            new_model = normalized_model
        if api_key is not None and api_key.strip():
            raw_key = normalize_api_key(api_key)
            cipher = encrypt_api_key(self._settings, raw_key)
            reset_tested = True
        if enabled and (not new_base or not new_model or cipher is None):
            raise ModelSettingsInvalid(
                "启用自定义模型需要填写接口地址、模型名与 API Key"
            )
        now = self._clock.now()
        record = await self._store.save_record(
            user_id=user_id,
            scope=scope,
            enabled=enabled,
            api_base=new_base,
            model=new_model,
            api_key_ciphertext=cipher,
            now=now,
            reset_tested=reset_tested,
        )
        return self._view(scope, record)

    async def delete(self, user_id: UUID, scope: ModelScope) -> None:
        await self._store.delete_record(user_id, scope)

    async def test_connection(self, user_id: UUID, scope: ModelScope) -> ModelTestResult:
        record = await self._store.get_record(user_id, scope)
        if (
            record is None
            or not record.api_base
            or not record.model
            or record.api_key_ciphertext is None
        ):
            raise ModelSettingsIncomplete("请先保存完整的自定义模型配置")
        record_id = record.id
        api_base = record.api_base
        model_name = record.model
        ciphertext = record.api_key_ciphertext
        now = self._clock.now()
        since = now - timedelta(seconds=60)
        attempts = await self._store.count_test_attempts(user_id, since)
        if attempts >= self._settings.model_test_rate_limit_per_minute:
            limit = self._settings.model_test_rate_limit_per_minute
            raise ModelTestRateLimited(
                f"测试连接过于频繁，请稍后再试（每分钟最多 {limit} 次）"
            )
        if self._settings.llm_provider == "deterministic_fake":
            await self._store.record_test_usage(
                user_id=user_id,
                model=model_name,
                input_tokens=0,
                output_tokens=0,
                latency_ms=0,
                status="success",
                error_code=None,
                now=now,
            )
            await self._store.mark_tested(record_id, now)
            return ModelTestResult(
                ok=True,
                message="测试环境已完成配置校验",
                model=model_name,
                latency_ms=0,
            )
        try:
            api_key = decrypt_api_key(self._settings, ciphertext)
        except CustomModelUnavailable:
            return ModelTestResult(ok=False, message="自定义模型配置无法解密，请重新保存 API Key")
        try:
            host = urlsplit(api_base).hostname or ""
            await asyncio.to_thread(validate_public_host, host)
        except ModelSettingsInvalid as error:
            return ModelTestResult(ok=False, message=str(error))
        provider = OpenAICompatibleLlmProvider(
            api_base=api_base,
            api_key=api_key,
            model=model_name,
            timeout_seconds=min(15.0, self._settings.assistant_llm_timeout_seconds),
            is_official=False,
        )
        started = time.perf_counter()
        try:
            result = await provider.chat(
                feature="model_test",
                messages=(LlmMessage("user", "ping"),),
                temperature=0.0,
                response_format=None,
                timeout_seconds=15.0,
                max_tokens=8,
            )
        except LlmServiceError as error:
            latency_ms = max(0, round((time.perf_counter() - started) * 1000))
            await self._record_test_failure(
                user_id, model_name, latency_ms, error, now
            )
            return ModelTestResult(ok=False, message=_test_failure_message(error))
        except Exception:
            latency_ms = max(0, round((time.perf_counter() - started) * 1000))
            await self._store.record_test_usage(
                user_id=user_id,
                model=model_name,
                input_tokens=0,
                output_tokens=0,
                latency_ms=latency_ms,
                status="failed",
                error_code="MODEL_TEST_FAILED",
                now=now,
            )
            return ModelTestResult(ok=False, message="模型服务连接失败，请检查接口地址与网络")
        finally:
            await provider.close()
        usage = result.usage
        await self._store.record_test_usage(
            user_id=user_id,
            model=model_name,
            input_tokens=usage.input_tokens if usage is not None else 0,
            output_tokens=usage.output_tokens if usage is not None else 0,
            latency_ms=result.latency_ms,
            status="success",
            error_code=None,
            now=now,
        )
        await self._store.mark_tested(record_id, now)
        return ModelTestResult(
            ok=True,
            message="连接成功",
            model=result.model or model_name,
            latency_ms=result.latency_ms,
        )

    async def _record_test_failure(
        self,
        user_id: UUID,
        model_name: str,
        latency_ms: int,
        error: LlmServiceError,
        now: datetime,
    ) -> None:
        await self._store.record_test_usage(
            user_id=user_id,
            model=model_name,
            input_tokens=error.input_tokens,
            output_tokens=error.output_tokens,
            latency_ms=latency_ms,
            status="failed",
            error_code=error.code,
            now=now,
        )


def _test_failure_message(error: LlmServiceError) -> str:
    if isinstance(error, LlmTransientError):
        if "超时" in str(error):
            return "连接模型服务超时，请检查接口地址与网络"
        if "限流" in str(error):
            return "模型服务限流，请稍后重试"
        return "模型服务暂时不可用，请稍后重试"
    if isinstance(error, LlmPermanentError):
        text = str(error)
        if "响应格式" in text:
            return "模型服务响应格式无效"
        if "过大" in text:
            return "模型服务响应内容过大"
        if "密钥" in text:
            return "未配置有效的 API Key"
        return "密钥无效或接口地址、模型名不正确"
    return "模型服务连接失败，请检查接口地址与网络"
