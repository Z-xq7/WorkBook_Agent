"""AI 学习助手消息附件表。

Revision ID: 0021_assistant_attachments
Revises: 0020_exercise_mode
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0021_assistant_attachments"
down_revision = "0020_exercise_mode"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_attachments",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("media_type", sa.String(128), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.Column("content_text", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("file_size >= 0", name="ck_assistant_attachments_size"),
        sa.CheckConstraint("char_count >= 0", name="ck_assistant_attachments_chars"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_assistant_attachments_user",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["assistant_messages.id"],
            name="fk_assistant_attachments_message",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_assistant_attachments_user_time",
        "assistant_attachments",
        ["user_id", "created_at"],
    )
    op.create_index(
        "ix_assistant_attachments_message",
        "assistant_attachments",
        ["message_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_assistant_attachments_message", table_name="assistant_attachments"
    )
    op.drop_index(
        "ix_assistant_attachments_user_time", table_name="assistant_attachments"
    )
    op.drop_table("assistant_attachments")
