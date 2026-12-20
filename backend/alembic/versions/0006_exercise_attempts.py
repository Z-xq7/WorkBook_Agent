"""练习草稿与正式作答记录。

Revision ID: 0006_exercise_attempts
Revises: 0005_generation_foundation
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0006_exercise_attempts"
down_revision = "0005_generation_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "answer_drafts",
        sa.Column("exercise_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("exercise_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "answer",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "marked_for_review",
            sa.Boolean(),
            server_default="false",
            nullable=False,
        ),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_answer_drafts_duration",
        ),
        sa.ForeignKeyConstraint(
            ["exercise_item_id"],
            ["exercise_items.id"],
            name="fk_answer_drafts_item",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["exercise_id"],
            ["exercises.id"],
            name="fk_answer_drafts_exercise",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_answer_drafts_user",
        ),
        sa.PrimaryKeyConstraint("exercise_item_id"),
    )
    op.create_index(
        "ix_answer_drafts_user_exercise",
        "answer_drafts",
        ["user_id", "exercise_id"],
    )
    op.create_table(
        "answer_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("question_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("exercise_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("answer", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False),
        sa.Column("score", sa.Numeric(4, 3), nullable=False),
        sa.Column("error_cause", sa.String(24)),
        sa.Column("difficulty", sa.String(16), nullable=False),
        sa.Column("bloom_level", sa.String(16), nullable=False),
        sa.Column("attribution", postgresql.JSONB(astext_type=sa.Text())),
        sa.Column(
            "is_review",
            sa.Boolean(),
            server_default="false",
            nullable=False,
        ),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "score >= 0 AND score <= 1",
            name="ck_answer_records_score",
        ),
        sa.CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_answer_records_duration",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_answer_records_user"
        ),
        sa.ForeignKeyConstraint(
            ["question_id"],
            ["questions.id"],
            name="fk_answer_records_question",
        ),
        sa.ForeignKeyConstraint(
            ["exercise_item_id"],
            ["exercise_items.id"],
            name="fk_answer_records_item",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "exercise_item_id",
            name="uq_answer_records_item",
        ),
    )
    op.create_index(
        "ix_answer_records_user_time",
        "answer_records",
        ["user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("answer_records")
    op.drop_table("answer_drafts")
