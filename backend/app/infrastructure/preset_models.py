"""预置练习卷、卷内条目与开练记录模型。"""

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
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db import Base


class PresetPaperRecord(Base):
    __tablename__ = "preset_papers"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('kp_drill','chapter','type_drill','mock')",
            name="ck_preset_papers_kind",
        ),
        CheckConstraint(
            "question_type IS NULL OR question_type IN "
            "('single_choice','multiple_choice','judge','fill_blank','code_fill',"
            "'short_answer','coding')",
            name="ck_preset_papers_question_type",
        ),
        CheckConstraint(
            "target_count >= 5 AND target_count <= 30",
            name="ck_preset_papers_target_count",
        ),
        CheckConstraint(
            "est_minutes >= 1 AND est_minutes <= 600",
            name="ck_preset_papers_est_minutes",
        ),
        CheckConstraint(
            "status IN ('draft','published','maintenance','offline')",
            name="ck_preset_papers_status",
        ),
        CheckConstraint("version >= 1", name="ck_preset_papers_version"),
        CheckConstraint("sort_no >= 0", name="ck_preset_papers_sort_no"),
        Index("ix_preset_papers_shelf", "subject_id", "status", "sort_no"),
        Index("ix_preset_papers_subject_kind", "subject_id", "kind", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subjects.id", name="fk_preset_papers_subject"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    question_type: Mapped[str | None] = mapped_column(String(24))
    chapter_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("chapters.id", name="fk_preset_papers_chapter"),
    )
    knowledge_point_ids: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    target_count: Mapped[int] = mapped_column(Integer, nullable=False)
    difficulty_ratio: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False)
    est_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    intro: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft"
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sort_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_validated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PresetPaperItemRecord(Base):
    __tablename__ = "preset_paper_items"
    __table_args__ = (
        CheckConstraint("question_version >= 1", name="ck_preset_paper_items_version"),
        CheckConstraint("seq >= 1", name="ck_preset_paper_items_seq"),
        CheckConstraint(
            "add_way IN ('manual','ai_fill','replaced')",
            name="ck_preset_paper_items_add_way",
        ),
        UniqueConstraint("paper_id", "seq", name="uq_preset_paper_item_seq"),
        Index("ix_preset_paper_item_question", "question_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    paper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "preset_papers.id",
            name="fk_preset_paper_items_paper",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("questions.id", name="fk_preset_paper_items_question"),
        nullable=False,
    )
    question_version: Mapped[int] = mapped_column(Integer, nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    add_way: Mapped[str] = mapped_column(
        String(16), nullable=False, default="manual"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PresetPaperAttemptRecord(Base):
    __tablename__ = "preset_paper_attempts"
    __table_args__ = (
        CheckConstraint("paper_version >= 1", name="ck_preset_attempt_paper_version"),
        CheckConstraint(
            "mode IN ('preset','hybrid')", name="ck_preset_attempt_mode"
        ),
        CheckConstraint(
            "append_requested >= 0 AND append_requested <= 10",
            name="ck_preset_attempt_append_requested",
        ),
        CheckConstraint(
            "appended_count >= 0 AND appended_count <= 10",
            name="ck_preset_attempt_appended_count",
        ),
        CheckConstraint("replaced_count >= 0", name="ck_preset_attempt_replaced_count"),
        CheckConstraint("item_count >= 1", name="ck_preset_attempt_item_count"),
        CheckConstraint(
            "correct_count IS NULL OR correct_count >= 0",
            name="ck_preset_attempt_correct_count",
        ),
        CheckConstraint(
            "correct_rate IS NULL OR (correct_rate >= 0 AND correct_rate <= 1)",
            name="ck_preset_attempt_correct_rate",
        ),
        CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_preset_attempt_duration",
        ),
        UniqueConstraint("exercise_id", name="uq_preset_attempt_exercise"),
        Index(
            "ix_preset_attempt_user_time",
            "user_id",
            "created_at",
        ),
        Index(
            "ix_preset_attempt_paper_user",
            "paper_id",
            "user_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    paper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("preset_papers.id", name="fk_preset_attempt_paper"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_preset_attempt_user"),
        nullable=False,
    )
    exercise_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("exercises.id", name="fk_preset_attempt_exercise"),
        nullable=False,
    )
    paper_version: Mapped[int] = mapped_column(Integer, nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    append_requested: Mapped[int] = mapped_column(Integer, nullable=False)
    appended_count: Mapped[int] = mapped_column(Integer, nullable=False)
    replaced_count: Mapped[int] = mapped_column(Integer, nullable=False)
    item_count: Mapped[int] = mapped_column(Integer, nullable=False)
    source_counts: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False)
    correct_count: Mapped[int | None] = mapped_column(Integer)
    correct_rate: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


PRESET_METADATA = Base.metadata
