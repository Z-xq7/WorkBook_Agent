"""错题与间隔复习计划模型。"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db import Base


class WrongQuestionRecord(Base):
    __tablename__ = "wrong_questions"
    __table_args__ = (
        UniqueConstraint("user_id", "question_id", name="uq_wrong_user_question"),
        CheckConstraint("status IN ('active','mastered','removed')", name="ck_wrong_status"),
        CheckConstraint("wrong_count >= 1", name="ck_wrong_count"),
        CheckConstraint("interval_round >= 0", name="ck_wrong_round"),
        CheckConstraint("consecutive_correct >= 0", name="ck_wrong_consecutive"),
        Index("ix_wrong_user_status_time", "user_id", "status", "last_wrong_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("questions.id"), nullable=False
    )
    last_exercise_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("exercise_items.id"), nullable=False
    )
    last_answer_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("answer_records.id"), nullable=False
    )
    wrong_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    error_cause: Mapped[str | None] = mapped_column(String(24))
    interval_round: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    consecutive_correct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    is_favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_wrong_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ReviewPlanRecord(Base):
    __tablename__ = "review_plans"
    __table_args__ = (
        UniqueConstraint("wrong_question_id", "round", name="uq_review_wrong_round"),
        CheckConstraint("round >= 1", name="ck_review_round"),
        CheckConstraint("status IN ('pending','completed','cancelled')", name="ck_review_status"),
        Index("ix_review_today", "user_id", "status", "due_date"),
        Index(
            "uq_review_pending_wrong",
            "wrong_question_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    wrong_question_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("wrong_questions.id", ondelete="CASCADE"), nullable=False
    )
    round: Mapped[int] = mapped_column(Integer, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answer_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("answer_records.id")
    )


WRONG_REVIEW_METADATA = Base.metadata
