"""允许同一间隔轮次产生新的复习尝试。

Revision ID: 0009_review_attempts
Revises: 0008_wrong_review
"""

from __future__ import annotations

from alembic import op

revision = "0009_review_attempts"
down_revision = "0008_wrong_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("uq_review_wrong_round", "review_plans", type_="unique")
    op.create_index(
        "ix_review_wrong_round",
        "review_plans",
        ["wrong_question_id", "round"],
    )


def downgrade() -> None:
    op.drop_index("ix_review_wrong_round", table_name="review_plans")
    op.create_unique_constraint(
        "uq_review_wrong_round",
        "review_plans",
        ["wrong_question_id", "round"],
    )
