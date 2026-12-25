"""题目反馈记录表。

Revision ID: 0016_question_feedback
Revises: 0015_question_tutor
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0016_question_feedback"
down_revision = "0015_question_tutor"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "question_feedbacks",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("question_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("exercise_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("feedback_type", sa.String(32), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "status", sa.String(16), nullable=False, server_default="pending"
        ),
        sa.Column("resolution_kind", sa.String(24), nullable=True),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("resolved_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "resolved_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "feedback_type IN ('wrong_answer','ambiguous_stem',"
            "'out_of_scope','duplicate','difficulty_mismatch',"
            "'wrong_knowledge_point','other')",
            name="ck_question_feedbacks_type",
        ),
        sa.CheckConstraint(
            "status IN ('pending','adopted','rejected')",
            name="ck_question_feedbacks_status",
        ),
        sa.CheckConstraint(
            "description IS NULL OR (char_length(description) >= 1 "
            "AND char_length(description) <= 500)",
            name="ck_question_feedbacks_description_len",
        ),
        sa.CheckConstraint(
            "feedback_type <> 'other' OR description IS NOT NULL",
            name="ck_question_feedbacks_other_description",
        ),
        sa.CheckConstraint(
            "resolution_note IS NULL "
            "OR char_length(resolution_note) <= 500",
            name="ck_question_feedbacks_note_len",
        ),
        sa.CheckConstraint(
            "(status = 'adopted' AND resolution_kind IS NOT NULL "
            "AND resolution_kind IN "
            "('question_edit','knowledge_edit','question_discarded')) "
            "OR (status <> 'adopted' AND resolution_kind IS NULL)",
            name="ck_question_feedbacks_resolution",
        ),
        sa.ForeignKeyConstraint(
            ["question_id"],
            ["questions.id"],
            name="fk_question_feedbacks_question",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_question_feedbacks_user",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["exercise_id"],
            ["exercises.id"],
            name="fk_question_feedbacks_exercise",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["resolved_by"],
            ["users.id"],
            name="fk_question_feedbacks_resolved_by",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "question_id",
            "feedback_type",
            name="uq_question_feedbacks_user_question_type",
        ),
    )
    op.create_index(
        "ix_question_feedbacks_question_status",
        "question_feedbacks",
        ["question_id", "status", "created_at", "id"],
    )
    op.create_index(
        "ix_question_feedbacks_user_created",
        "question_feedbacks",
        ["user_id", "created_at", "id"],
    )
    op.create_index(
        "ix_question_feedbacks_user_unread",
        "question_feedbacks",
        ["user_id", "resolved_at", "id"],
        postgresql_where=sa.text(
            "status <> 'pending' AND read_at IS NULL"
        ),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_question_feedbacks_user_unread",
        table_name="question_feedbacks",
    )
    op.drop_index(
        "ix_question_feedbacks_user_created",
        table_name="question_feedbacks",
    )
    op.drop_index(
        "ix_question_feedbacks_question_status",
        table_name="question_feedbacks",
    )
    op.drop_table("question_feedbacks")
