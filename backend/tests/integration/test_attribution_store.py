from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, event, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.attribution_service import AttributionService
from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.attribution_store import SqlAlchemyAttributionStore
from app.infrastructure.db import UserRecord
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    KnowledgeRelationRecord,
    SubjectRecord,
)
from app.infrastructure.mastery_models import MasteryRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)

BACKEND = Path(__file__).resolve().parents[2]


def migrate(database_url: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = database_url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@dataclass(frozen=True)
class AttributionIds:
    user: UUID
    subject: UUID
    current: UUID
    strong_predecessor: UUID
    weak_predecessor: UUID
    grandparent: UUID
    extra_predecessor: UUID


@dataclass(frozen=True)
class AttributionHarness:
    sessions: object
    engine: object
    ids: AttributionIds


@pytest.fixture
async def attribution_harness(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[AttributionHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={"database_url": test_database_url}
    )
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    ids = AttributionIds(
        user=uuid4(),
        subject=uuid4(),
        current=uuid4(),
        strong_predecessor=uuid4(),
        weak_predecessor=uuid4(),
        grandparent=uuid4(),
        extra_predecessor=uuid4(),
    )
    chapter_id = uuid4()
    async with sessions() as session:
        session.add(
            UserRecord(
                id=ids.user,
                login="attribution-store@example.com",
                password_hash="not-used",
                role="student",
                status="active",
            )
        )
        await session.flush()
        session.add(
            SubjectRecord(
                id=ids.subject,
                code="python",
                name="Python 程序设计",
                description=None,
                sort_order=0,
                is_active=True,
            )
        )
        await session.flush()
        session.add(
            ChapterRecord(
                id=chapter_id,
                subject_id=ids.subject,
                code="loops",
                name="循环结构",
                description=None,
                sort_order=0,
                is_active=True,
            )
        )
        await session.flush()
        levels = {
            ids.current: ["understand"],
            ids.strong_predecessor: ["understand"],
            ids.weak_predecessor: ["remember", "understand"],
            ids.grandparent: ["understand"],
            ids.extra_predecessor: ["understand"],
        }
        names = {
            ids.current: "循环应用",
            ids.strong_predecessor: "循环基础",
            ids.weak_predecessor: "表达式基础",
            ids.grandparent: "变量基础",
            ids.extra_predecessor: "补充前驱",
        }
        for index, point_id in enumerate(levels):
            session.add(
                KnowledgePointRecord(
                    id=point_id,
                    subject_id=ids.subject,
                    chapter_id=chapter_id,
                    code=f"loops.point{index}",
                    name=names[point_id],
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=levels[point_id],
                    sort_order=index,
                    is_active=True,
                )
            )
        await session.flush()
        session.add_all(
            [
                KnowledgeRelationRecord(
                    id=uuid4(),
                    subject_id=ids.subject,
                    prerequisite_id=ids.strong_predecessor,
                    knowledge_point_id=ids.current,
                    strength=Decimal("0.90"),
                    created_by=ids.user,
                ),
                KnowledgeRelationRecord(
                    id=uuid4(),
                    subject_id=ids.subject,
                    prerequisite_id=ids.weak_predecessor,
                    knowledge_point_id=ids.current,
                    strength=Decimal("0.80"),
                    created_by=ids.user,
                ),
                KnowledgeRelationRecord(
                    id=uuid4(),
                    subject_id=ids.subject,
                    prerequisite_id=ids.grandparent,
                    knowledge_point_id=ids.strong_predecessor,
                    strength=Decimal("0.50"),
                    created_by=ids.user,
                ),
            ]
        )
        session.add_all(
            [
                MasteryRecord(
                    id=uuid4(),
                    user_id=ids.user,
                    knowledge_point_id=ids.current,
                    bloom_level="understand",
                    value=Decimal("0.380"),
                    window_rate=Decimal("0.600"),
                    version=2,
                    updated_at=datetime.now(UTC),
                ),
                MasteryRecord(
                    id=uuid4(),
                    user_id=ids.user,
                    knowledge_point_id=ids.strong_predecessor,
                    bloom_level="understand",
                    value=Decimal("0.550"),
                    window_rate=Decimal("0.600"),
                    version=1,
                    updated_at=datetime.now(UTC),
                ),
                MasteryRecord(
                    id=uuid4(),
                    user_id=ids.user,
                    knowledge_point_id=ids.weak_predecessor,
                    bloom_level="remember",
                    value=Decimal("0.350"),
                    window_rate=Decimal("0.600"),
                    version=1,
                    updated_at=datetime.now(UTC),
                ),
            ]
        )
        await session.commit()
    try:
        yield AttributionHarness(
            sessions=sessions,
            engine=engine,
            ids=ids,
        )
    finally:
        await engine.dispose()


async def seed_recent_answers(
    harness: AttributionHarness,
    session: AsyncSession,
) -> None:
    now = datetime.now(UTC)
    question_id = uuid4()
    session.add(
        QuestionRecord(
            id=question_id,
            subject_id=harness.ids.subject,
            type="single_choice",
            stem="归因近期作答测试题",
            normalized_stem_hash="a" * 64,
            options=[
                {"key": "A", "text": "正确"},
                {"key": "B", "text": "错误"},
                {"key": "C", "text": "错误"},
                {"key": "D", "text": "错误"},
            ],
            answer={"correct_keys": ["A"]},
            analysis="解析",
            error_cause_hint="",
            difficulty="basic",
            bloom_level="understand",
            self_assessed_difficulty="basic",
            payload={},
            owner_id=harness.ids.user,
            visibility="private",
            source="ai",
            source_model="deepseek-flash",
            quality_score=Decimal("4.5"),
            quality_detail={},
            status="auto_passed",
            version=1,
            is_deleted=False,
            created_by=harness.ids.user,
        )
    )
    await session.flush()
    session.add(
        QuestionKnowledgePointRecord(
            question_id=question_id,
            knowledge_point_id=harness.ids.current,
            subject_id=harness.ids.subject,
            is_primary=True,
        )
    )
    correctness = [True, True, False, True, True, False]
    for index, correct in enumerate(correctness):
        exercise_id, item_id = uuid4(), uuid4()
        session.add(
            ExerciseRecord(
                id=exercise_id,
                user_id=harness.ids.user,
                subject_id=harness.ids.subject,
                source="generation",
                params_snapshot={},
                status="submitted",
                total_count=1,
                kp_scope_hash=None,
                correct_count=int(correct),
                started_at=now,
                submitted_at=now,
                offline_mode=False,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            ExerciseItemRecord(
                id=item_id,
                exercise_id=exercise_id,
                question_id=question_id,
                snapshot={
                    "type": "single_choice",
                    "stem": "归因近期作答测试题",
                    "options": [{"key": "A", "text": "正确"}],
                    "answer": {"correct_keys": ["A"]},
                    "analysis": "解析",
                    "difficulty": "basic",
                    "bloom_level": "understand",
                },
                seq=1,
                answer={"keys": ["A"] if correct else []},
                is_correct=correct,
            )
        )
        await session.flush()
        session.add(
            AnswerRecord(
                id=uuid4(),
                user_id=harness.ids.user,
                question_id=question_id,
                exercise_item_id=item_id,
                answer={"keys": ["A"] if correct else []},
                is_correct=correct,
                score=Decimal("1" if correct else "0"),
                error_cause=None,
                difficulty="basic",
                bloom_level="understand",
                attribution=None,
                is_review=index == 1,
                duration_ms=None,
                created_at=now + timedelta(minutes=index),
            )
        )
    await session.commit()


@pytest.mark.asyncio
async def test_context_uses_only_direct_predecessors_and_fixed_queries(
    attribution_harness: AttributionHarness,
) -> None:
    harness = attribution_harness
    async with harness.sessions() as session:
        await seed_recent_answers(harness, session)
        service = AttributionService(
            store=SqlAlchemyAttributionStore(session)
        )
        selects: list[str] = []

        def count_select(
            _connection,
            _cursor,
            statement,
            _parameters,
            _context,
            _executemany,
        ) -> None:
            if statement.lstrip().upper().startswith("SELECT"):
                selects.append(statement)

        event.listen(harness.engine.sync_engine, "before_cursor_execute", count_select)
        try:
            first = await service.diagnose(
                user_id=harness.ids.user,
                current_kp_id=harness.ids.current,
                bloom_level="understand",
            )
            first_count = len(selects)
            session.add(
                KnowledgeRelationRecord(
                    id=uuid4(),
                    subject_id=harness.ids.subject,
                    prerequisite_id=harness.ids.extra_predecessor,
                    knowledge_point_id=harness.ids.current,
                    strength=Decimal("0.10"),
                    created_by=harness.ids.user,
                )
            )
            await session.commit()
            selects.clear()
            second = await service.diagnose(
                user_id=harness.ids.user,
                current_kp_id=harness.ids.current,
                bloom_level="understand",
            )
            second_count = len(selects)
        finally:
            event.remove(
                harness.engine.sync_engine,
                "before_cursor_execute",
                count_select,
            )

    assert first_count == second_count
    assert first["conclusion"] == "prerequisite_weak"
    assert first["suspect_kp_id"] == str(harness.ids.weak_predecessor)
    assert first["thresholds"] == {"intervention": 0.6, "attribution": 0.4}
    evidence = first["evidence"]
    assert evidence[0]["role"] == "current"
    assert evidence[0]["recent_accuracy"] == 0.6
    assert evidence[0]["recent_sample_count"] == 5
    assert [item["kp_id"] for item in evidence[1:]] == [
        str(harness.ids.strong_predecessor),
        str(harness.ids.weak_predecessor),
    ]
    weak = evidence[2]
    assert weak["mastery"] == 0.325
    assert weak["mastery_degraded"] is True
    assert weak["relation_strength"] == 0.8
    assert str(harness.ids.grandparent) not in {
        item["kp_id"] for item in evidence
    }
    assert second["conclusion"] == "prerequisite_weak"


@pytest.mark.asyncio
async def test_service_distinguishes_intervention_and_attribution_thresholds(
    attribution_harness: AttributionHarness,
) -> None:
    harness = attribution_harness
    async with harness.sessions() as session:
        service = AttributionService(
            store=SqlAlchemyAttributionStore(session)
        )
        current = await session.scalar(
            select(MasteryRecord).where(
                MasteryRecord.user_id == harness.ids.user,
                MasteryRecord.knowledge_point_id == harness.ids.current,
            )
        )
        assert current is not None
        current.value = Decimal("0.550")
        await session.commit()
        self_weak = await service.diagnose(
            user_id=harness.ids.user,
            current_kp_id=harness.ids.current,
            bloom_level="understand",
        )
        current.value = Decimal("0.600")
        await session.commit()
        not_triggered = await service.diagnose(
            user_id=harness.ids.user,
            current_kp_id=harness.ids.current,
            bloom_level="understand",
        )
        await session.execute(
            delete(MasteryRecord).where(
                MasteryRecord.id == current.id
            )
        )
        await session.commit()
        insufficient = await service.diagnose(
            user_id=harness.ids.user,
            current_kp_id=harness.ids.current,
            bloom_level="understand",
        )

    assert self_weak["conclusion"] == "self_weak"
    assert self_weak["evidence"][1:] == []
    assert not_triggered["conclusion"] == "not_triggered"
    assert insufficient["conclusion"] == "insufficient_data"
