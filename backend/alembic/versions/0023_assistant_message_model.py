"""助手消息使用的模型名称。

Revision ID: 0023_assistant_message_model
Revises: 0022_assistant_message_status
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0023_assistant_message_model"
down_revision = "0022_assistant_message_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "assistant_messages",
        sa.Column("model", sa.String(64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("assistant_messages", "model")
