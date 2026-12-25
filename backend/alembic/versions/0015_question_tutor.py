"""题内三级提示与追问回合记录表。

Revision ID: 0015_question_tutor
Revises: 0014_assistant
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0015_question_tutor"
down_revision = "0014_assistant"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "question_tutor_turns",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("exercise_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("question_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("level", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("turn", sa.SmallInteger(), nullable=True),
        sa.Column("user_content", sa.Text(), nullable=True),
        sa.Column("assistant_content", sa.Text(), nullable=False),
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("model", sa.String(64), nullable=True),
        sa.Column("tokens_in", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tokens_out", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('hint','explain','ask')",
            name="ck_question_tutor_turns_kind",
        ),
        sa.CheckConstraint(
            "mode IN ('hint','explain')",
            name="ck_question_tutor_turns_mode",
        ),
        sa.CheckConstraint(
            "level >= 1 AND level <= 3",
            name="ck_question_tutor_turns_level",
        ),
        sa.CheckConstraint(
            "(kind = 'ask' AND turn IS NOT NULL AND turn >= 1) "
            "OR (kind <> 'ask' AND turn IS NULL)",
            name="ck_question_tutor_turns_turn",
        ),
        sa.CheckConstraint(
            "(kind = 'ask' AND user_content IS NOT NULL "
            "AND char_length(user_content) > 0) "
            "OR (kind <> 'ask' AND user_content IS NULL)",
            name="ck_question_tutor_turns_user_content",
        ),
        sa.CheckConstraint(
            "tokens_in >= 0 AND tokens_out >= 0",
            name="ck_question_tutor_turns_tokens",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_question_tutor_turns_user",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["exercise_id"],
            ["exercises.id"],
            name="fk_question_tutor_turns_exercise",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["question_id"],
            ["questions.id"],
            name="fk_question_tutor_turns_question",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_question_tutor_exercise",
        "question_tutor_turns",
        ["user_id", "exercise_id", "created_at", "id"],
    )
    op.create_index(
        "ix_question_tutor_question",
        "question_tutor_turns",
        ["user_id", "exercise_id", "question_id", "created_at", "id"],
    )
    op.create_index(
        "uq_question_tutor_hint_level",
        "question_tutor_turns",
        ["user_id", "exercise_id", "question_id", "level"],
        unique=True,
        postgresql_where=sa.text("kind = 'hint'"),
    )
    op.create_index(
        "uq_question_tutor_explain",
        "question_tutor_turns",
        ["user_id", "exercise_id", "question_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'explain'"),
    )
    op.create_index(
        "uq_question_tutor_ask_turn",
        "question_tutor_turns",
        ["user_id", "exercise_id", "question_id", "turn"],
        unique=True,
        postgresql_where=sa.text("kind = 'ask'"),
    )


def downgrade() -> None:
    op.drop_index("uq_question_tutor_ask_turn", table_name="question_tutor_turns")
    op.drop_index("uq_question_tutor_explain", table_name="question_tutor_turns")
    op.drop_index("uq_question_tutor_hint_level", table_name="question_tutor_turns")
    op.drop_index("ix_question_tutor_question", table_name="question_tutor_turns")
    op.drop_index("ix_question_tutor_exercise", table_name="question_tutor_turns")
    op.drop_table("question_tutor_turns")
