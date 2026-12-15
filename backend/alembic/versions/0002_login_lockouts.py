"""Persist account and source-IP lockout deadlines.

Revision ID: 0002_login_lockouts
Revises: 0001_accounts_and_auth
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0002_login_lockouts"
down_revision = "0001_accounts_and_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "login_failures",
        sa.Column("login_locked_until", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "login_failures",
        sa.Column("source_ip_locked_until", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("login_failures", "source_ip_locked_until")
    op.drop_column("login_failures", "login_locked_until")
