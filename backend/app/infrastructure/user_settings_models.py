"""用户设置数据库模型。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db import Base


class UserSettingsRecord(Base):
    __tablename__ = "user_settings"
    __table_args__ = (
        CheckConstraint(
            "gender IN ('unspecified','male','female','other')",
            name="ck_user_settings_gender",
        ),
        CheckConstraint(
            "age IS NULL OR (age >= 10 AND age <= 100)",
            name="ck_user_settings_age",
        ),
        CheckConstraint(
            "(deletion_requested_at IS NULL) = (deletion_scheduled_at IS NULL)",
            name="ck_user_settings_deletion_pair",
        ),
        Index(
            "uq_user_settings_email_lower",
            text("lower(email)"),
            unique=True,
            postgresql_where=text("email IS NOT NULL"),
        ),
        Index(
            "ix_user_settings_deletion_due",
            "deletion_scheduled_at",
            postgresql_where=text("deletion_requested_at IS NOT NULL"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_user_settings_user", ondelete="CASCADE"),
        primary_key=True,
    )
    nickname: Mapped[str | None] = mapped_column(String(32))
    gender: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unspecified", server_default="unspecified"
    )
    age: Mapped[int | None] = mapped_column(SmallInteger)
    email: Mapped[str | None] = mapped_column(String(254))
    student_no: Mapped[str | None] = mapped_column(String(32))
    preferences: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    deletion_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deletion_scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
