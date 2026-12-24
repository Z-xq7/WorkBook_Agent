"""AI 学习助手会话、消息、工具调用与讲解缓存表。

Revision ID: 0014_assistant
Revises: 0013_user_model_settings
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0014_assistant"
down_revision = "0013_user_model_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_conversations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(64), server_default="新会话", nullable=False),
        sa.Column("status", sa.String(16), server_default="active", nullable=False),
        sa.Column("turn_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tokens_in", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tokens_out", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cost_yuan", sa.Numeric(12, 6), server_default="0", nullable=False),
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
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('active','ended')", name="ck_assistant_conversations_status"
        ),
        sa.CheckConstraint("turn_count >= 0", name="ck_assistant_conversations_turns"),
        sa.CheckConstraint("tokens_in >= 0", name="ck_assistant_conversations_tokens_in"),
        sa.CheckConstraint("tokens_out >= 0", name="ck_assistant_conversations_tokens_out"),
        sa.CheckConstraint("cost_yuan >= 0", name="ck_assistant_conversations_cost"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_assistant_conversations_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_assistant_conversations_user_time",
        "assistant_conversations",
        ["user_id", "created_at", "id"],
    )
    op.create_index(
        "ix_assistant_conversations_user_day",
        "assistant_conversations",
        ["user_id", "created_at"],
    )

    op.create_table(
        "assistant_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("seq >= 1", name="ck_assistant_messages_seq"),
        sa.CheckConstraint(
            "role IN ('user','assistant')", name="ck_assistant_messages_role"
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["assistant_conversations.id"],
            name="fk_assistant_messages_conversation",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "conversation_id", "seq", name="uq_assistant_messages_conv_seq"
        ),
    )
    op.create_index(
        "ix_assistant_messages_conv", "assistant_messages", ["conversation_id", "seq"]
    )

    op.create_table(
        "tool_calls",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("tool_name", sa.String(48), nullable=False),
        sa.Column(
            "args",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("refusal_reason", sa.String(32), nullable=True),
        sa.Column("card", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("result_summary", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("hit", sa.Boolean(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("cost_yuan", sa.Numeric(12, 6), server_default="0", nullable=False),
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
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("seq >= 1", name="ck_tool_calls_seq"),
        sa.CheckConstraint(
            "status IN ('awaiting_confirm','succeeded','failed','rejected','refused')",
            name="ck_tool_calls_status",
        ),
        sa.CheckConstraint("cost_yuan >= 0", name="ck_tool_calls_cost"),
        sa.CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0", name="ck_tool_calls_latency"
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["assistant_conversations.id"],
            name="fk_tool_calls_conversation",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["assistant_messages.id"],
            name="fk_tool_calls_message",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_tool_calls_user", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("conversation_id", "seq", name="uq_tool_calls_conv_seq"),
        sa.UniqueConstraint("message_id", "seq", name="uq_tool_calls_message_seq"),
    )
    op.create_index("ix_tool_calls_conv", "tool_calls", ["conversation_id", "seq"])
    op.create_index(
        "ix_tool_calls_name_time", "tool_calls", ["tool_name", "created_at"]
    )

    op.create_table(
        "ai_response_cache",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("question_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("question_version", sa.Integer(), nullable=False),
        sa.Column("context_hash", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("level", sa.SmallInteger(), server_default="1", nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("model", sa.String(64), nullable=True),
        sa.Column("tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "question_version >= 0", name="ck_ai_response_cache_version"
        ),
        sa.CheckConstraint(
            "kind IN ('hint','explain')", name="ck_ai_response_cache_kind"
        ),
        sa.CheckConstraint(
            "level >= 1 AND level <= 3", name="ck_ai_response_cache_level"
        ),
        sa.CheckConstraint("tokens >= 0", name="ck_ai_response_cache_tokens"),
        sa.ForeignKeyConstraint(
            ["question_id"],
            ["questions.id"],
            name="fk_ai_response_cache_question",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "question_id",
            "question_version",
            "kind",
            "level",
            "context_hash",
            name="uq_ai_response_cache_key",
        ),
    )


def downgrade() -> None:
    op.drop_table("ai_response_cache")
    op.drop_index("ix_tool_calls_name_time", table_name="tool_calls")
    op.drop_index("ix_tool_calls_conv", table_name="tool_calls")
    op.drop_table("tool_calls")
    op.drop_index("ix_assistant_messages_conv", table_name="assistant_messages")
    op.drop_table("assistant_messages")
    op.drop_index(
        "ix_assistant_conversations_user_day", table_name="assistant_conversations"
    )
    op.drop_index(
        "ix_assistant_conversations_user_time", table_name="assistant_conversations"
    )
    op.drop_table("assistant_conversations")
