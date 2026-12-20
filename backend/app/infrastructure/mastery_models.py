"""分层掌握度与历史模型。"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db import Base


class MasteryRecord(Base):
    __tablename__ = "masteries"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "knowledge_point_id", "bloom_level", name="uq_masteries_user_kp_bloom"
        ),
        CheckConstraint("value >= 0 AND value <= 1", name="ck_masteries_value"),
        CheckConstraint(
            "window_rate IS NULL OR (window_rate >= 0 AND window_rate <= 1)",
            name="ck_masteries_window",
        ),
        CheckConstraint("version >= 1", name="ck_masteries_version"),
        Index("ix_masteries_user_time", "user_id", "updated_at"),
        Index("ix_masteries_kp", "knowledge_point_id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    knowledge_point_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("knowledge_points.id"), nullable=False
    )
    bloom_level: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False, default=Decimal("0.300"))
    window_rate: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MasteryHistoryRecord(Base):
    __tablename__ = "mastery_history"
    __table_args__ = (
        UniqueConstraint(
            "answer_record_id",
            "knowledge_point_id",
            "bloom_level",
            name="uq_mastery_history_answer_kp_bloom",
        ),
        CheckConstraint(
            "before_value >= 0 AND before_value <= 1", name="ck_mastery_history_before"
        ),
        CheckConstraint("after_value >= 0 AND after_value <= 1", name="ck_mastery_history_after"),
        Index(
            "ix_mastery_history_unit_time",
            "user_id",
            "knowledge_point_id",
            "bloom_level",
            "created_at",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    knowledge_point_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("knowledge_points.id"), nullable=False
    )
    bloom_level: Mapped[str] = mapped_column(String(16), nullable=False)
    answer_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("answer_records.id"), nullable=False
    )
    before_value: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    after_value: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    window_rate: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    params_snapshot: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


MASTERY_METADATA = Base.metadata
