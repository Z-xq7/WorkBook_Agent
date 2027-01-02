"""用户自定义模型配置、用途分配与测试连接用量的持久化。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.domain.model_settings import ModelScope
from app.infrastructure.generation_models import ModelUsageRecord
from app.infrastructure.model_crypto import decrypt_api_key
from app.infrastructure.model_settings_models import (
    UserModelAssignmentRecord,
    UserModelRecord,
)


@dataclass(frozen=True, slots=True)
class CustomModelCredentials:
    model_id: UUID
    api_base: str
    model: str
    api_key: str


class SqlAlchemyUserModelStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_models(self, user_id: UUID) -> list[UserModelRecord]:
        return list(
            await self._session.scalars(
                select(UserModelRecord)
                .where(UserModelRecord.user_id == user_id)
                .order_by(UserModelRecord.created_at, UserModelRecord.id)
            )
        )

    async def get_model(
        self, user_id: UUID, model_id: UUID
    ) -> UserModelRecord | None:
        return await self._session.scalar(
            select(UserModelRecord).where(
                UserModelRecord.id == model_id,
                UserModelRecord.user_id == user_id,
            )
        )

    async def count_models(self, user_id: UUID) -> int:
        return int(
            await self._session.scalar(
                select(func.count())
                .select_from(UserModelRecord)
                .where(UserModelRecord.user_id == user_id)
            )
            or 0
        )

    async def _end_read_transaction(self) -> None:
        if self._session.in_transaction():
            await self._session.rollback()

    async def create_model(
        self,
        *,
        user_id: UUID,
        name: str,
        api_base: str,
        model: str,
        api_key_ciphertext: bytes,
        now: datetime,
    ) -> UserModelRecord:
        await self._end_read_transaction()
        async with self._session.begin():
            record = UserModelRecord(
                id=uuid4(),
                user_id=user_id,
                name=name,
                api_base=api_base,
                model=model,
                api_key_ciphertext=api_key_ciphertext,
                last_tested_at=None,
                created_at=now,
                updated_at=now,
            )
            self._session.add(record)
            await self._session.flush()
            return record

    async def update_model(
        self,
        *,
        user_id: UUID,
        model_id: UUID,
        name: str,
        api_base: str,
        model: str,
        api_key_ciphertext: bytes,
        now: datetime,
        reset_tested: bool,
    ) -> UserModelRecord | None:
        await self._end_read_transaction()
        async with self._session.begin():
            record = await self._session.scalar(
                select(UserModelRecord)
                .where(
                    UserModelRecord.id == model_id,
                    UserModelRecord.user_id == user_id,
                )
                .with_for_update()
            )
            if record is None:
                return None
            record.name = name
            record.api_base = api_base
            record.model = model
            record.api_key_ciphertext = api_key_ciphertext
            record.updated_at = now
            if reset_tested:
                record.last_tested_at = None
            await self._session.flush()
            return record

    async def delete_model(self, user_id: UUID, model_id: UUID) -> bool:
        await self._end_read_transaction()
        async with self._session.begin():
            record = await self._session.scalar(
                select(UserModelRecord)
                .where(
                    UserModelRecord.id == model_id,
                    UserModelRecord.user_id == user_id,
                )
                .with_for_update()
            )
            if record is None:
                return False
            assignment = await self._session.scalar(
                select(UserModelAssignmentRecord)
                .where(UserModelAssignmentRecord.user_id == user_id)
                .with_for_update()
            )
            if assignment is not None:
                if assignment.generation_model_id == model_id:
                    assignment.generation_model_id = None
                if assignment.assistant_model_id == model_id:
                    assignment.assistant_model_id = None
            await self._session.delete(record)
            return True

    async def mark_model_tested(
        self, model_id: UUID, tested_at: datetime
    ) -> None:
        await self._end_read_transaction()
        async with self._session.begin():
            record = await self._session.get(UserModelRecord, model_id)
            if record is not None:
                record.last_tested_at = tested_at

    async def get_assignment(
        self, user_id: UUID
    ) -> UserModelAssignmentRecord | None:
        return await self._session.get(UserModelAssignmentRecord, user_id)

    async def save_assignment(
        self,
        *,
        user_id: UUID,
        scope: ModelScope,
        model_id: UUID | None,
        now: datetime,
    ) -> UserModelAssignmentRecord:
        await self._end_read_transaction()
        async with self._session.begin():
            assignment = await self._session.get(
                UserModelAssignmentRecord, user_id, with_for_update=True
            )
            if assignment is None:
                assignment = UserModelAssignmentRecord(
                    user_id=user_id,
                    generation_model_id=None,
                    assistant_model_id=None,
                    updated_at=now,
                )
                self._session.add(assignment)
            if scope is ModelScope.GENERATION:
                assignment.generation_model_id = model_id
            else:
                assignment.assistant_model_id = model_id
            assignment.updated_at = now
            await self._session.flush()
            return assignment

    async def assigned_model(
        self, user_id: UUID, scope: ModelScope
    ) -> UserModelRecord | None:
        assignment = await self.get_assignment(user_id)
        if assignment is None:
            return None
        model_id = (
            assignment.generation_model_id
            if scope is ModelScope.GENERATION
            else assignment.assistant_model_id
        )
        if model_id is None:
            return None
        return await self.get_model(user_id, model_id)

    async def assigned_credentials(
        self,
        user_id: UUID,
        scope: ModelScope,
        settings: Settings,
    ) -> CustomModelCredentials | None:
        record = await self.assigned_model(user_id, scope)
        if record is None:
            return None
        api_key = decrypt_api_key(settings, record.api_key_ciphertext)
        return CustomModelCredentials(
            model_id=record.id,
            api_base=record.api_base,
            model=record.model,
            api_key=api_key,
        )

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
