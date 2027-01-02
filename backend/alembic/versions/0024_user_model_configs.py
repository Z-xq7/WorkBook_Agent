"""用户自定义模型配置改为多配置与用途分配。

将原来的「每用户每作用域一条配置」迁移为：
- `user_models`：最多 10 条模型配置（名称、接口地址、模型名、密钥密文）；
- `user_model_assignments`：题目生成与学习助手各自指向一个模型配置（为空表示平台默认）。

Revision ID: 0024_user_model_configs
Revises: 0023_assistant_message_model
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0024_user_model_configs"
down_revision = "0023_assistant_message_model"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_models",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("api_base", sa.String(255), nullable=False),
        sa.Column("model", sa.String(64), nullable=False),
        sa.Column("api_key_ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 40",
            name="ck_user_models_name_length",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_user_models_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_user_models_user_created",
        "user_models",
        ["user_id", "created_at"],
    )
    op.create_table(
        "user_model_assignments",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "generation_model_id", postgresql.UUID(as_uuid=True), nullable=True
        ),
        sa.Column("assistant_model_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["assistant_model_id"],
            ["user_models.id"],
            name="fk_user_model_assignments_assistant",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["generation_model_id"],
            ["user_models.id"],
            name="fk_user_model_assignments_generation",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_user_model_assignments_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id"),
    )

    bind = op.get_bind()
    old_settings = sa.table(
        "user_model_settings",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("user_id", postgresql.UUID(as_uuid=True)),
        sa.column("scope", sa.String()),
        sa.column("enabled", sa.Boolean()),
        sa.column("api_base", sa.String()),
        sa.column("model", sa.String()),
        sa.column("api_key_ciphertext", sa.LargeBinary()),
        sa.column("last_tested_at", sa.DateTime(timezone=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    user_models = sa.table(
        "user_models",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("user_id", postgresql.UUID(as_uuid=True)),
        sa.column("name", sa.String()),
        sa.column("api_base", sa.String()),
        sa.column("model", sa.String()),
        sa.column("api_key_ciphertext", sa.LargeBinary()),
        sa.column("last_tested_at", sa.DateTime(timezone=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    assignments_table = sa.table(
        "user_model_assignments",
        sa.column("user_id", postgresql.UUID(as_uuid=True)),
        sa.column("generation_model_id", postgresql.UUID(as_uuid=True)),
        sa.column("assistant_model_id", postgresql.UUID(as_uuid=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    rows = bind.execute(
        sa.select(old_settings).order_by(
            old_settings.c.user_id, old_settings.c.scope
        )
    ).mappings().all()
    assignments: dict[uuid.UUID, dict[str, uuid.UUID | None]] = {}
    for row in rows:
        if (
            row["api_base"] is None
            or row["model"] is None
            or row["api_key_ciphertext"] is None
        ):
            # 旧版允许保存未填全的草稿配置，没有可用密钥，导出时本就不含密钥，迁移跳过。
            continue
        name = "题目生成模型" if row["scope"] == "generation" else "学习助手模型"
        bind.execute(
            user_models.insert().values(
                id=row["id"],
                user_id=row["user_id"],
                name=name,
                api_base=row["api_base"],
                model=row["model"],
                api_key_ciphertext=row["api_key_ciphertext"],
                last_tested_at=row["last_tested_at"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
        )
        if row["enabled"]:
            bucket = assignments.setdefault(
                row["user_id"],
                {"generation_model_id": None, "assistant_model_id": None},
            )
            bucket[f"{row['scope']}_model_id"] = row["id"]
    for user_id, ids in assignments.items():
        bind.execute(
            assignments_table.insert().values(
                user_id=user_id,
                generation_model_id=ids["generation_model_id"],
                assistant_model_id=ids["assistant_model_id"],
            )
        )
    op.drop_table("user_model_settings")


def downgrade() -> None:
    op.create_table(
        "user_model_settings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scope", sa.String(16), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("api_base", sa.String(255), nullable=True),
        sa.Column("model", sa.String(64), nullable=True),
        sa.Column("api_key_ciphertext", sa.LargeBinary(), nullable=True),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint(
            "scope IN ('generation','assistant')",
            name="ck_user_model_settings_scope",
        ),
        sa.CheckConstraint(
            "enabled = false OR (api_base IS NOT NULL AND model IS NOT NULL "
            "AND api_key_ciphertext IS NOT NULL)",
            name="ck_user_model_settings_enabled_complete",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_user_model_settings_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "scope", name="uq_user_model_settings_user_scope"
        ),
    )

    bind = op.get_bind()
    user_models = sa.table(
        "user_models",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("user_id", postgresql.UUID(as_uuid=True)),
        sa.column("name", sa.String()),
        sa.column("api_base", sa.String()),
        sa.column("model", sa.String()),
        sa.column("api_key_ciphertext", sa.LargeBinary()),
        sa.column("last_tested_at", sa.DateTime(timezone=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    assignments_table = sa.table(
        "user_model_assignments",
        sa.column("user_id", postgresql.UUID(as_uuid=True)),
        sa.column("generation_model_id", postgresql.UUID(as_uuid=True)),
        sa.column("assistant_model_id", postgresql.UUID(as_uuid=True)),
    )
    old_settings = sa.table(
        "user_model_settings",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("user_id", postgresql.UUID(as_uuid=True)),
        sa.column("scope", sa.String()),
        sa.column("enabled", sa.Boolean()),
        sa.column("api_base", sa.String()),
        sa.column("model", sa.String()),
        sa.column("api_key_ciphertext", sa.LargeBinary()),
        sa.column("last_tested_at", sa.DateTime(timezone=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    models = {
        row["id"]: row
        for row in bind.execute(sa.select(user_models)).mappings().all()
    }
    for assignment in bind.execute(sa.select(assignments_table)).mappings().all():
        for scope, column in (
            ("generation", "generation_model_id"),
            ("assistant", "assistant_model_id"),
        ):
            model_id = assignment[column]
            record = models.get(model_id) if model_id is not None else None
            if record is None:
                continue
            bind.execute(
                old_settings.insert().values(
                    id=uuid.uuid4(),
                    user_id=assignment["user_id"],
                    scope=scope,
                    enabled=True,
                    api_base=record["api_base"],
                    model=record["model"],
                    api_key_ciphertext=record["api_key_ciphertext"],
                    last_tested_at=record["last_tested_at"],
                    created_at=record["created_at"],
                    updated_at=record["updated_at"],
                )
            )
    op.drop_table("user_model_assignments")
    op.drop_index("ix_user_models_user_created", table_name="user_models")
    op.drop_table("user_models")
