"""AI 学习助手的会话、消息、工具调用与讲解缓存模型。"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db import Base


class AssistantConversationRecord(Base):
    __tablename__ = "assistant_conversations"
    __table_args__ = (
        CheckConstraint("status IN ('active','ended')", name="ck_assistant_conversations_status"),
        CheckConstraint("turn_count >= 0", name="ck_assistant_conversations_turns"),
        CheckConstraint("tokens_in >= 0", name="ck_assistant_conversations_tokens_in"),
        CheckConstraint("tokens_out >= 0", name="ck_assistant_conversations_tokens_out"),
        CheckConstraint("cost_yuan >= 0", name="ck_assistant_conversations_cost"),
        CheckConstraint(
            "context_summary_through_seq >= 0",
            name="ck_assistant_conversations_summary_seq",
        ),
        CheckConstraint(
            "context_summary IS NULL OR char_length(context_summary) <= 800",
            name="ck_assistant_conversations_summary_len",
        ),
        Index(
            "ix_assistant_conversations_user_time",
            "user_id",
            "created_at",
            "id",
        ),
        Index("ix_assistant_conversations_user_day", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_assistant_conversations_user", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(64), nullable=False, default="新会话")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    turn_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost_yuan: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    context_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    context_summary_through_seq: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )


class AssistantMessageRecord(Base):
    __tablename__ = "assistant_messages"
    __table_args__ = (
        CheckConstraint("seq >= 1", name="ck_assistant_messages_seq"),
        CheckConstraint("role IN ('user','assistant')", name="ck_assistant_messages_role"),
        CheckConstraint(
            "status IN ('complete','stopped','interrupted')",
            name="ck_assistant_messages_status",
        ),
        UniqueConstraint("conversation_id", "seq", name="uq_assistant_messages_conv_seq"),
        Index("ix_assistant_messages_conv", "conversation_id", "seq"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "assistant_conversations.id",
            name="fk_assistant_messages_conversation",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="complete", server_default="complete"
    )
    model: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AssistantAttachmentRecord(Base):
    __tablename__ = "assistant_attachments"
    __table_args__ = (
        CheckConstraint("file_size >= 0", name="ck_assistant_attachments_size"),
        CheckConstraint("char_count >= 0", name="ck_assistant_attachments_chars"),
        Index("ix_assistant_attachments_user_time", "user_id", "created_at"),
        Index("ix_assistant_attachments_message", "message_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "users.id", name="fk_assistant_attachments_user", ondelete="CASCADE"
        ),
        nullable=False,
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "assistant_messages.id",
            name="fk_assistant_attachments_message",
            ondelete="CASCADE",
        ),
        nullable=True,
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    media_type: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False)
    content_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ToolCallRecord(Base):
    __tablename__ = "tool_calls"
    __table_args__ = (
        CheckConstraint("seq >= 1", name="ck_tool_calls_seq"),
        CheckConstraint(
            "status IN ('awaiting_confirm','succeeded','failed','rejected','refused')",
            name="ck_tool_calls_status",
        ),
        CheckConstraint("cost_yuan >= 0", name="ck_tool_calls_cost"),
        CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0", name="ck_tool_calls_latency"
        ),
        UniqueConstraint("conversation_id", "seq", name="uq_tool_calls_conv_seq"),
        UniqueConstraint("message_id", "seq", name="uq_tool_calls_message_seq"),
        Index("ix_tool_calls_conv", "conversation_id", "seq"),
        Index("ix_tool_calls_name_time", "tool_name", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "assistant_conversations.id",
            name="fk_tool_calls_conversation",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "assistant_messages.id",
            name="fk_tool_calls_message",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_tool_calls_user", ondelete="CASCADE"),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    tool_name: Mapped[str] = mapped_column(String(48), nullable=False)
    args: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    refusal_reason: Mapped[str | None] = mapped_column(String(32))
    card: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    result_summary: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    hit: Mapped[bool | None] = mapped_column(Boolean)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    cost_yuan: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AiResponseCacheRecord(Base):
    __tablename__ = "ai_response_cache"
    __table_args__ = (
        CheckConstraint("question_version >= 0", name="ck_ai_response_cache_version"),
        CheckConstraint("kind IN ('hint','explain')", name="ck_ai_response_cache_kind"),
        CheckConstraint("level >= 1 AND level <= 3", name="ck_ai_response_cache_level"),
        CheckConstraint("tokens >= 0", name="ck_ai_response_cache_tokens"),
        UniqueConstraint(
            "question_id",
            "question_version",
            "kind",
            "level",
            "context_hash",
            name="uq_ai_response_cache_key",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    question_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("questions.id", name="fk_ai_response_cache_question", ondelete="CASCADE"),
        nullable=False,
    )
    question_version: Mapped[int] = mapped_column(Integer, nullable=False)
    context_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    level: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str | None] = mapped_column(String(64))
    tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
