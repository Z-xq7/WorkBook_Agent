from __future__ import annotations

import os
import subprocess
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest

from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.core.security import PasswordHasher
from app.infrastructure.db import UserRecord
from app.infrastructure.knowledge_models import SubjectRecord
from app.infrastructure.question_models import QuestionRecord

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "variant migration password"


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


@pytest.mark.asyncio
async def test_variant_parent_migration_preserves_questions_and_round_trips(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    migrate(test_database_url, "upgrade", "head")
    connection = await asyncpg.connect(
        test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        assert await connection.fetchval(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name='questions' AND column_name='parent_question_id'"
        ) == 1
        assert await connection.fetchval(
            "SELECT count(*) FROM pg_indexes "
            "WHERE indexname='ix_questions_parent_question'"
        ) == 1
    finally:
        await connection.close()

    settings = Settings.load().model_copy(update={"database_url": test_database_url})
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    user_id, subject_id = uuid4(), uuid4()
    parent_id, child_id = uuid4(), uuid4()
    now = datetime.now(UTC)
    try:
        async with sessions() as session:
            session.add(
                UserRecord(
                    id=user_id,
                    login="variant-migration@example.com",
                    password_hash=PasswordHasher().hash(PASSWORD),
                    role="student",
                    status="active",
                )
            )
            await session.flush()
            session.add(
                SubjectRecord(
                    id=subject_id,
                    code="variant-migration",
                    name="变式迁移课程",
                    description=None,
                    sort_order=0,
                    is_active=True,
                )
            )
            await session.flush()
            parent = QuestionRecord(
                id=parent_id,
                subject_id=subject_id,
                type="single_choice",
                stem="迁移保留原题",
                normalized_stem_hash="a" * 64,
                options=[
                    {"key": "A", "text": "正确"},
                    {"key": "B", "text": "错误"},
                    {"key": "C", "text": "错误"},
                    {"key": "D", "text": "错误"},
                ],
                answer={"correct_keys": ["A"]},
                analysis="迁移解析",
                error_cause_hint="",
                difficulty="basic",
                bloom_level="understand",
                self_assessed_difficulty="basic",
                payload={},
                owner_id=user_id,
                visibility="private",
                source="ai",
                source_model="deepseek-flash",
                quality_score=Decimal("4.5"),
                quality_detail={},
                status="auto_passed",
                version=1,
                is_deleted=False,
                created_by=user_id,
                created_at=now,
                updated_at=now,
            )
            child = QuestionRecord(
                id=child_id,
                subject_id=subject_id,
                type="single_choice",
                parent_question_id=parent_id,
                stem="迁移保留变式题",
                normalized_stem_hash="b" * 64,
                options=parent.options,
                answer={"correct_keys": ["A"]},
                analysis="变式解析",
                error_cause_hint="",
                difficulty="basic",
                bloom_level="understand",
                self_assessed_difficulty="basic",
                payload={},
                owner_id=user_id,
                visibility="private",
                source="ai",
                source_model="deepseek-flash",
                quality_score=Decimal("4.5"),
                quality_detail={},
                status="auto_passed",
                version=1,
                is_deleted=False,
                created_by=user_id,
                created_at=now,
                updated_at=now,
            )
            session.add(parent)
            await session.flush()
            session.add(child)
            await session.commit()
    finally:
        await engine.dispose()

    migrate(test_database_url, "downgrade", "0009_review_attempts")
    connection = await asyncpg.connect(
        test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        assert await connection.fetchval(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name='questions' AND column_name='parent_question_id'"
        ) == 0
        assert await connection.fetchval(
            "SELECT count(*) FROM questions WHERE id IN ($1, $2)",
            parent_id,
            child_id,
        ) == 2
    finally:
        await connection.close()

    migrate(test_database_url, "upgrade", "head")
