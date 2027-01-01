"""助手消息生成状态（complete / stopped / interrupted）。

Revision ID: 0022_assistant_message_status
Revises: 0021_assistant_attachments
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0022_assistant_message_status"
down_revision = "0021_assistant_attachments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "assistant_messages",
        sa.Column(
            "status",
            sa.String(16),
            nullable=False,
            server_default=sa.text("'complete'"),
        ),
    )
    op.create_check_constraint(
        "ck_assistant_messages_status",
        "assistant_messages",
        "status IN ('complete','stopped','interrupted')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_assistant_messages_status", "assistant_messages", type_="check"
    )
    op.drop_column("assistant_messages", "status")
