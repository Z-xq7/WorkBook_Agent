"""生成任务、任务步骤、模型用量与幂等记录模型。"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db import Base


class GenerationTaskRecord(Base):
    __tablename__ = "generation_tasks"
    __table_args__ = (
        CheckConstraint(
            "task_type IN ('generate','variant','export','reindex')",
            name="ck_generation_tasks_type",
        ),
        CheckConstraint(
            "task_group IN ('generation','export','reindex')",
            name="ck_generation_tasks_group",
        ),
        CheckConstraint(
            "status IN ('pending','running','succeeded','partially_succeeded',"
            "'failed','cancelled')",
            name="ck_generation_tasks_status",
        ),
        CheckConstraint("tokens_in >= 0", name="ck_generation_tasks_tokens_in"),
        CheckConstraint("tokens_out >= 0", name="ck_generation_tasks_tokens_out"),
        CheckConstraint(
            "cached_tokens_in >= 0 AND cached_tokens_in <= tokens_in",
            name="ck_generation_tasks_cached_tokens",
        ),
        CheckConstraint("cost_yuan >= 0", name="ck_generation_tasks_cost"),
        CheckConstraint("attempts >= 0", name="ck_generation_tasks_attempts"),
        Index(
            "ix_generation_tasks_claim",
            "status",
            "created_at",
            postgresql_where=text("status = 'pending'"),
        ),
        Index("ix_generation_tasks_user_time", "user_id", "created_at"),
        Index(
            "uq_generation_tasks_active_user_group",
            "user_id",
            "task_group",
            unique=True,
            postgresql_where=text("status IN ('pending','running')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_generation_tasks_user"),
        nullable=False,
    )
    task_type: Mapped[str] = mapped_column(String(24), nullable=False)
    task_group: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending"
    )
    params: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    progress: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    result: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    error_code: Mapped[str | None] = mapped_column(String(48))
    error_message: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(64))
    model: Mapped[str | None] = mapped_column(String(128))
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cached_tokens_in: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    cost_yuan: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0")
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    worker_id: Mapped[str | None] = mapped_column(String(128))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    timeout_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TaskStepRecord(Base):
    __tablename__ = "task_steps"
    __table_args__ = (
        CheckConstraint("question_index >= 1", name="ck_task_steps_index"),
        CheckConstraint(
            "stage IN ('retrieving','generating','validating','persisting')",
            name="ck_task_steps_stage",
        ),
        CheckConstraint(
            "status IN ('pending','running','passed','retrying','rejected','failed')",
            name="ck_task_steps_status",
        ),
        CheckConstraint("attempt >= 0", name="ck_task_steps_attempt"),
        UniqueConstraint(
            "task_id", "question_index", name="uq_task_steps_task_index"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "generation_tasks.id", name="fk_task_steps_task", ondelete="CASCADE"
        ),
        nullable=False,
    )
    question_index: Mapped[int] = mapped_column(Integer, nullable=False)
    stage: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    gate: Mapped[str | None] = mapped_column(String(32))
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    detail: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ModelUsageRecord(Base):
    __tablename__ = "model_usages"
    __table_args__ = (
        CheckConstraint(
            "status IN ('success','failed')", name="ck_model_usages_status"
        ),
        CheckConstraint("input_tokens >= 0", name="ck_model_usages_input_tokens"),
        CheckConstraint("output_tokens >= 0", name="ck_model_usages_output_tokens"),
        CheckConstraint(
            "cached_input_tokens >= 0 AND cached_input_tokens <= input_tokens",
            name="ck_model_usages_cached_tokens",
        ),
        CheckConstraint("cost_yuan >= 0", name="ck_model_usages_cost"),
        CheckConstraint(
            "model_source IN ('official','custom')",
            name="ck_model_usages_model_source",
        ),
        CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0",
            name="ck_model_usages_latency",
        ),
        Index("ix_model_usages_task", "task_id"),
        Index("ix_model_usages_feature_time", "feature", "created_at"),
        Index("ix_model_usages_user_time", "user_id", "created_at"),
        Index(
            "ix_model_usages_feature_source_time",
            "feature",
            "model_source",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_model_usages_user", ondelete="SET NULL"),
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "generation_tasks.id",
            name="fk_model_usages_task",
            ondelete="SET NULL",
        ),
    )
    feature: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    model_source: Mapped[str] = mapped_column(
        String(16), nullable=False, default="official"
    )
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cached_input_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    estimated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cost_yuan: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0")
    )
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "operation",
            "idempotency_key",
            name="uq_idempotency_operation_key",
        ),
        Index("ix_idempotency_expires", "expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "users.id", name="fk_idempotency_records_user", ondelete="CASCADE"
        ),
        nullable=False,
    )
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(32), nullable=False)
    resource_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    response_snapshot: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


GENERATION_METADATA = Base.metadata
