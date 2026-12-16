from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from sqlalchemy import text

from app.application.accounts import AccountService, CreateAccount
from app.application.knowledge_ports import (
    CreateChapter,
    CreateKnowledgePoint,
    CreateSubject,
    UpdateChapter,
    UpdateKnowledgePoint,
    UpdateSubject,
)
from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.core.security import PasswordHasher
from app.domain.accounts import Role
from app.domain.knowledge import BloomLevel, Difficulty
from app.infrastructure.db import SqlAlchemyAccountStore
from app.infrastructure.knowledge_store import (
    KnowledgeParentInactive,
    KnowledgeRecordConflict,
    KnowledgeRecordNotFound,
    SqlAlchemyKnowledgeRepository,
)

BACKEND = Path(__file__).resolve().parents[2]
ACTOR_PASSWORD = "knowledge persistence password"


def migrate(test_database_url: str, *arguments: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = test_database_url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *arguments],
        cwd=BACKEND,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


async def postgres(test_database_url: str) -> asyncpg.Connection:
    return await asyncpg.connect(
        test_database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )


@pytest.fixture
async def repository(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[tuple[SqlAlchemyKnowledgeRepository, object, object, str]]:
    migrate(test_database_url, "upgrade", "head")
    settings = Settings.load().model_copy(update={"database_url": test_database_url})
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    async with sessions() as session:
        accounts = AccountService(SqlAlchemyAccountStore(session), PasswordHasher())
        actor = await accounts.create_account(
            CreateAccount("knowledge-admin@example.com", Role.ADMIN, ACTOR_PASSWORD)
        )
        yield (
            SqlAlchemyKnowledgeRepository(session),
            session,
            actor.id,
            test_database_url,
        )
    await engine.dispose()


@pytest.mark.asyncio
async def test_migration_has_required_tables_constraints_and_round_trip(
    empty_test_database: None,
    test_database_url: str,
) -> None:
    migrate(test_database_url, "upgrade", "head")
    connection = await postgres(test_database_url)
    try:
        tables = {
            row["tablename"]
            for row in await connection.fetch(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
            )
        }
        assert {
            "subjects",
            "chapters",
            "knowledge_points",
            "kp_relations",
            "audit_logs",
        } <= tables
        constraints = {
            row["conname"]
            for row in await connection.fetch(
                "SELECT conname FROM pg_constraint WHERE connamespace = 'public'::regnamespace"
            )
        }
        assert {
            "uq_subjects_code",
            "uq_chapters_subject_code",
            "uq_knowledge_points_subject_code",
            "fk_knowledge_points_chapter_subject",
            "fk_kp_relations_prerequisite_subject",
            "fk_kp_relations_dependent_subject",
            "ck_knowledge_points_bloom_levels",
            "ck_kp_relations_strength",
        } <= constraints
    finally:
        await connection.close()

    migrate(test_database_url, "downgrade", "0002_login_lockouts")
    connection = await postgres(test_database_url)
    try:
        assert await connection.fetchval("SELECT to_regclass('public.subjects')") is None
    finally:
        await connection.close()
    migrate(test_database_url, "upgrade", "head")


@pytest.mark.asyncio
async def test_repository_creates_updates_disables_and_restores_nodes(
    repository,
) -> None:
    repo, _, actor_id, _ = repository
    subject = await repo.create_subject(
        CreateSubject("  Python-Basics ", "Python 程序设计", "课程说明", 1, actor_id)
    )
    assert subject.code == "python-basics"
    assert subject.is_active

    disabled_subject = await repo.update_subject(
        UpdateSubject(
            subject.id,
            subject.code,
            "Python 程序设计",
            "更新说明",
            2,
            False,
            actor_id,
        )
    )
    assert not disabled_subject.is_active
    assert disabled_subject.sort_order == 2

    with pytest.raises(KnowledgeParentInactive):
        await repo.create_chapter(CreateChapter(subject.id, "loops", "循环结构", None, 0, actor_id))
    active_subject = await repo.update_subject(
        UpdateSubject(
            subject.id,
            subject.code,
            subject.name,
            "更新说明",
            2,
            True,
            actor_id,
        )
    )
    chapter = await repo.create_chapter(
        CreateChapter(active_subject.id, "loops", "循环结构", None, 0, actor_id)
    )
    disabled_chapter = await repo.update_chapter(
        UpdateChapter(
            chapter.id,
            chapter.code,
            chapter.name,
            "章节说明",
            1,
            False,
            actor_id,
        )
    )
    assert not disabled_chapter.is_active
    active_chapter = await repo.update_chapter(
        UpdateChapter(
            chapter.id,
            chapter.code,
            chapter.name,
            "章节说明",
            1,
            True,
            actor_id,
        )
    )
    point = await repo.create_knowledge_point(
        CreateKnowledgePoint(
            active_subject.id,
            active_chapter.id,
            "loops.break",
            "break 语句",
            "终止当前循环",
            Difficulty.BASIC,
            (BloomLevel.UNDERSTAND, BloomLevel.APPLY),
            0,
            actor_id,
        )
    )
    assert point.bloom_levels == (BloomLevel.UNDERSTAND, BloomLevel.APPLY)

    disabled_point = await repo.update_knowledge_point(
        UpdateKnowledgePoint(
            point.id,
            point.code,
            "break 与循环控制",
            point.description,
            Difficulty.INTERMEDIATE,
            (BloomLevel.APPLY,),
            3,
            False,
            actor_id,
        )
    )
    assert not disabled_point.is_active
    enabled_tree = await repo.get_tree(include_inactive=False)
    assert enabled_tree.knowledge_points == ()
    full_tree = await repo.get_tree(include_inactive=True)
    assert len(full_tree.subjects) == 1
    assert len(full_tree.chapters) == 1
    assert full_tree.knowledge_points[0].id == point.id
    assert full_tree.knowledge_points[0].is_active is False

    restored = await repo.update_knowledge_point(
        UpdateKnowledgePoint(
            point.id,
            point.code,
            "break 与循环控制",
            point.description,
            Difficulty.INTERMEDIATE,
            (BloomLevel.APPLY,),
            3,
            True,
            actor_id,
        )
    )
    assert restored.is_active


@pytest.mark.asyncio
async def test_repository_enforces_scope_uniqueness_and_records_success_only_audits(
    repository,
    test_database_url: str,
) -> None:
    repo, session, actor_id, _ = repository
    first = await repo.create_subject(CreateSubject("python", "Python", None, 0, actor_id))
    second = await repo.create_subject(CreateSubject("java", "Java", None, 1, actor_id))
    assert await session.scalar(text("SELECT count(*) FROM audit_logs")) == 2
    await session.rollback()

    with pytest.raises(KnowledgeRecordConflict):
        await repo.create_subject(CreateSubject(" PYTHON ", "重复课程", None, 2, actor_id))
    assert await session.scalar(text("SELECT count(*) FROM audit_logs")) == 2
    await session.rollback()

    first_chapter = await repo.create_chapter(
        CreateChapter(first.id, "basics", "基础", None, 0, actor_id)
    )
    second_chapter = await repo.create_chapter(
        CreateChapter(second.id, "basics", "基础", None, 0, actor_id)
    )
    assert first_chapter.code == second_chapter.code == "basics"

    with pytest.raises(KnowledgeRecordConflict):
        await repo.create_chapter(CreateChapter(first.id, "BASICS", "重复章节", None, 1, actor_id))
    with pytest.raises(KnowledgeRecordConflict):
        await repo.create_knowledge_point(
            CreateKnowledgePoint(
                first.id,
                second_chapter.id,
                "cross.course",
                "跨课程章节",
                None,
                Difficulty.BASIC,
                (BloomLevel.REMEMBER,),
                0,
                actor_id,
            )
        )
    with pytest.raises(KnowledgeRecordNotFound):
        await repo.update_subject(
            UpdateSubject(
                uuid4(),
                "missing",
                "不存在",
                None,
                0,
                True,
                actor_id,
            )
        )

    connection = await postgres(test_database_url)
    try:
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                """
                INSERT INTO knowledge_points (
                    id, subject_id, chapter_id, code, name, reference_difficulty,
                    bloom_levels, sort_order, is_active
                ) VALUES ($1, $2, $3, 'bad-levels', '非法层次', 'basic',
                          '["remember","remember"]'::jsonb, 0, true)
                """,
                uuid4(),
                first.id,
                first_chapter.id,
            )
        with pytest.raises(asyncpg.ForeignKeyViolationError):
            await connection.execute(
                """
                INSERT INTO knowledge_points (
                    id, subject_id, chapter_id, code, name, reference_difficulty,
                    bloom_levels, sort_order, is_active
                ) VALUES ($1, $2, $3, 'wrong-course', '跨课程章节', 'basic',
                          '["remember"]'::jsonb, 0, true)
                """,
                uuid4(),
                first.id,
                second_chapter.id,
            )
        point_a = uuid4()
        point_b = uuid4()
        for point_id, code in ((point_a, "a"), (point_b, "b")):
            await connection.execute(
                """
                INSERT INTO knowledge_points (
                    id, subject_id, chapter_id, code, name, reference_difficulty,
                    bloom_levels, sort_order, is_active
                ) VALUES ($1, $2, $3, $4, $4, 'basic', '["remember"]'::jsonb, 0, true)
                """,
                point_id,
                first.id,
                first_chapter.id,
                code,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                """
                INSERT INTO kp_relations (
                    id, subject_id, prerequisite_id, knowledge_point_id,
                    strength, created_by
                ) VALUES ($1, $2, $3, $4, 0.00, $5)
                """,
                uuid4(),
                first.id,
                point_a,
                point_b,
                actor_id,
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await connection.execute(
                """
                INSERT INTO kp_relations (
                    id, subject_id, prerequisite_id, knowledge_point_id,
                    strength, created_by
                ) VALUES ($1, $2, $3, $4, 1.01, $5)
                """,
                uuid4(),
                first.id,
                point_a,
                point_b,
                actor_id,
            )
    finally:
        await connection.close()
