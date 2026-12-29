"""练习册导出记录与文件索引模型。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    desc,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db import Base


class WorkbookRecord(Base):
    __tablename__ = "workbooks"
    __table_args__ = (
        CheckConstraint(
            "source IN ('preset_paper','exercise','wrong_questions')",
            name="ck_workbooks_source",
        ),
        CheckConstraint("item_count >= 1", name="ck_workbooks_item_count"),
        CheckConstraint("replaced_count >= 0", name="ck_workbooks_replaced_count"),
        Index(
            "ix_workbooks_user_time",
            "user_id",
            desc("created_at"),
            desc("id"),
        ),
        Index("ix_workbooks_source", "source", "source_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_workbooks_user"),
        nullable=False,
    )
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subjects.id", name="fk_workbooks_subject"),
        nullable=True,
    )
    subject_name: Mapped[str] = mapped_column(String(128), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    formats: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    item_count: Mapped[int] = mapped_column(Integer, nullable=False)
    replaced_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    snapshot: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("generation_tasks.id", name="fk_workbooks_task"),
        nullable=False,
        unique=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class WorkbookFileRecord(Base):
    __tablename__ = "workbook_files"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('question','answer','wrong')", name="ck_workbook_files_kind"
        ),
        CheckConstraint(
            "format IN ('docx','pdf','markdown')",
            name="ck_workbook_files_format",
        ),
        CheckConstraint("size_bytes >= 1", name="ck_workbook_files_size"),
        UniqueConstraint(
            "workbook_id",
            "kind",
            "format",
            name="uq_workbook_files_kind_format",
        ),
        Index("ix_workbook_files_workbook", "workbook_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    workbook_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "workbooks.id",
            name="fk_workbook_files_workbook",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    format: Mapped[str] = mapped_column(String(16), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


WORKBOOK_EXPORT_METADATA = Base.metadata
