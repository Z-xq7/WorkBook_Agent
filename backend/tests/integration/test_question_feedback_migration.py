"""题目反馈迁移升级/降级与约束测试。"""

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
async def test_question_feedback_migration_round_trip_and_constraints(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    migrate(test_database_url, "upgrade", "0015_question_tutor")
    connection = await asyncpg.connect(asyncpg_url(test_database_url))
    try:
        user_id = uuid4()
        other_user_id = uuid4()
        subject_id = uuid4()
        question_id = uuid4()
        exercise_id = uuid4()
        item_id = uuid4()
        now = datetime.now(UTC)
        await connection.execute(
            "INSERT INTO users (id, login, password_hash, role, status) "
            "VALUES ($1, $2, $3, 'student', 'active'), ($4, $5, $3, 'student', 'active')",
            user_id,
            "migration-feedback@example.com",
            "hash",
            other_user_id,
            "migration-feedback-other@example.com",
        )
        await connection.execute(
            "INSERT INTO subjects (id, code, name, sort_order, is_active) "
            "VALUES ($1, 'migration-feedback', '题目反馈迁移课程', 0, true)",
            subject_id,
        )
        await connection.execute(
            "INSERT INTO questions "
            "(id, subject_id, type, stem, normalized_stem_hash, options, answer, "
            "analysis, error_cause_hint, difficulty, bloom_level, "
            "self_assessed_difficulty, payload, owner_id, visibility, source, "
            "status, version, is_deleted) "
            "VALUES ($1, $2, 'single_choice', '迁移题目', 'feedback-hash', "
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
        assert "question_feedbacks" not in await table_names(connection)

        migrate(test_database_url, "upgrade", "0016_question_feedback")
        assert "question_feedbacks" in await table_names(connection)

        first_id = uuid4()
        await connection.execute(
            "INSERT INTO question_feedbacks "
            "(id, question_id, user_id, exercise_id, feedback_type, "
            "description, status, created_at) "
            "VALUES ($1, $2, $3, $4, 'other', '其他说明', 'pending', $5)",
            first_id,
            question_id,
            user_id,
            exercise_id,
            now,
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            await connection.execute(
                "INSERT INTO question_feedbacks "
                "(id, question_id, user_id, exercise_id, feedback_type, "
                "description, status) "
                "VALUES ($1, $2, $3, $4, 'other', '重复', 'pending')",
                uuid4(),
                question_id,
                user_id,
                exercise_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO question_feedbacks "
                "(id, question_id, user_id, feedback_type, status) "
                "VALUES ($1, $2, $3, 'unknown', 'pending')",
                uuid4(),
                question_id,
                other_user_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO question_feedbacks "
                "(id, question_id, user_id, feedback_type, status) "
                "VALUES ($1, $2, $3, 'other', 'pending')",
                uuid4(),
                question_id,
                other_user_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO question_feedbacks "
                "(id, question_id, user_id, feedback_type, description, status) "
                "VALUES ($1, $2, $3, 'wrong_answer', $4, 'pending')",
                uuid4(),
                question_id,
                other_user_id,
                "字" * 501,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO question_feedbacks "
                "(id, question_id, user_id, feedback_type, status) "
                "VALUES ($1, $2, $3, 'wrong_answer', 'unknown')",
                uuid4(),
                question_id,
                other_user_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO question_feedbacks "
                "(id, question_id, user_id, feedback_type, status) "
                "VALUES ($1, $2, $3, 'wrong_answer', 'adopted')",
                uuid4(),
                question_id,
                other_user_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                "INSERT INTO question_feedbacks "
                "(id, question_id, user_id, feedback_type, status, "
                "resolution_kind) "
                "VALUES ($1, $2, $3, 'wrong_answer', 'rejected', 'question_edit')",
                uuid4(),
                question_id,
                other_user_id,
            )
        await connection.execute(
            "INSERT INTO question_feedbacks "
            "(id, question_id, user_id, feedback_type, status, "
            "resolution_kind, resolution_note, resolved_by, resolved_at) "
            "VALUES ($1, $2, $3, 'wrong_answer', 'adopted', "
            "'question_edit', '已修改', $4, $5)",
            uuid4(),
            question_id,
            other_user_id,
            user_id,
            now,
        )

        # 降级：新表移除，既有题目/练习数据保留；再次升级成功
        migrate(test_database_url, "downgrade", "0015_question_tutor")
        tables = await table_names(connection)
        assert "question_feedbacks" not in tables
        preserved = await connection.fetchrow(
            "SELECT stem FROM questions WHERE id = $1", question_id
        )
        assert preserved is not None and preserved["stem"] == "迁移题目"
        existing_item = await connection.fetchrow(
            "SELECT id FROM exercise_items WHERE id = $1", item_id
        )
        assert existing_item is not None
        migrate(test_database_url, "upgrade", "head")
        assert "question_feedbacks" in await table_names(connection)
    finally:
        await connection.close()
