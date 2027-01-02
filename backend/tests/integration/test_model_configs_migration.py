"""模型配置多条目与用途分配迁移 0024 升级 / 降级 / 数据迁移回归。"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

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


async def _tables(url: str) -> set[str]:
    connection = await asyncpg.connect(url)
    try:
        rows = await connection.fetch(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema='public'"
        )
        return {row["table_name"] for row in rows}
    finally:
        await connection.close()


@pytest.mark.asyncio
async def test_model_configs_migration_round_trip(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    url = test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    migrate(test_database_url, "upgrade", "head")
    tables = await _tables(url)
    assert {"user_models", "user_model_assignments"} <= tables
    assert "user_model_settings" not in tables

    migrate(test_database_url, "downgrade", "0023_assistant_message_model")
    tables = await _tables(url)
    assert "user_models" not in tables
    assert "user_model_assignments" not in tables
    assert "user_model_settings" in tables

    migrate(test_database_url, "upgrade", "head")
    tables = await _tables(url)
    assert {"user_models", "user_model_assignments"} <= tables
    assert "user_model_settings" not in tables


@pytest.mark.asyncio
async def test_model_configs_migration_moves_existing_settings(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    url = test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    migrate(test_database_url, "upgrade", "0023_assistant_message_model")
    user_id = uuid.uuid4()
    generation_id = uuid.uuid4()
    assistant_id = uuid.uuid4()
    connection = await asyncpg.connect(url)
    try:
        await connection.execute(
            "INSERT INTO users (id, login, password_hash, role, status) "
            "VALUES ($1, $2, $3, 'student', 'active')",
            user_id,
            "migration-user@example.com",
            "hash",
        )
        await connection.execute(
            "INSERT INTO user_model_settings "
            "(id, user_id, scope, enabled, api_base, model, api_key_ciphertext) "
            "VALUES ($1, $2, 'generation', true, $3, $4, $5), "
            "($6, $2, 'assistant', false, $3, $7, $8)",
            generation_id,
            user_id,
            "https://api.example.com/v1",
            "gen-model",
            b"cipher-gen",
            assistant_id,
            "assistant-model",
            b"cipher-assistant",
        )
    finally:
        await connection.close()

    migrate(test_database_url, "upgrade", "head")
    connection = await asyncpg.connect(url)
    try:
        models = await connection.fetch(
            "SELECT id, name, model, api_key_ciphertext FROM user_models "
            "WHERE user_id = $1 ORDER BY created_at",
            user_id,
        )
        assert {row["id"] for row in models} == {generation_id, assistant_id}
        by_id = {row["id"]: row for row in models}
        assert by_id[generation_id]["name"] == "题目生成模型"
        assert by_id[generation_id]["model"] == "gen-model"
        assert bytes(by_id[generation_id]["api_key_ciphertext"]) == b"cipher-gen"
        assert by_id[assistant_id]["name"] == "学习助手模型"
        assert bytes(by_id[assistant_id]["api_key_ciphertext"]) == b"cipher-assistant"
        assignment = await connection.fetchrow(
            "SELECT generation_model_id, assistant_model_id "
            "FROM user_model_assignments WHERE user_id = $1",
            user_id,
        )
        assert assignment is not None
        assert assignment["generation_model_id"] == generation_id
        # 旧配置未启用：仅保留为可选模型，不自动分配。
        assert assignment["assistant_model_id"] is None
    finally:
        await connection.close()

    migrate(test_database_url, "downgrade", "0023_assistant_message_model")
    connection = await asyncpg.connect(url)
    try:
        rows = await connection.fetch(
            "SELECT scope, enabled, api_base, model, api_key_ciphertext "
            "FROM user_model_settings WHERE user_id = $1",
            user_id,
        )
        assert len(rows) == 1
        assert rows[0]["scope"] == "generation"
        assert rows[0]["enabled"] is True
        assert rows[0]["model"] == "gen-model"
        assert bytes(rows[0]["api_key_ciphertext"]) == b"cipher-gen"
    finally:
        await connection.close()
