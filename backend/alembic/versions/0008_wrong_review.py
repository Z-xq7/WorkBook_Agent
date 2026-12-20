"""错题本与间隔复习。"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0008_wrong_review"
down_revision = "0007_mastery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wrong_questions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("question_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("last_exercise_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("last_answer_record_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("wrong_count", sa.Integer(), nullable=False),
        sa.Column("error_cause", sa.String(24)),
        sa.Column("interval_round", sa.Integer(), nullable=False),
        sa.Column("consecutive_correct", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("is_favorite", sa.Boolean(), nullable=False),
        sa.Column(
            "last_wrong_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("status IN ('active','mastered','removed')", name="ck_wrong_status"),
        sa.CheckConstraint("wrong_count >= 1", name="ck_wrong_count"),
        sa.CheckConstraint("interval_round >= 0", name="ck_wrong_round"),
        sa.CheckConstraint("consecutive_correct >= 0", name="ck_wrong_consecutive"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_wrong_user"),
        sa.ForeignKeyConstraint(["question_id"], ["questions.id"], name="fk_wrong_question"),
        sa.ForeignKeyConstraint(
            ["last_exercise_item_id"], ["exercise_items.id"], name="fk_wrong_item"
        ),
        sa.ForeignKeyConstraint(
            ["last_answer_record_id"], ["answer_records.id"], name="fk_wrong_answer"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "question_id", name="uq_wrong_user_question"),
    )
    op.create_index(
        "ix_wrong_user_status_time", "wrong_questions", ["user_id", "status", "last_wrong_at"]
    )
    op.create_table(
        "review_plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("wrong_question_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("answer_record_id", postgresql.UUID(as_uuid=True)),
        sa.CheckConstraint("round >= 1", name="ck_review_round"),
        sa.CheckConstraint(
            "status IN ('pending','completed','cancelled')", name="ck_review_status"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_review_user"),
        sa.ForeignKeyConstraint(
            ["wrong_question_id"],
            ["wrong_questions.id"],
            name="fk_review_wrong",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["answer_record_id"], ["answer_records.id"], name="fk_review_answer"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("wrong_question_id", "round", name="uq_review_wrong_round"),
    )
    op.create_index("ix_review_today", "review_plans", ["user_id", "status", "due_date"])
    op.create_index(
        "uq_review_pending_wrong",
        "review_plans",
        ["wrong_question_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_table("review_plans")
    op.drop_table("wrong_questions")
