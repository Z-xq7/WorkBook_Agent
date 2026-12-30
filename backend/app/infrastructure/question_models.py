"""题目、考点关联、练习会话与练习条目模型。"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pgvector.sqlalchemy import Vector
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
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db import Base


class QuestionRecord(Base):
    __tablename__ = "questions"
    __table_args__ = (
        CheckConstraint(
            "type IN ('single_choice','multiple_choice','judge',"
            "'fill_blank','code_fill','short_answer','coding')",
            name="ck_questions_type",
        ),
        CheckConstraint(
            "difficulty IN ('basic','intermediate','advanced')",
            name="ck_questions_difficulty",
        ),
        CheckConstraint(
            "self_assessed_difficulty IN ('basic','intermediate','advanced')",
            name="ck_questions_self_difficulty",
        ),
        CheckConstraint(
            "bloom_level IN ('remember','understand','apply','analyze')",
            name="ck_questions_bloom_level",
        ),
        CheckConstraint(
            "status IN ('generating','auto_passed','active','suspended','discarded')",
            name="ck_questions_status",
        ),
        CheckConstraint(
            "visibility IN ('private','public')",
            name="ck_questions_visibility",
        ),
        CheckConstraint(
            "source IN ('ai','human','import')",
            name="ck_questions_source",
        ),
        CheckConstraint("version >= 1", name="ck_questions_version"),
        CheckConstraint(
            "quality_score IS NULL OR (quality_score >= 0 AND quality_score <= 5)",
            name="ck_questions_quality_score",
        ),
        CheckConstraint(
            "embedding_dimension IS NULL OR embedding_dimension = 1024",
            name="ck_questions_embedding_dimension",
        ),
        UniqueConstraint("id", "subject_id", name="uq_questions_id_subject"),
        Index("ix_questions_pool", "subject_id", "visibility", "status", "difficulty"),
        Index("ix_questions_owner_status", "owner_id", "status"),
        Index("ix_questions_normalized_stem", "subject_id", "normalized_stem_hash"),
        Index("ix_questions_parent_question", "parent_question_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    parent_question_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "questions.id",
            name="fk_questions_parent",
            ondelete="SET NULL",
        ),
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subjects.id", name="fk_questions_subject"),
        nullable=False,
    )
    type: Mapped[str] = mapped_column(String(24), nullable=False)
    stem: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_stem_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    options: Mapped[list[dict[str, object]]] = mapped_column(JSONB, nullable=False, default=list)
    answer: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    analysis: Mapped[str] = mapped_column(Text, nullable=False)
    error_cause_hint: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False)
    bloom_level: Mapped[str] = mapped_column(String(16), nullable=False)
    self_assessed_difficulty: Mapped[str] = mapped_column(String(16), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_questions_owner"),
        nullable=False,
    )
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, default="private")
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="ai")
    source_model: Mapped[str | None] = mapped_column(String(128))
    quality_score: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    quality_detail: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="generating")
    previous_status: Mapped[str | None] = mapped_column(String(20))
    previous_visibility: Mapped[str | None] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(1024))
    embedding_model: Mapped[str | None] = mapped_column(String(128))
    embedding_dimension: Mapped[int | None] = mapped_column(Integer)
    is_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_questions_created_by"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class QuestionKnowledgePointRecord(Base):
    __tablename__ = "question_kp"
    __table_args__ = (
        ForeignKeyConstraint(
            ["question_id", "subject_id"],
            ["questions.id", "questions.subject_id"],
            name="fk_question_kp_question_subject",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["knowledge_point_id", "subject_id"],
            ["knowledge_points.id", "knowledge_points.subject_id"],
            name="fk_question_kp_point_subject",
        ),
        Index("ix_question_kp_point", "knowledge_point_id"),
        Index(
            "uq_question_kp_primary",
            "question_id",
            unique=True,
            postgresql_where=text("is_primary = true"),
        ),
    )

    question_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    knowledge_point_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class ExerciseRecord(Base):
    __tablename__ = "exercises"
    __table_args__ = (
        CheckConstraint(
            "source IN ('generation','wrong_review','workbook','variant',"
            "'preset_paper','recommendation')",
            name="ck_exercises_source",
        ),
        CheckConstraint(
            "status IN ('preparing','ongoing','submitted','abandoned')",
            name="ck_exercises_status",
        ),
        CheckConstraint(
            "mode IN ('practice','exam')",
            name="ck_exercises_mode",
        ),
        CheckConstraint("total_count >= 0", name="ck_exercises_total_count"),
        CheckConstraint(
            "correct_count IS NULL OR correct_count >= 0",
            name="ck_exercises_correct_count",
        ),
        Index("ix_exercises_user_time", "user_id", "started_at"),
        Index(
            "uq_exercise_active_scope",
            "user_id",
            "kp_scope_hash",
            unique=True,
            postgresql_where=text(
                "status IN ('preparing','ongoing') AND kp_scope_hash IS NOT NULL"
            ),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_exercises_user"),
        nullable=False,
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("subjects.id", name="fk_exercises_subject"),
        nullable=False,
    )
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    params_snapshot: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ongoing")
    total_count: Mapped[int] = mapped_column(Integer, nullable=False)
    kp_scope_hash: Mapped[str | None] = mapped_column(String(64))
    correct_count: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="practice", server_default="practice"
    )
    offline_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ExerciseItemRecord(Base):
    __tablename__ = "exercise_items"
    __table_args__ = (
        CheckConstraint("seq > 0", name="ck_exercise_items_seq"),
        CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_exercise_items_duration",
        ),
        UniqueConstraint("exercise_id", "seq", name="uq_exercise_items_exercise_seq"),
        UniqueConstraint("exercise_id", "question_id", name="uq_exercise_items_exercise_question"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    exercise_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("exercises.id", name="fk_exercise_items_exercise", ondelete="CASCADE"),
        nullable=False,
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("questions.id", name="fk_exercise_items_question"),
        nullable=False,
    )
    snapshot: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    answer: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    is_correct: Mapped[bool | None] = mapped_column(Boolean)
    error_cause: Mapped[str | None] = mapped_column(String(24))
    duration_ms: Mapped[int | None] = mapped_column(Integer)


QUESTION_METADATA = Base.metadata
