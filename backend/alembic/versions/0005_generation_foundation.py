"""题目生成、练习会话、任务与模型用量基础表。

Revision ID: 0005_generation_foundation
Revises: 0004_knowledge_base_rag
"""

from __future__ import annotations

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0005_generation_foundation"
down_revision = "0004_knowledge_base_rag"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "questions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("type", sa.String(24), nullable=False),
        sa.Column("stem", sa.Text(), nullable=False),
        sa.Column("normalized_stem_hash", sa.String(64), nullable=False),
        sa.Column(
            "options",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "answer", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("analysis", sa.Text(), nullable=False),
        sa.Column(
            "error_cause_hint",
            sa.String(64),
            server_default="",
            nullable=False,
        ),
        sa.Column("difficulty", sa.String(16), nullable=False),
        sa.Column("bloom_level", sa.String(16), nullable=False),
        sa.Column("self_assessed_difficulty", sa.String(16), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "visibility", sa.String(16), server_default="private", nullable=False
        ),
        sa.Column("source", sa.String(16), server_default="ai", nullable=False),
        sa.Column("source_model", sa.String(128)),
        sa.Column("quality_score", sa.Numeric(3, 2)),
        sa.Column("quality_detail", postgresql.JSONB(astext_type=sa.Text())),
        sa.Column(
            "status", sa.String(20), server_default="generating", nullable=False
        ),
        sa.Column("previous_status", sa.String(20)),
        sa.Column("previous_visibility", sa.String(16)),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("embedding", Vector(1024)),
        sa.Column("embedding_model", sa.String(128)),
        sa.Column("embedding_dimension", sa.Integer()),
        sa.Column(
            "is_deleted", sa.Boolean(), server_default="false", nullable=False
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True)),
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
            "type IN ('single_choice','multiple_choice','judge',"
            "'fill_blank','code_fill','short_answer')",
            name="ck_questions_type",
        ),
        sa.CheckConstraint(
            "difficulty IN ('basic','intermediate','advanced')",
            name="ck_questions_difficulty",
        ),
        sa.CheckConstraint(
            "self_assessed_difficulty IN ('basic','intermediate','advanced')",
            name="ck_questions_self_difficulty",
        ),
        sa.CheckConstraint(
            "bloom_level IN ('remember','understand','apply','analyze')",
            name="ck_questions_bloom_level",
        ),
        sa.CheckConstraint(
            "status IN ('generating','auto_passed','active','suspended','discarded')",
            name="ck_questions_status",
        ),
        sa.CheckConstraint(
            "visibility IN ('private','public')", name="ck_questions_visibility"
        ),
        sa.CheckConstraint(
            "source IN ('ai','human','import')", name="ck_questions_source"
        ),
        sa.CheckConstraint("version >= 1", name="ck_questions_version"),
        sa.CheckConstraint(
            "quality_score IS NULL OR (quality_score >= 0 AND quality_score <= 5)",
            name="ck_questions_quality_score",
        ),
        sa.CheckConstraint(
            "embedding_dimension IS NULL OR embedding_dimension = 1024",
            name="ck_questions_embedding_dimension",
        ),
        sa.ForeignKeyConstraint(
            ["subject_id"], ["subjects.id"], name="fk_questions_subject"
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_questions_owner"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_questions_created_by"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "subject_id", name="uq_questions_id_subject"),
    )
    op.create_index(
        "ix_questions_pool",
        "questions",
        ["subject_id", "visibility", "status", "difficulty"],
    )
    op.create_index(
        "ix_questions_owner_status", "questions", ["owner_id", "status"]
    )
    op.create_index(
        "ix_questions_normalized_stem",
        "questions",
        ["subject_id", "normalized_stem_hash"],
    )
    op.execute(
        "CREATE INDEX ix_questions_embedding_hnsw ON questions "
        "USING hnsw (embedding vector_cosine_ops)"
    )

    op.create_table(
        "question_kp",
        sa.Column("question_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("knowledge_point_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "is_primary", sa.Boolean(), server_default="false", nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["question_id", "subject_id"],
            ["questions.id", "questions.subject_id"],
            name="fk_question_kp_question_subject",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["knowledge_point_id", "subject_id"],
            ["knowledge_points.id", "knowledge_points.subject_id"],
            name="fk_question_kp_point_subject",
        ),
        sa.PrimaryKeyConstraint("question_id", "knowledge_point_id"),
    )
    op.create_index(
        "ix_question_kp_point", "question_kp", ["knowledge_point_id"]
    )
    op.create_index(
        "uq_question_kp_primary",
        "question_kp",
        ["question_id"],
        unique=True,
        postgresql_where=sa.text("is_primary = true"),
    )

    op.create_table(
        "exercises",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column(
            "params_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "status", sa.String(16), server_default="ongoing", nullable=False
        ),
        sa.Column("total_count", sa.Integer(), nullable=False),
        sa.Column("kp_scope_hash", sa.String(64)),
        sa.Column("correct_count", sa.Integer()),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column(
            "offline_mode", sa.Boolean(), server_default="false", nullable=False
        ),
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
            "source IN ('generation','wrong_review','workbook','variant',"
            "'preset_paper','recommendation')",
            name="ck_exercises_source",
        ),
        sa.CheckConstraint(
            "status IN ('preparing','ongoing','submitted','abandoned')",
            name="ck_exercises_status",
        ),
        sa.CheckConstraint("total_count >= 0", name="ck_exercises_total_count"),
        sa.CheckConstraint(
            "correct_count IS NULL OR correct_count >= 0",
            name="ck_exercises_correct_count",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_exercises_user"
        ),
        sa.ForeignKeyConstraint(
            ["subject_id"], ["subjects.id"], name="fk_exercises_subject"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_exercises_user_time", "exercises", ["user_id", "started_at"]
    )
    op.create_index(
        "uq_exercise_active_scope",
        "exercises",
        ["user_id", "kp_scope_hash"],
        unique=True,
        postgresql_where=sa.text(
            "status IN ('preparing','ongoing') AND kp_scope_hash IS NOT NULL"
        ),
    )

    op.create_table(
        "exercise_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("exercise_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("question_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("answer", postgresql.JSONB(astext_type=sa.Text())),
        sa.Column("is_correct", sa.Boolean()),
        sa.Column("error_cause", sa.String(24)),
        sa.Column("duration_ms", sa.Integer()),
        sa.CheckConstraint("seq > 0", name="ck_exercise_items_seq"),
        sa.CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_exercise_items_duration",
        ),
        sa.ForeignKeyConstraint(
            ["exercise_id"],
            ["exercises.id"],
            name="fk_exercise_items_exercise",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["question_id"], ["questions.id"], name="fk_exercise_items_question"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "exercise_id", "seq", name="uq_exercise_items_exercise_seq"
        ),
        sa.UniqueConstraint(
            "exercise_id",
            "question_id",
            name="uq_exercise_items_exercise_question",
        ),
    )

    op.create_table(
        "generation_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("task_type", sa.String(24), nullable=False),
        sa.Column("task_group", sa.String(24), nullable=False),
        sa.Column(
            "status", sa.String(20), server_default="pending", nullable=False
        ),
        sa.Column(
            "params", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "progress",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text())),
        sa.Column("error_code", sa.String(48)),
        sa.Column("error_message", sa.Text()),
        sa.Column("idempotency_key", sa.String(64)),
        sa.Column("model", sa.String(128)),
        sa.Column("tokens_in", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tokens_out", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "cached_tokens_in", sa.Integer(), server_default="0", nullable=False
        ),
        sa.Column(
            "cost_yuan", sa.Numeric(12, 6), server_default="0", nullable=False
        ),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("worker_id", sa.String(128)),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True)),
        sa.Column("timeout_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "task_type IN ('generate','variant','export','reindex')",
            name="ck_generation_tasks_type",
        ),
        sa.CheckConstraint(
            "task_group IN ('generation','export','reindex')",
            name="ck_generation_tasks_group",
        ),
        sa.CheckConstraint(
            "status IN ('pending','running','succeeded','partially_succeeded',"
            "'failed','cancelled')",
            name="ck_generation_tasks_status",
        ),
        sa.CheckConstraint("tokens_in >= 0", name="ck_generation_tasks_tokens_in"),
        sa.CheckConstraint("tokens_out >= 0", name="ck_generation_tasks_tokens_out"),
        sa.CheckConstraint(
            "cached_tokens_in >= 0 AND cached_tokens_in <= tokens_in",
            name="ck_generation_tasks_cached_tokens",
        ),
        sa.CheckConstraint("cost_yuan >= 0", name="ck_generation_tasks_cost"),
        sa.CheckConstraint("attempts >= 0", name="ck_generation_tasks_attempts"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_generation_tasks_user"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_generation_tasks_claim",
        "generation_tasks",
        ["status", "created_at"],
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index(
        "ix_generation_tasks_user_time",
        "generation_tasks",
        ["user_id", "created_at"],
    )
    op.create_index(
        "uq_generation_tasks_active_user_group",
        "generation_tasks",
        ["user_id", "task_group"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending','running')"),
    )

    op.create_table(
        "task_steps",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("question_index", sa.Integer(), nullable=False),
        sa.Column("stage", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("gate", sa.String(32)),
        sa.Column("attempt", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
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
        sa.CheckConstraint("question_index >= 1", name="ck_task_steps_index"),
        sa.CheckConstraint(
            "stage IN ('retrieving','generating','validating','persisting')",
            name="ck_task_steps_stage",
        ),
        sa.CheckConstraint(
            "status IN ('pending','running','passed','retrying','rejected','failed')",
            name="ck_task_steps_status",
        ),
        sa.CheckConstraint("attempt >= 0", name="ck_task_steps_attempt"),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["generation_tasks.id"],
            name="fk_task_steps_task",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "task_id", "question_index", name="uq_task_steps_task_index"
        ),
    )

    op.create_table(
        "model_usages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True)),
        sa.Column("task_id", postgresql.UUID(as_uuid=True)),
        sa.Column("feature", sa.String(64), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("input_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("output_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "cached_input_tokens", sa.Integer(), server_default="0", nullable=False
        ),
        sa.Column(
            "estimated", sa.Boolean(), server_default="false", nullable=False
        ),
        sa.Column(
            "cost_yuan", sa.Numeric(12, 6), server_default="0", nullable=False
        ),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error_code", sa.String(64)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('success','failed')", name="ck_model_usages_status"
        ),
        sa.CheckConstraint("input_tokens >= 0", name="ck_model_usages_input_tokens"),
        sa.CheckConstraint(
            "output_tokens >= 0", name="ck_model_usages_output_tokens"
        ),
        sa.CheckConstraint(
            "cached_input_tokens >= 0 AND cached_input_tokens <= input_tokens",
            name="ck_model_usages_cached_tokens",
        ),
        sa.CheckConstraint("cost_yuan >= 0", name="ck_model_usages_cost"),
        sa.CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0",
            name="ck_model_usages_latency",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_model_usages_user",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["generation_tasks.id"],
            name="fk_model_usages_task",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_model_usages_task", "model_usages", ["task_id"])
    op.create_index(
        "ix_model_usages_feature_time", "model_usages", ["feature", "created_at"]
    )
    op.create_index(
        "ix_model_usages_user_time", "model_usages", ["user_id", "created_at"]
    )

    op.create_table(
        "idempotency_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("resource_type", sa.String(32), nullable=False),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "response_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_idempotency_records_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "operation",
            "idempotency_key",
            name="uq_idempotency_operation_key",
        ),
    )
    op.create_index(
        "ix_idempotency_expires", "idempotency_records", ["expires_at"]
    )


def downgrade() -> None:
    op.drop_table("idempotency_records")
    op.drop_table("model_usages")
    op.drop_table("task_steps")
    op.drop_table("generation_tasks")
    op.drop_table("exercise_items")
    op.drop_table("exercises")
    op.drop_table("question_kp")
    op.drop_table("questions")
