"""用户自定义模型配置与测试连接用量的持久化。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.domain.model_settings import (
    CustomModelUnavailable,
    ModelScope,
)
from app.infrastructure.generation_models import ModelUsageRecord
from app.infrastructure.model_crypto import decrypt_api_key
from app.infrastructure.model_settings_models import UserModelSettingRecord


@dataclass(frozen=True, slots=True)
class CustomModelCredentials:
    scope: ModelScope
    api_base: str
    model: str
    api_key: str


class SqlAlchemyUserModelSettingsStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_records(self, user_id: UUID) -> list[UserModelSettingRecord]:
        return list(
            await self._session.scalars(
                select(UserModelSettingRecord).where(
                    UserModelSettingRecord.user_id == user_id
                )
            )
        )

    async def get_record(
        self, user_id: UUID, scope: ModelScope
    ) -> UserModelSettingRecord | None:
        return await self._session.scalar(
            select(UserModelSettingRecord).where(
                UserModelSettingRecord.user_id == user_id,
                UserModelSettingRecord.scope == scope.value,
            )
        )

    async def _end_read_transaction(self) -> None:
        if self._session.in_transaction():
            await self._session.rollback()

    async def save_record(
        self,
        *,
        user_id: UUID,
        scope: ModelScope,
        enabled: bool,
        api_base: str | None,
        model: str | None,
        api_key_ciphertext: bytes | None,
        now: datetime,
        reset_tested: bool,
    ) -> UserModelSettingRecord:
        await self._end_read_transaction()
        async with self._session.begin():
            record = await self._session.scalar(
                select(UserModelSettingRecord)
                .where(
                    UserModelSettingRecord.user_id == user_id,
                    UserModelSettingRecord.scope == scope.value,
                )
                .with_for_update()
            )
            if record is None:
                record = UserModelSettingRecord(
                    id=uuid4(),
                    user_id=user_id,
                    scope=scope.value,
                    enabled=enabled,
                    api_base=api_base,
                    model=model,
                    api_key_ciphertext=api_key_ciphertext,
                    last_tested_at=None,
                    created_at=now,
                    updated_at=now,
                )
                self._session.add(record)
            else:
                record.enabled = enabled
                record.api_base = api_base
                record.model = model
                record.api_key_ciphertext = api_key_ciphertext
                record.updated_at = now
                if reset_tested:
                    record.last_tested_at = None
            await self._session.flush()
            return record

    async def delete_record(self, user_id: UUID, scope: ModelScope) -> None:
        await self._end_read_transaction()
        async with self._session.begin():
            record = await self._session.scalar(
                select(UserModelSettingRecord)
                .where(
                    UserModelSettingRecord.user_id == user_id,
                    UserModelSettingRecord.scope == scope.value,
                )
                .with_for_update()
            )
            if record is not None:
                await self._session.delete(record)

    async def mark_tested(
        self, record_id: UUID, tested_at: datetime
    ) -> None:
        await self._end_read_transaction()
        async with self._session.begin():
            record = await self._session.get(UserModelSettingRecord, record_id)
            if record is not None:
                record.last_tested_at = tested_at

    async def count_test_attempts(self, user_id: UUID, since: datetime) -> int:
        return int(
            await self._session.scalar(
                select(func.count())
                .select_from(ModelUsageRecord)
                .where(
                    ModelUsageRecord.user_id == user_id,
                    ModelUsageRecord.feature == "model_test",
                    ModelUsageRecord.created_at >= since,
                )
            )
            or 0
        )

    async def record_test_usage(
        self,
        *,
        user_id: UUID,
        model: str,
        input_tokens: int,
        output_tokens: int,
        latency_ms: int | None,
        status: str,
        error_code: str | None,
        now: datetime,
    ) -> None:
        await self._end_read_transaction()
        async with self._session.begin():
            self._session.add(
                ModelUsageRecord(
                    id=uuid4(),
                    user_id=user_id,
                    task_id=None,
                    feature="model_test",
                    model=model,
                    model_source="custom",
                    input_tokens=max(0, input_tokens),
                    output_tokens=max(0, output_tokens),
                    cached_input_tokens=0,
                    estimated=status != "success",
                    cost_yuan=Decimal("0"),
                    latency_ms=latency_ms,
                    status=status,
                    error_code=error_code,
                    created_at=now,
                )
            )

    async def enabled_credentials(
        self,
        user_id: UUID,
        scope: ModelScope,
        settings: Settings,
        *,
        require_enabled: bool = True,
    ) -> CustomModelCredentials | None:
        record = await self.get_record(user_id, scope)
        if record is None or (require_enabled and not record.enabled):
            return None
        if (
            record.api_base is None
            or record.model is None
            or record.api_key_ciphertext is None
        ):
            raise CustomModelUnavailable("自定义模型配置不完整")
        api_key = decrypt_api_key(settings, record.api_key_ciphertext)
        return CustomModelCredentials(
            scope=scope,
            api_base=record.api_base,
            model=record.model,
            api_key=api_key,
        )
