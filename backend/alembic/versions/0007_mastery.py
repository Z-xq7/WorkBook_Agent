"""分层掌握度与历史。

Revision ID: 0007_mastery
Revises: 0006_exercise_attempts
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0007_mastery"
down_revision = "0006_exercise_attempts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "masteries",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("knowledge_point_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("bloom_level", sa.String(16), nullable=False),
        sa.Column("value", sa.Numeric(4, 3), server_default="0.300", nullable=False),
        sa.Column("window_rate", sa.Numeric(4, 3)),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("value >= 0 AND value <= 1", name="ck_masteries_value"),
        sa.CheckConstraint(
            "window_rate IS NULL OR (window_rate >= 0 AND window_rate <= 1)",
            name="ck_masteries_window",
        ),
        sa.CheckConstraint("version >= 1", name="ck_masteries_version"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_masteries_user"),
        sa.ForeignKeyConstraint(
            ["knowledge_point_id"], ["knowledge_points.id"], name="fk_masteries_kp"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "knowledge_point_id", "bloom_level", name="uq_masteries_user_kp_bloom"
        ),
    )
    op.create_index("ix_masteries_user_time", "masteries", ["user_id", "updated_at"])
    op.create_index("ix_masteries_kp", "masteries", ["knowledge_point_id"])
    op.create_table(
        "mastery_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("knowledge_point_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("bloom_level", sa.String(16), nullable=False),
        sa.Column("answer_record_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("before_value", sa.Numeric(4, 3), nullable=False),
        sa.Column("after_value", sa.Numeric(4, 3), nullable=False),
        sa.Column("window_rate", sa.Numeric(4, 3), nullable=False),
        sa.Column("params_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "before_value >= 0 AND before_value <= 1", name="ck_mastery_history_before"
        ),
        sa.CheckConstraint(
            "after_value >= 0 AND after_value <= 1", name="ck_mastery_history_after"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_mastery_history_user"),
        sa.ForeignKeyConstraint(
            ["knowledge_point_id"], ["knowledge_points.id"], name="fk_mastery_history_kp"
        ),
        sa.ForeignKeyConstraint(
            ["answer_record_id"], ["answer_records.id"], name="fk_mastery_history_answer"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "answer_record_id",
            "knowledge_point_id",
            "bloom_level",
            name="uq_mastery_history_answer_kp_bloom",
        ),
    )
    op.create_index(
        "ix_mastery_history_unit_time",
        "mastery_history",
        ["user_id", "knowledge_point_id", "bloom_level", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("mastery_history")
    op.drop_table("masteries")
