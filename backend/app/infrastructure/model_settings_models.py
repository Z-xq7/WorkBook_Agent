"""用户自定义模型配置的数据库模型。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db import Base


class UserModelSettingRecord(Base):
    __tablename__ = "user_model_settings"
    __table_args__ = (
        UniqueConstraint("user_id", "scope", name="uq_user_model_settings_user_scope"),
        CheckConstraint(
            "scope IN ('generation','assistant')",
            name="ck_user_model_settings_scope",
        ),
        CheckConstraint(
            "enabled = false OR (api_base IS NOT NULL AND model IS NOT NULL "
            "AND api_key_ciphertext IS NOT NULL)",
            name="ck_user_model_settings_enabled_complete",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_user_model_settings_user", ondelete="CASCADE"),
        nullable=False,
    )
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    api_base: Mapped[str | None] = mapped_column(String(255))
    model: Mapped[str | None] = mapped_column(String(64))
    api_key_ciphertext: Mapped[bytes | None] = mapped_column()
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
