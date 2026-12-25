"""题内三级提示与追问回合记录表。"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db import Base


class QuestionTutorTurnRecord(Base):
    __tablename__ = "question_tutor_turns"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('hint','explain','ask')",
            name="ck_question_tutor_turns_kind",
        ),
        CheckConstraint(
            "mode IN ('hint','explain')",
            name="ck_question_tutor_turns_mode",
        ),
        CheckConstraint(
            "level >= 1 AND level <= 3",
            name="ck_question_tutor_turns_level",
        ),
        CheckConstraint(
            "(kind = 'ask' AND turn IS NOT NULL AND turn >= 1) "
            "OR (kind <> 'ask' AND turn IS NULL)",
            name="ck_question_tutor_turns_turn",
        ),
        CheckConstraint(
            "(kind = 'ask' AND user_content IS NOT NULL "
            "AND char_length(user_content) > 0) "
            "OR (kind <> 'ask' AND user_content IS NULL)",
            name="ck_question_tutor_turns_user_content",
        ),
        CheckConstraint(
            "tokens_in >= 0 AND tokens_out >= 0",
            name="ck_question_tutor_turns_tokens",
        ),
        Index(
            "ix_question_tutor_exercise",
            "user_id",
            "exercise_id",
            "created_at",
            "id",
        ),
        Index(
            "ix_question_tutor_question",
            "user_id",
            "exercise_id",
            "question_id",
            "created_at",
            "id",
        ),
        Index(
            "uq_question_tutor_hint_level",
            "user_id",
            "exercise_id",
            "question_id",
            "level",
            unique=True,
            postgresql_where=text("kind = 'hint'"),
        ),
        Index(
            "uq_question_tutor_explain",
            "user_id",
            "exercise_id",
            "question_id",
            unique=True,
            postgresql_where=text("kind = 'explain'"),
        ),
        Index(
            "uq_question_tutor_ask_turn",
            "user_id",
            "exercise_id",
            "question_id",
            "turn",
            unique=True,
            postgresql_where=text("kind = 'ask'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", name="fk_question_tutor_turns_user", ondelete="CASCADE"),
        nullable=False,
    )
    exercise_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "exercises.id",
            name="fk_question_tutor_turns_exercise",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    question_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "questions.id",
            name="fk_question_tutor_turns_question",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    level: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    turn: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    user_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    assistant_content: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
