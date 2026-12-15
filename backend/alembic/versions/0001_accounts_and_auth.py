"""Accounts and authentication persistence.

Revision ID: 0001_accounts_and_auth
Revises:
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0001_accounts_and_auth"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("login", sa.String(254), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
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
        sa.CheckConstraint("role IN ('student', 'admin')", name="ck_users_role"),
        sa.CheckConstraint("status IN ('active', 'disabled')", name="ck_users_status"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("login", name="uq_users_login"),
    )
    op.create_table(
        "refresh_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("family_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("parent_session_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("replacement_session_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revocation_reason", sa.String(64), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_refresh_sessions_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_refresh_sessions_token_hash"),
    )
    op.create_index("ix_refresh_sessions_family", "refresh_sessions", ["family_id"])
    op.create_index(
        "ix_refresh_sessions_user",
        "refresh_sessions",
        ["user_id", "expires_at"],
    )
    op.create_foreign_key(
        "fk_refresh_sessions_parent",
        "refresh_sessions",
        "refresh_sessions",
        ["parent_session_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_refresh_sessions_replacement",
        "refresh_sessions",
        "refresh_sessions",
        ["replacement_session_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_table(
        "login_failures",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("login_name", sa.String(254), nullable=False),
        sa.Column("source_ip", sa.String(45), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_login_failures_login_time",
        "login_failures",
        ["login_name", "occurred_at"],
    )
    op.create_index("ix_login_failures_ip_time", "login_failures", ["source_ip", "occurred_at"])
    op.create_table(
        "security_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("login_name", sa.String(254), nullable=True),
        sa.Column("event_type", sa.String(48), nullable=False),
        sa.Column("trace_id", sa.String(64), nullable=False),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_security_events_user",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_security_events_login_time",
        "security_events",
        ["login_name", "created_at"],
    )
    op.create_index(
        "ix_security_events_user_time",
        "security_events",
        ["user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_security_events_user_time", table_name="security_events")
    op.drop_index("ix_security_events_login_time", table_name="security_events")
    op.drop_table("security_events")
    op.drop_index("ix_login_failures_ip_time", table_name="login_failures")
    op.drop_index("ix_login_failures_login_time", table_name="login_failures")
    op.drop_table("login_failures")
    op.drop_constraint(
        "fk_refresh_sessions_replacement",
        "refresh_sessions",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_refresh_sessions_parent",
        "refresh_sessions",
        type_="foreignkey",
    )
    op.drop_index("ix_refresh_sessions_user", table_name="refresh_sessions")
    op.drop_index("ix_refresh_sessions_family", table_name="refresh_sessions")
    op.drop_table("refresh_sessions")
    op.drop_table("users")
