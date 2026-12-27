"""参考评分题与参考评分记录。

Revision ID: 0018_reference_grading
Revises: 0017_user_settings
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0018_reference_grading"
down_revision = "0017_user_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_questions_type", "questions", type_="check")
    op.create_check_constraint(
        "ck_questions_type",
        "questions",
        "type IN ('single_choice','multiple_choice','judge',"
        "'fill_blank','code_fill','short_answer','coding')",
    )
    op.drop_constraint(
        "ck_preset_papers_question_type", "preset_papers", type_="check"
    )
    op.create_check_constraint(
        "ck_preset_papers_question_type",
        "preset_papers",
        "question_type IS NULL OR question_type IN "
        "('single_choice','multiple_choice','judge','fill_blank','code_fill',"
        "'short_answer','coding')",
    )
    op.create_table(
        "reference_grades",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column(
            "answer_record_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "exercise_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default="pending",
            nullable=False,
        ),
        sa.Column(
            "attempts", sa.Integer(), server_default="0", nullable=False
        ),
        sa.Column("score", sa.SmallInteger(), nullable=True),
        sa.Column(
            "points",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("prompt_version", sa.String(length=32), nullable=True),
        sa.Column("error_message", sa.String(length=200), nullable=True),
        sa.Column("worker_id", sa.String(length=128), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending','running','completed','failed')",
            name="ck_reference_grades_status",
        ),
        sa.CheckConstraint(
            "attempts >= 0", name="ck_reference_grades_attempts"
        ),
        sa.CheckConstraint(
            "score IS NULL OR (score >= 0 AND score <= 5)",
            name="ck_reference_grades_score",
        ),
        sa.ForeignKeyConstraint(
            ["answer_record_id"],
            ["answer_records.id"],
            name="fk_reference_grades_answer",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["exercise_id"],
            ["exercises.id"],
            name="fk_reference_grades_exercise",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_reference_grades_user",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "answer_record_id", name="uq_reference_grades_answer"
        ),
    )
    op.create_index(
        "ix_reference_grades_claim",
        "reference_grades",
        ["status", "created_at"],
    )
    op.create_index(
        "ix_reference_grades_exercise",
        "reference_grades",
        ["exercise_id"],
    )
    op.create_index(
        "ix_reference_grades_user",
        "reference_grades",
        ["user_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_reference_grades_user", table_name="reference_grades")
    op.drop_index("ix_reference_grades_exercise", table_name="reference_grades")
    op.drop_index("ix_reference_grades_claim", table_name="reference_grades")
    op.drop_table("reference_grades")
    op.drop_constraint(
        "ck_preset_papers_question_type", "preset_papers", type_="check"
    )
    op.create_check_constraint(
        "ck_preset_papers_question_type",
        "preset_papers",
        "question_type IS NULL OR question_type IN "
        "('single_choice','multiple_choice','judge','fill_blank','code_fill')",
    )
    op.drop_constraint("ck_questions_type", "questions", type_="check")
    op.create_check_constraint(
        "ck_questions_type",
        "questions",
        "type IN ('single_choice','multiple_choice','judge',"
        "'fill_blank','code_fill','short_answer')",
    )
