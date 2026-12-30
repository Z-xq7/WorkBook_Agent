"""练习作答模式（练习 / 考试）。

Revision ID: 0020_exercise_mode
Revises: 0019_markdown_wrong_export
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0020_exercise_mode"
down_revision = "0019_markdown_wrong_export"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "exercises",
        sa.Column(
            "mode",
            sa.String(length=16),
            nullable=False,
            server_default="practice",
        ),
    )
    op.create_check_constraint(
        "ck_exercises_mode",
        "exercises",
        "mode IN ('practice','exam')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_exercises_mode", "exercises", type_="check")
    op.drop_column("exercises", "mode")
