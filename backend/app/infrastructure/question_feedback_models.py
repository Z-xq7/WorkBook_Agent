"""题目反馈记录表。"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db import Base


class QuestionFeedbackRecord(Base):
    __tablename__ = "question_feedbacks"
    __table_args__ = (
        CheckConstraint(
            "feedback_type IN ('wrong_answer','ambiguous_stem',"
            "'out_of_scope','duplicate','difficulty_mismatch',"
            "'wrong_knowledge_point','other')",
            name="ck_question_feedbacks_type",
        ),
        CheckConstraint(
            "status IN ('pending','adopted','rejected')",
            name="ck_question_feedbacks_status",
        ),
        CheckConstraint(
            "description IS NULL OR (char_length(description) >= 1 "
            "AND char_length(description) <= 500)",
            name="ck_question_feedbacks_description_len",
        ),
        CheckConstraint(
            "feedback_type <> 'other' OR description IS NOT NULL",
            name="ck_question_feedbacks_other_description",
        ),
        CheckConstraint(
            "resolution_note IS NULL "
            "OR char_length(resolution_note) <= 500",
            name="ck_question_feedbacks_note_len",
        ),
        CheckConstraint(
            "(status = 'adopted' AND resolution_kind IS NOT NULL "
            "AND resolution_kind IN "
            "('question_edit','knowledge_edit','question_discarded')) "
            "OR (status <> 'adopted' AND resolution_kind IS NULL)",
            name="ck_question_feedbacks_resolution",
        ),
        UniqueConstraint(
            "user_id",
            "question_id",
            "feedback_type",
            name="uq_question_feedbacks_user_question_type",
        ),
        Index(
            "ix_question_feedbacks_question_status",
            "question_id",
            "status",
            "created_at",
            "id",
        ),
        Index(
            "ix_question_feedbacks_user_created",
            "user_id",
            "created_at",
            "id",
        ),
        Index(
            "ix_question_feedbacks_user_unread",
            "user_id",
            "resolved_at",
            "id",
            postgresql_where=text(
                "status <> 'pending' AND read_at IS NULL"
            ),
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    question_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "questions.id",
            name="fk_question_feedbacks_question",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "users.id",
            name="fk_question_feedbacks_user",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    exercise_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "exercises.id",
            name="fk_question_feedbacks_exercise",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    feedback_type: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending"
    )
    resolution_kind: Mapped[str | None] = mapped_column(
        String(24), nullable=True
    )
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "users.id",
            name="fk_question_feedbacks_resolved_by",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
