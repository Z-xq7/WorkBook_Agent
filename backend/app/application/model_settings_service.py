"""用户自定义模型配置管理、用途分配与测试连接用例。"""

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
    MAX_USER_MODELS,
    CustomModelUnavailable,
    ModelAssignmentView,
    ModelConfigNotFound,
    ModelConfigView,
    ModelScope,
    ModelSettingsInvalid,
    ModelSettingsView,
    ModelSource,
    ModelTestRateLimited,
    normalize_api_base,
    normalize_api_key,
    normalize_config_name,
    normalize_model_name,
    validate_public_host,
)
from app.infrastructure.model_crypto import decrypt_api_key, encrypt_api_key
from app.infrastructure.model_settings_models import UserModelRecord
from app.infrastructure.model_settings_store import SqlAlchemyUserModelStore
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
        store: SqlAlchemyUserModelStore,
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

    def _config_view(self, record: UserModelRecord) -> ModelConfigView:
        return ModelConfigView(
            id=record.id,
            name=record.name,
            api_base=record.api_base,
            model=record.model,
            api_key_configured=True,
            last_tested_at=record.last_tested_at,
            updated_at=record.updated_at,
        )

    def _assignment_view(
        self,
        scope: ModelScope,
        model_id: UUID | None,
        record: UserModelRecord | None,
    ) -> ModelAssignmentView:
        custom = bool(model_id is not None and record is not None)
        return ModelAssignmentView(
            scope=scope,
            model_id=model_id if custom else None,
            model_name=record.name if custom and record is not None else None,
            effective=ModelSource.CUSTOM if custom else ModelSource.OFFICIAL,
            effective_model=(
                record.model
                if custom and record is not None
                else self._official_model(scope)
            ),
        )

    async def get_settings(self, user_id: UUID) -> ModelSettingsView:
        records = await self._store.list_models(user_id)
        assignment = await self._store.get_assignment(user_id)
        by_id = {record.id: record for record in records}
        assignments: dict[ModelScope, ModelAssignmentView] = {}
        for scope in ModelScope:
            model_id = None
            if assignment is not None:
                model_id = (
                    assignment.generation_model_id
                    if scope is ModelScope.GENERATION
                    else assignment.assistant_model_id
                )
            record = by_id.get(model_id) if model_id is not None else None
            assignments[scope] = self._assignment_view(scope, model_id, record)
        return ModelSettingsView(
            models=tuple(self._config_view(record) for record in records),
            limit=MAX_USER_MODELS,
            defaults={
                ModelScope.GENERATION: self._official_model(ModelScope.GENERATION),
                ModelScope.ASSISTANT: self._official_model(ModelScope.ASSISTANT),
            },
            assignments=assignments,
        )

    async def get_assignment_view(
        self, user_id: UUID, scope: ModelScope
    ) -> ModelAssignmentView:
        assignment = await self._store.get_assignment(user_id)
        model_id: UUID | None = None
        if assignment is not None:
            model_id = (
                assignment.generation_model_id
                if scope is ModelScope.GENERATION
                else assignment.assistant_model_id
            )
        record = (
            await self._store.get_model(user_id, model_id)
            if model_id is not None
            else None
        )
        return self._assignment_view(scope, model_id, record)

    async def _ensure_unique_name(
        self,
        user_id: UUID,
        name: str,
        *,
        exclude_id: UUID | None = None,
    ) -> None:
        records = await self._store.list_models(user_id)
        folded = name.casefold()
        for record in records:
            if exclude_id is not None and record.id == exclude_id:
                continue
            if record.name.casefold() == folded:
                raise ModelSettingsInvalid("模型名称已存在，请换一个名称")

    async def create_model(
        self,
        *,
        user_id: UUID,
        name: str,
        api_base: str,
        model: str,
        api_key: str,
    ) -> ModelConfigView:
        clean_name = normalize_config_name(name)
        normalized_base = normalize_api_base(api_base)
        normalized_model = normalize_model_name(model)
        raw_key = normalize_api_key(api_key)
        if await self._store.count_models(user_id) >= MAX_USER_MODELS:
            raise ModelSettingsInvalid(
                f"最多只能保存 {MAX_USER_MODELS} 个模型配置，请先删除不再使用的配置"
            )
        await self._ensure_unique_name(user_id, clean_name)
        record = await self._store.create_model(
            user_id=user_id,
            name=clean_name,
            api_base=normalized_base,
            model=normalized_model,
            api_key_ciphertext=encrypt_api_key(self._settings, raw_key),
            now=self._clock.now(),
        )
        return self._config_view(record)

    async def update_model(
        self,
        *,
        user_id: UUID,
        model_id: UUID,
        name: str | None,
        api_base: str | None,
        model: str | None,
        api_key: str | None,
    ) -> ModelConfigView:
        existing = await self._store.get_model(user_id, model_id)
        if existing is None:
            raise ModelConfigNotFound()
        new_name = existing.name
        new_base = existing.api_base
        new_model = existing.model
        cipher = existing.api_key_ciphertext
        reset_tested = False
        if name is not None and name.strip():
            normalized_name = normalize_config_name(name)
            await self._ensure_unique_name(
                user_id, normalized_name, exclude_id=model_id
            )
            reset_tested = reset_tested or normalized_name != new_name
            new_name = normalized_name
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
        updated = await self._store.update_model(
            user_id=user_id,
            model_id=model_id,
            name=new_name,
            api_base=new_base,
            model=new_model,
            api_key_ciphertext=cipher,
            now=self._clock.now(),
            reset_tested=reset_tested,
        )
        if updated is None:
            raise ModelConfigNotFound()
        return self._config_view(updated)

    async def delete_model(self, user_id: UUID, model_id: UUID) -> None:
        deleted = await self._store.delete_model(user_id, model_id)
        if not deleted:
            raise ModelConfigNotFound()

    async def set_assignment(
        self,
        *,
        user_id: UUID,
        scope: ModelScope,
        model_id: UUID | None,
    ) -> ModelAssignmentView:
        if model_id is not None:
            exists = await self._store.get_model(user_id, model_id)
            if exists is None:
                raise ModelConfigNotFound("所选模型配置不存在")
        await self._store.save_assignment(
            user_id=user_id,
            scope=scope,
            model_id=model_id,
            now=self._clock.now(),
        )
        # save_assignment 会结束只读事务并过期已加载对象，保存后重新读取以构建视图。
        record = (
            await self._store.get_model(user_id, model_id)
            if model_id is not None
            else None
        )
        return self._assignment_view(scope, model_id, record)

    async def test_connection(
        self, user_id: UUID, model_id: UUID
    ) -> ModelTestResult:
        record = await self._store.get_model(user_id, model_id)
        if record is None:
            raise ModelConfigNotFound()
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
            await self._store.mark_model_tested(record_id, now)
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
        await self._store.mark_model_tested(record_id, now)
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
