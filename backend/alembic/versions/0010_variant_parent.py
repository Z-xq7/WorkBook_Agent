"""增加变式题父题关联。

Revision ID: 0010_variant_parent
Revises: 0009_review_attempts
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0010_variant_parent"
down_revision = "0009_review_attempts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "questions",
        sa.Column(
            "parent_question_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.create_foreign_key(
        "fk_questions_parent",
        "questions",
        "questions",
        ["parent_question_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_questions_parent_question",
        "questions",
        ["parent_question_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_questions_parent_question", table_name="questions")
    op.drop_constraint(
        "fk_questions_parent",
        "questions",
        type_="foreignkey",
    )
    op.drop_column("questions", "parent_question_id")
