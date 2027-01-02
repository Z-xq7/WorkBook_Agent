"""AI 助手与用户模型设置相关迁移的升级/降级/数据保留测试。"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest

BACKEND = Path(__file__).resolve().parents[2]


def migrate(database_url: str, *arguments: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = database_url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *arguments],
        cwd=BACKEND,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def asyncpg_url(test_database_url: str) -> str:
    return test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def table_names(connection: asyncpg.Connection) -> set[str]:
    rows = await connection.fetch(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
    )
    return {row["tablename"] for row in rows}


async def column_names(connection: asyncpg.Connection, table: str) -> set[str]:
    rows = await connection.fetch(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = $1",
        table,
    )
    return {row["column_name"] for row in rows}


@pytest.mark.asyncio
async def test_model_settings_and_assistant_migrations_round_trip_and_preserve_data(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    migrate(test_database_url, "upgrade", "0012_workbook_exports")
    connection = await asyncpg.connect(asyncpg_url(test_database_url))
    try:
        user_id = uuid4()
        usage_id = uuid4()
        now = datetime.now(UTC)
        await connection.execute(
            "INSERT INTO users (id, login, password_hash, role, status) "
            "VALUES ($1, $2, $3, 'student', 'active')",
            user_id,
            "migration-assistant@example.com",
            "hash",
        )
        await connection.execute(
            "INSERT INTO model_usages "
            "(id, user_id, feature, model, status, created_at) "
            "VALUES ($1, $2, 'generate', 'deepseek-flash', 'success', $3)",
            usage_id,
            user_id,
            now,
        )
        assert "user_model_settings" not in await table_names(connection)

        migrate(test_database_url, "upgrade", "0013_user_model_settings")
        tables = await table_names(connection)
        assert "user_model_settings" in tables
        assert "assistant_conversations" not in tables
        assert "model_source" in await column_names(connection, "model_usages")
        row = await connection.fetchrow(
            "SELECT model_source FROM model_usages WHERE id = $1", usage_id
        )
        assert row is not None and row["model_source"] == "official"

        # 0013 约束：作用域与启用完整性
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO user_model_settings (id, user_id, scope) "
                "VALUES ($1, $2, 'unknown')",
                uuid4(),
                user_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO user_model_settings (id, user_id, scope, enabled) "
                "VALUES ($1, $2, 'assistant', true)",
                uuid4(),
                user_id,
            )
        settings_id = uuid4()
        await connection.execute(
            "INSERT INTO user_model_settings "
            "(id, user_id, scope, enabled, api_base, model, api_key_ciphertext) "
            "VALUES ($1, $2, 'assistant', true, 'https://api.example.com/v1', "
            "'my-model', $3)",
            settings_id,
            user_id,
            b"cipher",
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            await connection.execute(
                "INSERT INTO user_model_settings (id, user_id, scope) "
                "VALUES ($1, $2, 'assistant')",
                uuid4(),
                user_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "UPDATE model_usages SET model_source = 'unknown' WHERE id = $1",
                usage_id,
            )

        migrate(test_database_url, "upgrade", "0014_assistant")
        tables = await table_names(connection)
        assert {
            "assistant_conversations",
            "assistant_messages",
            "tool_calls",
            "ai_response_cache",
        } <= tables

        conversation_id = uuid4()
        message_id = uuid4()
        question_id = uuid4()
        subject_id = uuid4()
        await connection.execute(
            "INSERT INTO subjects (id, code, name, sort_order, is_active) "
            "VALUES ($1, 'migration-python', '迁移测试课程', 0, true)",
            subject_id,
        )
        await connection.execute(
            "INSERT INTO questions "
            "(id, subject_id, type, stem, normalized_stem_hash, options, answer, "
            "analysis, error_cause_hint, difficulty, bloom_level, "
            "self_assessed_difficulty, payload, owner_id, visibility, source, "
            "status, version, is_deleted) "
            "VALUES ($1, $2, 'single_choice', '迁移题目', 'hash-migration', "
            "'[]'::jsonb, '{}'::jsonb, '', '', 'basic', 'understand', 'basic', "
            "'{}'::jsonb, $3, 'public', 'ai', 'active', 1, false)",
            question_id,
            subject_id,
            user_id,
        )
        await connection.execute(
            "INSERT INTO assistant_conversations (id, user_id, title) "
            "VALUES ($1, $2, '迁移会话')",
            conversation_id,
            user_id,
        )
        await connection.execute(
            "INSERT INTO assistant_messages (id, conversation_id, seq, role, content) "
            "VALUES ($1, $2, 1, 'user', '你好')",
            message_id,
            conversation_id,
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            await connection.execute(
                "INSERT INTO assistant_messages "
                "(id, conversation_id, seq, role, content) "
                "VALUES ($1, $2, 1, 'assistant', '重复序号')",
                uuid4(),
                conversation_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO assistant_messages "
                "(id, conversation_id, seq, role, content) "
                "VALUES ($1, $2, 2, 'system', '非法角色')",
                uuid4(),
                conversation_id,
            )

        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO tool_calls "
                "(id, conversation_id, message_id, user_id, seq, tool_name, status) "
                "VALUES ($1, $2, $3, $4, 1, 'search_questions', 'unknown')",
                uuid4(),
                conversation_id,
                message_id,
                user_id,
            )
        await connection.execute(
            "INSERT INTO tool_calls "
            "(id, conversation_id, message_id, user_id, seq, tool_name, status) "
            "VALUES ($1, $2, $3, $4, 1, 'search_questions', 'refused')",
            uuid4(),
            conversation_id,
            message_id,
            user_id,
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            await connection.execute(
                "INSERT INTO tool_calls "
                "(id, conversation_id, message_id, user_id, seq, tool_name, status) "
                "VALUES ($1, $2, $3, $4, 1, 'search_questions', 'refused')",
                uuid4(),
                conversation_id,
                message_id,
                user_id,
            )

        cache_values = (
            uuid4(),
            question_id,
            1,
            "a" * 64,
            "hint",
            1,
            "提示内容",
        )
        await connection.execute(
            "INSERT INTO ai_response_cache "
            "(id, question_id, question_version, context_hash, kind, level, content) "
            "VALUES ($1, $2, $3, $4, $5, $6, $7)",
            *cache_values,
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            await connection.execute(
                "INSERT INTO ai_response_cache "
                "(id, question_id, question_version, context_hash, kind, level, content) "
                "VALUES ($1, $2, $3, $4, $5, $6, $7)",
                uuid4(),
                *cache_values[1:],
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO ai_response_cache "
                "(id, question_id, question_version, context_hash, kind, level, content) "
                "VALUES ($1, $2, $3, $4, 'unknown', 1, '非法类型')",
                uuid4(),
                question_id,
                1,
                "b" * 64,
            )

        # 降级回 0012：新表与来源列移除，旧用量数据保留
        migrate(test_database_url, "downgrade", "0012_workbook_exports")
        tables = await table_names(connection)
        assert "user_model_settings" not in tables
        assert "assistant_conversations" not in tables
        assert "assistant_messages" not in tables
        assert "tool_calls" not in tables
        assert "ai_response_cache" not in tables
        assert "model_source" not in await column_names(connection, "model_usages")
        preserved = await connection.fetchrow(
            "SELECT feature, model FROM model_usages WHERE id = $1", usage_id
        )
        assert preserved is not None
        assert preserved["feature"] == "generate"

        # 再次升级成功，旧用量行获得默认来源
        migrate(test_database_url, "upgrade", "head")
        row = await connection.fetchrow(
            "SELECT model_source FROM model_usages WHERE id = $1", usage_id
        )
        assert row is not None and row["model_source"] == "official"
        assert "ai_response_cache" in await table_names(connection)
    finally:
        await connection.close()

@pytest.mark.asyncio
async def test_context_summary_migration_adds_columns_constraints_and_downgrades(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    migrate(test_database_url, "upgrade", "head")
    connection = await asyncpg.connect(asyncpg_url(test_database_url))
    try:
        columns = await column_names(connection, "assistant_conversations")
        assert {"context_summary", "context_summary_through_seq"} <= columns
        user_id = uuid4()
        conversation_id = uuid4()
        await connection.execute(
            "INSERT INTO users (id, login, password_hash, role, status) "
            "VALUES ($1, $2, $3, 'student', 'active')",
            user_id,
            "migration-summary@example.com",
            "hash",
        )
        await connection.execute(
            "INSERT INTO assistant_conversations "
            "(id, user_id, title, status, turn_count) "
            "VALUES ($1, $2, '摘要迁移', 'active', 0)",
            conversation_id,
            user_id,
        )
        row = await connection.fetchrow(
            "SELECT context_summary, context_summary_through_seq "
            "FROM assistant_conversations WHERE id = $1",
            conversation_id,
        )
        assert row is not None
        assert row["context_summary"] is None
        assert row["context_summary_through_seq"] == 0
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "UPDATE assistant_conversations "
                "SET context_summary_through_seq = -1 WHERE id = $1",
                conversation_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "UPDATE assistant_conversations "
                "SET context_summary = $2 WHERE id = $1",
                conversation_id,
                "长" * 801,
            )
        await connection.execute(
            "UPDATE assistant_conversations "
            "SET context_summary = $2, context_summary_through_seq = 4 "
            "WHERE id = $1",
            conversation_id,
            "长" * 800,
        )

        migrate(test_database_url, "downgrade", "0024_user_model_configs")
        columns = await column_names(connection, "assistant_conversations")
        assert "context_summary" not in columns
        assert "context_summary_through_seq" not in columns
    finally:
        await connection.close()
