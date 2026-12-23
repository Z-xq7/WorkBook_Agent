"""预置练习册三张新表。

Revision ID: 0011_preset_papers
Revises: 0010_variant_parent
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0011_preset_papers"
down_revision = "0010_variant_parent"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "preset_papers",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(128), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("question_type", sa.String(24), nullable=True),
        sa.Column("chapter_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "knowledge_point_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("target_count", sa.Integer(), nullable=False),
        sa.Column(
            "difficulty_ratio",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("est_minutes", sa.Integer(), nullable=False),
        sa.Column("intro", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(20),
            server_default="draft",
            nullable=False,
        ),
        sa.Column(
            "version",
            sa.Integer(),
            server_default="1",
            nullable=False,
        ),
        sa.Column(
            "sort_no",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "last_validated_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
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
            "kind IN ('kp_drill','chapter','type_drill','mock')",
            name="ck_preset_papers_kind",
        ),
        sa.CheckConstraint(
            "question_type IS NULL OR question_type IN "
            "('single_choice','multiple_choice','judge','fill_blank','code_fill')",
            name="ck_preset_papers_question_type",
        ),
        sa.CheckConstraint(
            "target_count >= 5 AND target_count <= 30",
            name="ck_preset_papers_target_count",
        ),
        sa.CheckConstraint(
            "est_minutes >= 1 AND est_minutes <= 600",
            name="ck_preset_papers_est_minutes",
        ),
        sa.CheckConstraint(
            "status IN ('draft','published','maintenance','offline')",
            name="ck_preset_papers_status",
        ),
        sa.CheckConstraint("version >= 1", name="ck_preset_papers_version"),
        sa.CheckConstraint("sort_no >= 0", name="ck_preset_papers_sort_no"),
        sa.ForeignKeyConstraint(
            ["subject_id"], ["subjects.id"], name="fk_preset_papers_subject"
        ),
        sa.ForeignKeyConstraint(
            ["chapter_id"], ["chapters.id"], name="fk_preset_papers_chapter"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_preset_papers_shelf",
        "preset_papers",
        ["subject_id", "status", "sort_no"],
    )
    op.create_index(
        "ix_preset_papers_subject_kind",
        "preset_papers",
        ["subject_id", "kind", "status"],
    )
    op.create_table(
        "preset_paper_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("paper_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("question_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("question_version", sa.Integer(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column(
            "add_way",
            sa.String(16),
            server_default="manual",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "question_version >= 1",
            name="ck_preset_paper_items_version",
        ),
        sa.CheckConstraint("seq >= 1", name="ck_preset_paper_items_seq"),
        sa.CheckConstraint(
            "add_way IN ('manual','ai_fill','replaced')",
            name="ck_preset_paper_items_add_way",
        ),
        sa.ForeignKeyConstraint(
            ["paper_id"],
            ["preset_papers.id"],
            name="fk_preset_paper_items_paper",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["question_id"],
            ["questions.id"],
            name="fk_preset_paper_items_question",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("paper_id", "seq", name="uq_preset_paper_item_seq"),
    )
    op.create_index(
        "ix_preset_paper_item_question",
        "preset_paper_items",
        ["question_id"],
    )
    op.create_table(
        "preset_paper_attempts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("paper_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("exercise_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("paper_version", sa.Integer(), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("append_requested", sa.Integer(), nullable=False),
        sa.Column("appended_count", sa.Integer(), nullable=False),
        sa.Column("replaced_count", sa.Integer(), nullable=False),
        sa.Column("item_count", sa.Integer(), nullable=False),
        sa.Column(
            "source_counts",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("correct_count", sa.Integer(), nullable=True),
        sa.Column("correct_rate", sa.Numeric(4, 3), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "paper_version >= 1",
            name="ck_preset_attempt_paper_version",
        ),
        sa.CheckConstraint(
            "mode IN ('preset','hybrid')", name="ck_preset_attempt_mode"
        ),
        sa.CheckConstraint(
            "append_requested >= 0 AND append_requested <= 10",
            name="ck_preset_attempt_append_requested",
        ),
        sa.CheckConstraint(
            "appended_count >= 0 AND appended_count <= 10",
            name="ck_preset_attempt_appended_count",
        ),
        sa.CheckConstraint(
            "replaced_count >= 0", name="ck_preset_attempt_replaced_count"
        ),
        sa.CheckConstraint("item_count >= 1", name="ck_preset_attempt_item_count"),
        sa.CheckConstraint(
            "correct_count IS NULL OR correct_count >= 0",
            name="ck_preset_attempt_correct_count",
        ),
        sa.CheckConstraint(
            "correct_rate IS NULL OR (correct_rate >= 0 AND correct_rate <= 1)",
            name="ck_preset_attempt_correct_rate",
        ),
        sa.CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_preset_attempt_duration",
        ),
        sa.ForeignKeyConstraint(
            ["paper_id"], ["preset_papers.id"], name="fk_preset_attempt_paper"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_preset_attempt_user"
        ),
        sa.ForeignKeyConstraint(
            ["exercise_id"],
            ["exercises.id"],
            name="fk_preset_attempt_exercise",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("exercise_id", name="uq_preset_attempt_exercise"),
    )
    op.create_index(
        "ix_preset_attempt_user_time",
        "preset_paper_attempts",
        ["user_id", "created_at"],
    )
    op.create_index(
        "ix_preset_attempt_paper_user",
        "preset_paper_attempts",
        ["paper_id", "user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_preset_attempt_paper_user", table_name="preset_paper_attempts"
    )
    op.drop_index("ix_preset_attempt_user_time", table_name="preset_paper_attempts")
    op.drop_table("preset_paper_attempts")
    op.drop_index("ix_preset_paper_item_question", table_name="preset_paper_items")
    op.drop_table("preset_paper_items")
    op.drop_index("ix_preset_papers_subject_kind", table_name="preset_papers")
    op.drop_index("ix_preset_papers_shelf", table_name="preset_papers")
    op.drop_table("preset_papers")
