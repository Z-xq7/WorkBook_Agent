"""知识体系、前置关系与统一审计的数据库模型。"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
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

BLOOM_JSON_VALUES = (
    '["remember"]',
    '["understand"]',
    '["apply"]',
    '["analyze"]',
    '["remember","understand"]',
    '["remember","apply"]',
    '["remember","analyze"]',
    '["understand","apply"]',
    '["understand","analyze"]',
    '["apply","analyze"]',
)


class SubjectRecord(Base):
    __tablename__ = "subjects"
    __table_args__ = (
        UniqueConstraint("code", name="uq_subjects_code"),
        CheckConstraint("code ~ '^[a-z][a-z0-9._-]{0,63}$'", name="ck_subjects_code"),
        CheckConstraint("sort_order >= 0", name="ck_subjects_sort_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ChapterRecord(Base):
    __tablename__ = "chapters"
    __table_args__ = (
        ForeignKeyConstraint(["subject_id"], ["subjects.id"], name="fk_chapters_subject"),
        UniqueConstraint("subject_id", "code", name="uq_chapters_subject_code"),
        UniqueConstraint("id", "subject_id", name="uq_chapters_id_subject"),
        CheckConstraint("code ~ '^[a-z][a-z0-9._-]{0,63}$'", name="ck_chapters_code"),
        CheckConstraint("sort_order >= 0", name="ck_chapters_sort_order"),
        Index("ix_chapters_subject_order", "subject_id", "sort_order", "code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class KnowledgePointRecord(Base):
    __tablename__ = "knowledge_points"
    __table_args__ = (
        ForeignKeyConstraint(
            ["chapter_id", "subject_id"],
            ["chapters.id", "chapters.subject_id"],
            name="fk_knowledge_points_chapter_subject",
        ),
        UniqueConstraint("subject_id", "code", name="uq_knowledge_points_subject_code"),
        UniqueConstraint("id", "subject_id", name="uq_knowledge_points_id_subject"),
        CheckConstraint(
            "code ~ '^[a-z][a-z0-9._-]{0,63}$'",
            name="ck_knowledge_points_code",
        ),
        CheckConstraint("sort_order >= 0", name="ck_knowledge_points_sort_order"),
        CheckConstraint(
            "reference_difficulty IN ('basic', 'intermediate', 'advanced')",
            name="ck_knowledge_points_difficulty",
        ),
        CheckConstraint(
            "bloom_levels IN ("
            + ", ".join(f"'{value}'::jsonb" for value in BLOOM_JSON_VALUES)
            + ")",
            name="ck_knowledge_points_bloom_levels",
        ),
        Index(
            "ix_knowledge_points_chapter_order",
            "chapter_id",
            "sort_order",
            "code",
        ),
        Index("ix_knowledge_points_subject_active", "subject_id", "is_active"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    chapter_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    reference_difficulty: Mapped[str] = mapped_column(String(16), nullable=False)
    bloom_levels: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class KnowledgeRelationRecord(Base):
    __tablename__ = "kp_relations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["prerequisite_id", "subject_id"],
            ["knowledge_points.id", "knowledge_points.subject_id"],
            name="fk_kp_relations_prerequisite_subject",
        ),
        ForeignKeyConstraint(
            ["knowledge_point_id", "subject_id"],
            ["knowledge_points.id", "knowledge_points.subject_id"],
            name="fk_kp_relations_dependent_subject",
        ),
        UniqueConstraint(
            "prerequisite_id",
            "knowledge_point_id",
            name="uq_kp_relations_pair",
        ),
        CheckConstraint("prerequisite_id <> knowledge_point_id", name="ck_kp_relations_distinct"),
        CheckConstraint(
            "strength >= 0.01 AND strength <= 1.00",
            name="ck_kp_relations_strength",
        ),
        Index("ix_kp_relations_dependent", "knowledge_point_id"),
        Index("ix_kp_relations_prerequisite", "prerequisite_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    prerequisite_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    knowledge_point_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    strength: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_kp_relations_created_by"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AuditLogRecord(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_target_time", "target_type", "target_id", "created_at"),
        Index("ix_audit_logs_actor_time", "actor_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_audit_logs_actor", ondelete="SET NULL"),
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target_type: Mapped[str] = mapped_column(String(48), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    before: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


KNOWLEDGE_METADATA = Base.metadata
