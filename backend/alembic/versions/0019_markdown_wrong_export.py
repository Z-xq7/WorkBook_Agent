"""Markdown 导出与错题导出约束调整。

Revision ID: 0019_markdown_wrong_export
Revises: 0018_reference_grading
"""

from __future__ import annotations

from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0019_markdown_wrong_export"
down_revision = "0018_reference_grading"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_workbooks_source", "workbooks", type_="check")
    op.create_check_constraint(
        "ck_workbooks_source",
        "workbooks",
        "source IN ('preset_paper','exercise','wrong_questions')",
    )
    op.alter_column(
        "workbooks",
        "subject_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
    )
    op.alter_column(
        "workbooks",
        "source_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
    )
    op.drop_constraint(
        "ck_workbook_files_kind", "workbook_files", type_="check"
    )
    op.create_check_constraint(
        "ck_workbook_files_kind",
        "workbook_files",
        "kind IN ('question','answer','wrong')",
    )
    op.drop_constraint(
        "ck_workbook_files_format", "workbook_files", type_="check"
    )
    op.create_check_constraint(
        "ck_workbook_files_format",
        "workbook_files",
        "format IN ('docx','pdf','markdown')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_workbook_files_format", "workbook_files", type_="check"
    )
    op.create_check_constraint(
        "ck_workbook_files_format",
        "workbook_files",
        "format IN ('docx','pdf')",
    )
    op.drop_constraint(
        "ck_workbook_files_kind", "workbook_files", type_="check"
    )
    op.create_check_constraint(
        "ck_workbook_files_kind",
        "workbook_files",
        "kind IN ('question','answer')",
    )
    op.alter_column(
        "workbooks",
        "source_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
    )
    op.alter_column(
        "workbooks",
        "subject_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
    )
    op.drop_constraint("ck_workbooks_source", "workbooks", type_="check")
    op.create_check_constraint(
        "ck_workbooks_source",
        "workbooks",
        "source IN ('preset_paper','exercise')",
    )
