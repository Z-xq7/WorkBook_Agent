"""练习册导出记录与文件索引两张新表。

Revision ID: 0012_workbook_exports
Revises: 0011_preset_papers
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0012_workbook_exports"
down_revision = "0011_preset_papers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workbooks",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_name", sa.String(128), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(128), nullable=False),
        sa.Column(
            "formats",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("item_count", sa.Integer(), nullable=False),
        sa.Column(
            "replaced_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source IN ('preset_paper','exercise')",
            name="ck_workbooks_source",
        ),
        sa.CheckConstraint("item_count >= 1", name="ck_workbooks_item_count"),
        sa.CheckConstraint(
            "replaced_count >= 0", name="ck_workbooks_replaced_count"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_workbooks_user"
        ),
        sa.ForeignKeyConstraint(
            ["subject_id"], ["subjects.id"], name="fk_workbooks_subject"
        ),
        sa.ForeignKeyConstraint(
            ["task_id"], ["generation_tasks.id"], name="fk_workbooks_task"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("task_id"),
    )
    op.create_index(
        "ix_workbooks_user_time",
        "workbooks",
        ["user_id", sa.desc("created_at"), sa.desc("id")],
    )
    op.create_index(
        "ix_workbooks_source",
        "workbooks",
        ["source", "source_id"],
    )
    op.create_table(
        "workbook_files",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workbook_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("format", sa.String(16), nullable=False),
        sa.Column("storage_key", sa.String(255), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('question','answer')", name="ck_workbook_files_kind"
        ),
        sa.CheckConstraint(
            "format IN ('docx','pdf')", name="ck_workbook_files_format"
        ),
        sa.CheckConstraint("size_bytes >= 1", name="ck_workbook_files_size"),
        sa.ForeignKeyConstraint(
            ["workbook_id"],
            ["workbooks.id"],
            name="fk_workbook_files_workbook",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workbook_id",
            "kind",
            "format",
            name="uq_workbook_files_kind_format",
        ),
    )
    op.create_index(
        "ix_workbook_files_workbook",
        "workbook_files",
        ["workbook_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_workbook_files_workbook", table_name="workbook_files"
    )
    op.drop_table("workbook_files")
    op.drop_index("ix_workbooks_source", table_name="workbooks")
    op.drop_index("ix_workbooks_user_time", table_name="workbooks")
    op.drop_table("workbooks")
