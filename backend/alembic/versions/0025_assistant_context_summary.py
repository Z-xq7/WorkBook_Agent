"""助手会话内早期摘要与摘要覆盖序号。

Revision ID: 0025_assistant_context_summary
Revises: 0024_user_model_configs
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0025_assistant_context_summary"
down_revision = "0024_user_model_configs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "assistant_conversations",
        sa.Column("context_summary", sa.Text(), nullable=True),
    )
    op.add_column(
        "assistant_conversations",
        sa.Column(
            "context_summary_through_seq",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.create_check_constraint(
        "ck_assistant_conversations_summary_seq",
        "assistant_conversations",
        "context_summary_through_seq >= 0",
    )
    op.create_check_constraint(
        "ck_assistant_conversations_summary_len",
        "assistant_conversations",
        "context_summary IS NULL OR char_length(context_summary) <= 800",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_assistant_conversations_summary_len",
        "assistant_conversations",
        type_="check",
    )
    op.drop_constraint(
        "ck_assistant_conversations_summary_seq",
        "assistant_conversations",
        type_="check",
    )
    op.drop_column("assistant_conversations", "context_summary_through_seq")
    op.drop_column("assistant_conversations", "context_summary")
