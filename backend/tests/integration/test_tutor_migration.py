"""题内三级提示与追问迁移升级/降级与约束测试。"""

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


@pytest.mark.asyncio
async def test_question_tutor_migration_round_trip_and_constraints(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    migrate(test_database_url, "upgrade", "0014_assistant")
    connection = await asyncpg.connect(asyncpg_url(test_database_url))
    try:
        user_id = uuid4()
        subject_id = uuid4()
        question_id = uuid4()
        exercise_id = uuid4()
        item_id = uuid4()
        now = datetime.now(UTC)
        await connection.execute(
            "INSERT INTO users (id, login, password_hash, role, status) "
            "VALUES ($1, $2, $3, 'student', 'active')",
            user_id,
            "migration-tutor@example.com",
            "hash",
        )
        await connection.execute(
            "INSERT INTO subjects (id, code, name, sort_order, is_active) "
            "VALUES ($1, 'migration-tutor', '题内提示迁移课程', 0, true)",
            subject_id,
        )
        await connection.execute(
            "INSERT INTO questions "
            "(id, subject_id, type, stem, normalized_stem_hash, options, answer, "
            "analysis, error_cause_hint, difficulty, bloom_level, "
            "self_assessed_difficulty, payload, owner_id, visibility, source, "
            "status, version, is_deleted) "
            "VALUES ($1, $2, 'single_choice', '迁移题目', 'tutor-hash', "
            "'[]'::jsonb, '{}'::jsonb, '', '', 'basic', 'understand', 'basic', "
            "'{}'::jsonb, $3, 'public', 'ai', 'active', 1, false)",
            question_id,
            subject_id,
            user_id,
        )
        await connection.execute(
            "INSERT INTO exercises "
            "(id, user_id, subject_id, source, params_snapshot, status, "
            "total_count, kp_scope_hash, correct_count, started_at, submitted_at, "
            "offline_mode, created_at, updated_at) "
            "VALUES ($1, $2, $3, 'generation', '{}'::jsonb, 'ongoing', 1, NULL, "
            "NULL, $4, NULL, false, $4, $4)",
            exercise_id,
            user_id,
            subject_id,
            now,
        )
        await connection.execute(
            "INSERT INTO exercise_items "
            "(id, exercise_id, question_id, snapshot, seq) "
            "VALUES ($1, $2, $3, '{}'::jsonb, 1)",
            item_id,
            exercise_id,
            question_id,
        )
        assert "question_tutor_turns" not in await table_names(connection)

        migrate(test_database_url, "upgrade", "0015_question_tutor")
        assert "question_tutor_turns" in await table_names(connection)

        await connection.execute(
            "INSERT INTO question_tutor_turns "
            "(id, user_id, exercise_id, question_id, kind, mode, level, "
            "assistant_content) VALUES ($1, $2, $3, $4, 'hint', 'hint', 1, '提示')",
            uuid4(),
            user_id,
            exercise_id,
            question_id,
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            await connection.execute(
                "INSERT INTO question_tutor_turns "
                "(id, user_id, exercise_id, question_id, kind, mode, level, "
                "assistant_content) VALUES ($1, $2, $3, $4, 'hint', 'hint', 1, '重复')",
                uuid4(),
                user_id,
                exercise_id,
                question_id,
            )
        await connection.execute(
            "INSERT INTO question_tutor_turns "
            "(id, user_id, exercise_id, question_id, kind, mode, level, turn, "
            "user_content, assistant_content) "
            "VALUES ($1, $2, $3, $4, 'ask', 'hint', 1, 1, '为什么', '回答')",
            uuid4(),
            user_id,
            exercise_id,
            question_id,
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            await connection.execute(
                "INSERT INTO question_tutor_turns "
                "(id, user_id, exercise_id, question_id, kind, mode, level, turn, "
                "user_content, assistant_content) "
                "VALUES ($1, $2, $3, $4, 'ask', 'hint', 1, 1, '重复', '回答')",
                uuid4(),
                user_id,
                exercise_id,
                question_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO question_tutor_turns "
                "(id, user_id, exercise_id, question_id, kind, mode, level, "
                "assistant_content) VALUES ($1, $2, $3, $4, 'unknown', 'hint', 1, '非法')",
                uuid4(),
                user_id,
                exercise_id,
                question_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO question_tutor_turns "
                "(id, user_id, exercise_id, question_id, kind, mode, level, "
                "assistant_content) VALUES ($1, $2, $3, $4, 'hint', 'unknown', 1, '非法')",
                uuid4(),
                user_id,
                exercise_id,
                question_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO question_tutor_turns "
                "(id, user_id, exercise_id, question_id, kind, mode, level, "
                "assistant_content) VALUES ($1, $2, $3, $4, 'hint', 'hint', 4, '非法')",
                uuid4(),
                user_id,
                exercise_id,
                question_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO question_tutor_turns "
                "(id, user_id, exercise_id, question_id, kind, mode, level, turn, "
                "assistant_content) VALUES ($1, $2, $3, $4, 'hint', 'hint', 2, 1, '非法')",
                uuid4(),
                user_id,
                exercise_id,
                question_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO question_tutor_turns "
                "(id, user_id, exercise_id, question_id, kind, mode, level, turn, "
                "user_content, assistant_content) "
                "VALUES ($1, $2, $3, $4, 'ask', 'hint', 1, 2, NULL, '缺少追问')",
                uuid4(),
                user_id,
                exercise_id,
                question_id,
            )

        await connection.execute(
            "INSERT INTO question_tutor_turns "
            "(id, user_id, exercise_id, question_id, kind, mode, level, "
            "assistant_content) VALUES ($1, $2, $3, $4, 'explain', 'explain', 1, '讲解')",
            uuid4(),
            user_id,
            exercise_id,
            question_id,
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            await connection.execute(
                "INSERT INTO question_tutor_turns "
                "(id, user_id, exercise_id, question_id, kind, mode, level, "
                "assistant_content) "
                "VALUES ($1, $2, $3, $4, 'explain', 'explain', 1, '重复讲解')",
                uuid4(),
                user_id,
                exercise_id,
                question_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO question_tutor_turns "
                "(id, user_id, exercise_id, question_id, kind, mode, level, "
                "user_content, assistant_content) "
                "VALUES ($1, $2, $3, $4, 'hint', 'hint', 2, '不应有内容', '提示')",
                uuid4(),
                user_id,
                exercise_id,
                question_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO question_tutor_turns "
                "(id, user_id, exercise_id, question_id, kind, mode, level, "
                "assistant_content, tokens_in) "
                "VALUES ($1, $2, $3, $4, 'hint', 'hint', 2, '提示', -1)",
                uuid4(),
                user_id,
                exercise_id,
                question_id,
            )

        # 降级：新表移除，既有练习/题目数据保留；再次升级成功
        migrate(test_database_url, "downgrade", "0014_assistant")
        tables = await table_names(connection)
        assert "question_tutor_turns" not in tables
        preserved = await connection.fetchrow(
            "SELECT stem FROM questions WHERE id = $1", question_id
        )
        assert preserved is not None and preserved["stem"] == "迁移题目"
        existing_item = await connection.fetchrow(
            "SELECT id FROM exercise_items WHERE id = $1", item_id
        )
        assert existing_item is not None
        migrate(test_database_url, "upgrade", "head")
        assert "question_tutor_turns" in await table_names(connection)
    finally:
        await connection.close()
