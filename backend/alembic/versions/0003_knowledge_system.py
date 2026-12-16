"""知识体系、前置关系与统一审计表。

Revision ID: 0003_knowledge_system
Revises: 0002_login_lockouts
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0003_knowledge_system"
down_revision = "0002_login_lockouts"
branch_labels = None
depends_on = None

BLOOM_VALUES = (
    '["remember"]',
    '["understand"]',
    '["apply"]',
    '["analyze"]',
    '["remember","understand"]',
    '["remember","apply"]',
    '["remember","analyze"]',
    '["understand","apply"]',
    '["understand","analyze"]',
    '["apply","analyze"]',
)


def upgrade() -> None:
    op.create_table(
        "subjects",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.String(1000), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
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
        sa.CheckConstraint("sort_order >= 0", name="ck_subjects_sort_order"),
        sa.CheckConstraint("code ~ '^[a-z][a-z0-9._-]{0,63}$'", name="ck_subjects_code"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_subjects_code"),
    )
    op.create_table(
        "chapters",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.String(1000), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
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
        sa.CheckConstraint("sort_order >= 0", name="ck_chapters_sort_order"),
        sa.CheckConstraint("code ~ '^[a-z][a-z0-9._-]{0,63}$'", name="ck_chapters_code"),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], name="fk_chapters_subject"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "subject_id", name="uq_chapters_id_subject"),
        sa.UniqueConstraint("subject_id", "code", name="uq_chapters_subject_code"),
    )
    op.create_index(
        "ix_chapters_subject_order",
        "chapters",
        ["subject_id", "sort_order", "code"],
    )
    bloom_values = ", ".join(f"'{value}'::jsonb" for value in BLOOM_VALUES)
    op.create_table(
        "knowledge_points",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chapter_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.String(1000), nullable=True),
        sa.Column("reference_difficulty", sa.String(16), nullable=False),
        sa.Column("bloom_levels", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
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
        sa.CheckConstraint("sort_order >= 0", name="ck_knowledge_points_sort_order"),
        sa.CheckConstraint(
            "code ~ '^[a-z][a-z0-9._-]{0,63}$'",
            name="ck_knowledge_points_code",
        ),
        sa.CheckConstraint(
            "reference_difficulty IN ('basic', 'intermediate', 'advanced')",
            name="ck_knowledge_points_difficulty",
        ),
        sa.CheckConstraint(
            f"bloom_levels IN ({bloom_values})",
            name="ck_knowledge_points_bloom_levels",
        ),
        sa.ForeignKeyConstraint(
            ["chapter_id", "subject_id"],
            ["chapters.id", "chapters.subject_id"],
            name="fk_knowledge_points_chapter_subject",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "subject_id", name="uq_knowledge_points_id_subject"),
        sa.UniqueConstraint("subject_id", "code", name="uq_knowledge_points_subject_code"),
    )
    op.create_index(
        "ix_knowledge_points_chapter_order",
        "knowledge_points",
        ["chapter_id", "sort_order", "code"],
    )
    op.create_index(
        "ix_knowledge_points_subject_active",
        "knowledge_points",
        ["subject_id", "is_active"],
    )
    op.create_table(
        "kp_relations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("prerequisite_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("knowledge_point_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("strength", sa.Numeric(3, 2), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "prerequisite_id <> knowledge_point_id",
            name="ck_kp_relations_distinct",
        ),
        sa.CheckConstraint(
            "strength >= 0.01 AND strength <= 1.00",
            name="ck_kp_relations_strength",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_kp_relations_created_by"),
        sa.ForeignKeyConstraint(
            ["knowledge_point_id", "subject_id"],
            ["knowledge_points.id", "knowledge_points.subject_id"],
            name="fk_kp_relations_dependent_subject",
        ),
        sa.ForeignKeyConstraint(
            ["prerequisite_id", "subject_id"],
            ["knowledge_points.id", "knowledge_points.subject_id"],
            name="fk_kp_relations_prerequisite_subject",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "prerequisite_id",
            "knowledge_point_id",
            name="uq_kp_relations_pair",
        ),
    )
    op.create_index(
        "ix_kp_relations_dependent",
        "kp_relations",
        ["knowledge_point_id"],
    )
    op.create_index(
        "ix_kp_relations_prerequisite",
        "kp_relations",
        ["prerequisite_id"],
    )
    op.create_table(
        "audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("target_type", sa.String(48), nullable=False),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("before", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("after", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
            name="fk_audit_logs_actor",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_audit_logs_target_time",
        "audit_logs",
        ["target_type", "target_id", "created_at"],
    )
    op.create_index(
        "ix_audit_logs_actor_time",
        "audit_logs",
        ["actor_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_audit_logs_actor_time", table_name="audit_logs")
    op.drop_index("ix_audit_logs_target_time", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index("ix_kp_relations_prerequisite", table_name="kp_relations")
    op.drop_index("ix_kp_relations_dependent", table_name="kp_relations")
    op.drop_table("kp_relations")
    op.drop_index("ix_knowledge_points_subject_active", table_name="knowledge_points")
    op.drop_index("ix_knowledge_points_chapter_order", table_name="knowledge_points")
    op.drop_table("knowledge_points")
    op.drop_index("ix_chapters_subject_order", table_name="chapters")
    op.drop_table("chapters")
    op.drop_table("subjects")
