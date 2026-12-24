"""用户自定义模型配置与模型用量来源列。

Revision ID: 0013_user_model_settings
Revises: 0012_workbook_exports
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0013_user_model_settings"
down_revision = "0012_workbook_exports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_model_settings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scope", sa.String(16), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("api_base", sa.String(255), nullable=True),
        sa.Column("model", sa.String(64), nullable=True),
        sa.Column("api_key_ciphertext", sa.LargeBinary(), nullable=True),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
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
            "scope IN ('generation','assistant')",
            name="ck_user_model_settings_scope",
        ),
        sa.CheckConstraint(
            "enabled = false OR (api_base IS NOT NULL AND model IS NOT NULL "
            "AND api_key_ciphertext IS NOT NULL)",
            name="ck_user_model_settings_enabled_complete",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_user_model_settings_user", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "scope", name="uq_user_model_settings_user_scope"),
    )
    op.add_column(
        "model_usages",
        sa.Column(
            "model_source",
            sa.String(16),
            server_default="official",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_model_usages_model_source",
        "model_usages",
        "model_source IN ('official','custom')",
    )
    op.create_index(
        "ix_model_usages_feature_source_time",
        "model_usages",
        ["feature", "model_source", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_model_usages_feature_source_time", table_name="model_usages")
    op.drop_constraint("ck_model_usages_model_source", "model_usages", type_="check")
    op.drop_column("model_usages", "model_source")
    op.drop_table("user_model_settings")
