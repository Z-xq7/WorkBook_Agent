"""课程知识库、分块向量和处理任务。

Revision ID: 0004_knowledge_base_rag
Revises: 0003_knowledge_system
"""

from __future__ import annotations

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0004_knowledge_base_rag"
down_revision = "0003_knowledge_system"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "knowledge_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chapter_id", postgresql.UUID(as_uuid=True)),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("media_type", sa.String(128), nullable=False),
        sa.Column("file_size", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(512), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("parser_version", sa.String(32), nullable=False),
        sa.Column("embedding_model", sa.String(128)),
        sa.Column("embedding_dimension", sa.Integer()),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("quarantined_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processing_error", sa.Text()),
        sa.Column("uploaded_by", postgresql.UUID(as_uuid=True), nullable=False),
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
            "status IN ('pending','processing','ready','failed','disabled')",
            name="ck_documents_status",
        ),
        sa.CheckConstraint("file_size > 0", name="ck_documents_file_size"),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], name="fk_documents_subject"),
        sa.ForeignKeyConstraint(
            ["chapter_id", "subject_id"],
            ["chapters.id", "chapters.subject_id"],
            name="fk_documents_chapter_subject",
        ),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"], name="fk_documents_uploaded_by"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_key", name="uq_documents_storage_key"),
    )
    op.create_index("ix_documents_subject_status", "knowledge_documents", ["subject_id", "status"])
    op.create_index("ix_documents_chapter", "knowledge_documents", ["chapter_id"])
    op.create_index(
        "uq_document_active_sha",
        "knowledge_documents",
        ["subject_id", "sha256"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending','processing','ready')"),
    )
    op.create_table(
        "document_chunks",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chapter_id", postgresql.UUID(as_uuid=True)),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("page_start", sa.Integer()),
        sa.Column("page_end", sa.Integer()),
        sa.Column("char_start", sa.Integer(), nullable=False),
        sa.Column("char_end", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_quarantined", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("quarantine_reason", sa.String(255)),
        sa.Column("embedding", Vector(1024)),
        sa.CheckConstraint("sequence > 0", name="ck_chunks_sequence"),
        sa.CheckConstraint("char_start >= 0 AND char_end > char_start", name="ck_chunks_offsets"),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["knowledge_documents.id"],
            name="fk_chunks_document",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["chapter_id", "subject_id"],
            ["chapters.id", "chapters.subject_id"],
            name="fk_chunks_chapter_subject",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id", "sequence", name="uq_chunks_document_sequence"),
        sa.UniqueConstraint("id", "subject_id", name="uq_chunks_id_subject"),
    )
    op.create_index("ix_document_chunks_document", "document_chunks", ["document_id", "sequence"])
    op.create_index("ix_document_chunks_subject", "document_chunks", ["subject_id"])
    op.execute(
        "CREATE INDEX ix_document_chunks_embedding_hnsw ON document_chunks "
        "USING hnsw (embedding vector_cosine_ops)"
    )
    op.create_table(
        "document_chunk_knowledge_points",
        sa.Column("chunk_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("knowledge_point_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["chunk_id", "subject_id"],
            ["document_chunks.id", "document_chunks.subject_id"],
            name="fk_chunk_kp_chunk",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["knowledge_point_id", "subject_id"],
            ["knowledge_points.id", "knowledge_points.subject_id"],
            name="fk_chunk_kp_point",
        ),
        sa.PrimaryKeyConstraint("chunk_id", "knowledge_point_id"),
    )
    op.create_table(
        "document_processing_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_type", sa.String(32), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"
        ),
        sa.Column("error_message", sa.Text()),
        sa.Column("worker_id", sa.String(128)),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "status IN ('pending','running','succeeded','failed')", name="ck_document_jobs_status"
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_document_jobs_attempts"),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["knowledge_documents.id"],
            name="fk_document_jobs_document",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_document_jobs_claim", "document_processing_jobs", ["status", "created_at"])
    op.create_index(
        "uq_document_open_job",
        "document_processing_jobs",
        ["document_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending','running')"),
    )
    op.create_table(
        "embedding_usages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("feature", sa.String(64), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("dimension", sa.Integer(), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_yuan", sa.Numeric(12, 6), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("error_code", sa.String(64)),
        sa.Column("document_id", postgresql.UUID(as_uuid=True)),
        sa.Column("job_id", postgresql.UUID(as_uuid=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("dimension > 0", name="ck_embedding_usages_dimension"),
        sa.CheckConstraint("cost_yuan >= 0", name="ck_embedding_usages_cost"),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["knowledge_documents.id"],
            name="fk_embedding_usages_document",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["document_processing_jobs.id"],
            name="fk_embedding_usages_job",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_embedding_usages_feature_time", "embedding_usages", ["feature", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_embedding_usages_feature_time", table_name="embedding_usages")
    op.drop_table("embedding_usages")
    op.drop_index("uq_document_open_job", table_name="document_processing_jobs")
    op.drop_index("ix_document_jobs_claim", table_name="document_processing_jobs")
    op.drop_table("document_processing_jobs")
    op.drop_table("document_chunk_knowledge_points")
    op.execute("DROP INDEX IF EXISTS ix_document_chunks_embedding_hnsw")
    op.drop_index("ix_document_chunks_subject", table_name="document_chunks")
    op.drop_index("ix_document_chunks_document", table_name="document_chunks")
    op.drop_table("document_chunks")
    op.drop_index("uq_document_active_sha", table_name="knowledge_documents")
    op.drop_index("ix_documents_chapter", table_name="knowledge_documents")
    op.drop_index("ix_documents_subject_status", table_name="knowledge_documents")
    op.drop_table("knowledge_documents")
