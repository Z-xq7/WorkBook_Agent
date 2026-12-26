"""用户设置表。

Revision ID: 0017_user_settings
Revises: 0016_question_feedback
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0017_user_settings"
down_revision = "0016_question_feedback"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_settings",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("nickname", sa.String(length=32), nullable=True),
        sa.Column(
            "gender",
            sa.String(length=16),
            nullable=False,
            server_default="unspecified",
        ),
        sa.Column("age", sa.SmallInteger(), nullable=True),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("student_no", sa.String(length=32), nullable=True),
        sa.Column(
            "preferences",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("deletion_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deletion_scheduled_at", sa.DateTime(timezone=True), nullable=True),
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
            "gender IN ('unspecified','male','female','other')",
            name="ck_user_settings_gender",
        ),
        sa.CheckConstraint(
            "age IS NULL OR (age >= 10 AND age <= 100)",
            name="ck_user_settings_age",
        ),
        sa.CheckConstraint(
            "(deletion_requested_at IS NULL) = (deletion_scheduled_at IS NULL)",
            name="ck_user_settings_deletion_pair",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_user_settings_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_index(
        "uq_user_settings_email_lower",
        "user_settings",
        [sa.text("lower(email)")],
        unique=True,
        postgresql_where=sa.text("email IS NOT NULL"),
    )
    op.create_index(
        "ix_user_settings_deletion_due",
        "user_settings",
        ["deletion_scheduled_at"],
        unique=False,
        postgresql_where=sa.text("deletion_requested_at IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_user_settings_deletion_due",
        table_name="user_settings",
        postgresql_where=sa.text("deletion_requested_at IS NOT NULL"),
    )
    op.drop_index(
        "uq_user_settings_email_lower",
        table_name="user_settings",
        postgresql_where=sa.text("email IS NOT NULL"),
    )
    op.drop_table("user_settings")
