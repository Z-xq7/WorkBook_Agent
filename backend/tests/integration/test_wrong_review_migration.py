from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from sqlalchemy import text

from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.core.security import PasswordHasher
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.db import UserRecord
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
)
from app.infrastructure.wrong_review_models import ReviewPlanRecord, WrongQuestionRecord

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "wrong review migration password"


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
async def test_review_attempt_migration_preserves_data_and_round_trips(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    migrate(test_database_url, "upgrade", "0008_wrong_review")
    settings = Settings.load().model_copy(update={"database_url": test_database_url})
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    user_id = uuid4()
    wrong_id = uuid4()
    plan_id = uuid4()
    now = datetime.now(UTC)
    try:
        async with sessions() as session:
            user = UserRecord(
                id=user_id,
                login="migration-student@example.com",
                password_hash=PasswordHasher().hash(PASSWORD),
                role="student",
                status="active",
            )
            subject = SubjectRecord(
                id=uuid4(),
                code="migration-python",
                name="迁移测试课程",
                description=None,
                sort_order=0,
                is_active=True,
            )
            chapter = ChapterRecord(
                id=uuid4(),
                subject_id=subject.id,
                code="migration-loops",
                name="迁移测试章节",
                description=None,
                sort_order=0,
                is_active=True,
            )
            point = KnowledgePointRecord(
                id=uuid4(),
                subject_id=subject.id,
                chapter_id=chapter.id,
                code="migration-loops.for",
                name="迁移测试考点",
                description=None,
                reference_difficulty="basic",
                bloom_levels=["understand"],
                sort_order=0,
                is_active=True,
            )
            question_id = uuid4()
            question_stem = "迁移保留的题目"
            question_options = [
                {"key": "A", "text": "正确"},
                {"key": "B", "text": "错误"},
                {"key": "C", "text": "错误"},
                {"key": "D", "text": "错误"},
            ]
            question_answer = {"correct_keys": ["A"]}
            question_analysis = "迁移解析"
            exercise = ExerciseRecord(
                id=uuid4(),
                user_id=user.id,
                subject_id=subject.id,
                source="generation",
                params_snapshot={},
                status="submitted",
                total_count=1,
                kp_scope_hash=None,
                correct_count=0,
                started_at=now,
                submitted_at=now,
                offline_mode=False,
                created_at=now,
                updated_at=now,
            )
            item = ExerciseItemRecord(
                id=uuid4(),
                exercise_id=exercise.id,
                question_id=question_id,
                snapshot={
                    "type": "single_choice",
                    "stem": question_stem,
                    "options": question_options,
                    "answer": question_answer,
                    "analysis": question_analysis,
                    "difficulty": "basic",
                    "bloom_level": "understand",
                },
                seq=1,
                answer={"keys": []},
                is_correct=False,
            )
            answer = AnswerRecord(
                id=uuid4(),
                user_id=user.id,
                question_id=question_id,
                exercise_item_id=item.id,
                answer={"keys": []},
                is_correct=False,
                score=Decimal("0"),
                error_cause=None,
                difficulty="basic",
                bloom_level="understand",
                attribution=None,
                is_review=False,
                duration_ms=None,
                created_at=now,
            )
            wrong = WrongQuestionRecord(
                id=wrong_id,
                user_id=user.id,
                question_id=question_id,
                last_exercise_item_id=item.id,
                last_answer_record_id=answer.id,
                wrong_count=1,
                error_cause=None,
                interval_round=0,
                consecutive_correct=0,
                status="active",
                is_favorite=False,
                last_wrong_at=now,
                created_at=now,
                updated_at=now,
            )
            plan = ReviewPlanRecord(
                id=plan_id,
                user_id=user.id,
                wrong_question_id=wrong.id,
                round=1,
                due_date=date(2026, 12, 16),
                status="completed",
                completed_at=now,
                answer_record_id=answer.id,
            )
            session.add(user)
            await session.flush()
            session.add(subject)
            await session.flush()
            session.add(chapter)
            await session.flush()
            session.add(point)
            await session.flush()
            await session.execute(
                text(
                    """
                    INSERT INTO questions (
                        id, subject_id, type, stem, normalized_stem_hash,
                        options, answer, analysis, error_cause_hint,
                        difficulty, bloom_level, self_assessed_difficulty,
                        payload, owner_id, visibility, source, source_model,
                        quality_score, quality_detail, status, version,
                        is_deleted, created_by
                    ) VALUES (
                        :id, :subject_id, :type, :stem, :normalized_stem_hash,
                        CAST(:options AS jsonb), CAST(:answer AS jsonb),
                        :analysis, :error_cause_hint, :difficulty, :bloom_level,
                        :self_assessed_difficulty, CAST(:payload AS jsonb),
                        :owner_id, :visibility, :source, :source_model,
                        :quality_score, CAST(:quality_detail AS jsonb),
                        :status, :version, :is_deleted, :created_by
                    )
                    """
                ),
                {
                    "id": question_id,
                    "subject_id": subject.id,
                    "type": "single_choice",
                    "stem": question_stem,
                    "normalized_stem_hash": "a" * 64,
                    "options": json.dumps(question_options, ensure_ascii=False),
                    "answer": json.dumps(question_answer, ensure_ascii=False),
                    "analysis": question_analysis,
                    "error_cause_hint": "",
                    "difficulty": "basic",
                    "bloom_level": "understand",
                    "self_assessed_difficulty": "basic",
                    "payload": "{}",
                    "owner_id": user.id,
                    "visibility": "private",
                    "source": "ai",
                    "source_model": "deepseek-flash",
                    "quality_score": Decimal("4.5"),
                    "quality_detail": "{}",
                    "status": "auto_passed",
                    "version": 1,
                    "is_deleted": False,
                    "created_by": user.id,
                },
            )
            # 0008 的 exercises 表没有 mode 列，用显式列清单的原生 INSERT 避开 ORM 新列。
            await session.execute(
                text(
                    "INSERT INTO exercises ("
                    "id, user_id, subject_id, source, params_snapshot, status, "
                    "total_count, kp_scope_hash, correct_count, started_at, "
                    "submitted_at, offline_mode, created_at, updated_at"
                    ") VALUES ("
                    ":id, :user_id, :subject_id, :source, "
                    "CAST(:params AS jsonb), :status, :total_count, NULL, "
                    ":correct_count, :started_at, :submitted_at, :offline_mode, "
                    ":created_at, :updated_at"
                    ")"
                ),
                {
                    "id": exercise.id,
                    "user_id": exercise.user_id,
                    "subject_id": exercise.subject_id,
                    "source": exercise.source,
                    "params": "{}",
                    "status": exercise.status,
                    "total_count": exercise.total_count,
                    "correct_count": exercise.correct_count,
                    "started_at": exercise.started_at,
                    "submitted_at": exercise.submitted_at,
                    "offline_mode": exercise.offline_mode,
                    "created_at": exercise.created_at,
                    "updated_at": exercise.updated_at,
                },
            )
            session.add(item)
            await session.flush()
            session.add(answer)
            await session.flush()
            session.add(
                QuestionKnowledgePointRecord(
                    question_id=question_id,
                    knowledge_point_id=point.id,
                    subject_id=subject.id,
                    is_primary=True,
                )
            )
            await session.flush()
            session.add(wrong)
            await session.flush()
            session.add(plan)
            await session.commit()
    finally:
        await engine.dispose()

    migrate(test_database_url, "upgrade", "head")
    connection = await asyncpg.connect(
        test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        assert await connection.fetchval(
            "SELECT count(*) FROM pg_constraint WHERE conname='uq_review_wrong_round'"
        ) == 0
        assert await connection.fetchval(
            "SELECT count(*) FROM pg_indexes WHERE indexname='ix_review_wrong_round'"
        ) == 1
        assert await connection.fetchval(
            "SELECT status FROM review_plans WHERE id=$1",
            plan_id,
        ) == "completed"
        second_plan_id = uuid4()
        await connection.execute(
            "INSERT INTO review_plans "
            "(id,user_id,wrong_question_id,round,due_date,status) "
            "VALUES ($1,$2,$3,1,$4,'pending')",
            second_plan_id,
            user_id,
            wrong_id,
            date(2026, 12, 16) + timedelta(days=1),
        )
        assert await connection.fetchval(
            "SELECT count(*) FROM review_plans WHERE wrong_question_id=$1 AND round=1",
            wrong_id,
        ) == 2
        await connection.execute(
            "DELETE FROM review_plans WHERE id=$1",
            second_plan_id,
        )
    finally:
        await connection.close()

    migrate(test_database_url, "downgrade", "0008_wrong_review")
    connection = await asyncpg.connect(
        test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        assert await connection.fetchval(
            "SELECT count(*) FROM pg_constraint WHERE conname='uq_review_wrong_round'"
        ) == 1
        assert await connection.fetchval(
            "SELECT count(*) FROM pg_indexes WHERE indexname='ix_review_wrong_round'"
        ) == 0
        assert await connection.fetchval(
            "SELECT status FROM review_plans WHERE id=$1",
            plan_id,
        ) == "completed"
    finally:
        await connection.close()
    migrate(test_database_url, "upgrade", "head")
