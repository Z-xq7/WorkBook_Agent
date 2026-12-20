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

from app.application.review_ports import (
    ReviewFilter,
    ReviewQueueKind,
    ReviewQueueQuery,
    ReviewSort,
)
from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.domain.questions import QuestionStatus, QuestionVisibility
from app.infrastructure.db import UserRecord
from app.infrastructure.generation_models import GenerationTaskRecord, TaskStepRecord
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.question_models import (
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.review_store import SqlAlchemyReviewStore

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
class StoreSeed:
    sessions: object
    user_id: UUID
    subject_id: UUID
    point_ids: tuple[UUID, UUID]
    task_id: UUID
    high_question_id: UUID
    low_question_id: UUID
    active_question_id: UUID
    suspended_question_id: UUID


@pytest.fixture
async def review_seed(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[StoreSeed]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={"database_url": test_database_url}
    )
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    user_id, subject_id, chapter_id, first_point, second_point = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    task_id = uuid4()
    ids = {
        "high": uuid4(),
        "low": uuid4(),
        "active": uuid4(),
        "suspended": uuid4(),
    }
    async with sessions() as session:
        session.add(
            UserRecord(
                id=user_id,
                login="review-store@example.com",
                password_hash="unused",
                role="student",
                status="active",
            )
        )
        await session.flush()
        session.add(
            SubjectRecord(
                id=subject_id,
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
                subject_id=subject_id,
                code="loops",
                name="循环结构",
                description=None,
                sort_order=0,
                is_active=True,
            )
        )
        await session.flush()
        session.add_all(
            [
                KnowledgePointRecord(
                    id=point_id,
                    subject_id=subject_id,
                    chapter_id=chapter_id,
                    code=f"loops.{index}",
                    name=f"循环考点 {index}",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand", "apply"],
                    sort_order=index,
                    is_active=True,
                )
                for index, point_id in enumerate(
                    (first_point, second_point)
                )
            ]
        )
        await session.flush()
        session.add(
            GenerationTaskRecord(
                id=task_id,
                user_id=user_id,
                task_type="generate",
                task_group="generation",
                status="succeeded",
                params={"exercise_id": str(uuid4())},
                progress={"stage": "persisting", "target": 1, "succeeded": 1},
                result={},
                model="deepseek-flash",
            )
        )
        await session.flush()
        configs = [
            (
                ids["high"],
                QuestionStatus.AUTO_PASSED,
                QuestionVisibility.PRIVATE,
                Decimal("4.80"),
                "deepseek-flash",
                first_point,
                None,
                None,
            ),
            (
                ids["low"],
                QuestionStatus.AUTO_PASSED,
                QuestionVisibility.PRIVATE,
                Decimal("4.20"),
                "model-b",
                second_point,
                None,
                None,
            ),
            (
                ids["active"],
                QuestionStatus.ACTIVE,
                QuestionVisibility.PUBLIC,
                Decimal("4.60"),
                "deepseek-flash",
                first_point,
                None,
                None,
            ),
            (
                ids["suspended"],
                QuestionStatus.SUSPENDED,
                QuestionVisibility.PRIVATE,
                Decimal("4.40"),
                "deepseek-flash",
                second_point,
                "auto_passed",
                "private",
            ),
        ]
        for index, (
            question_id,
            status,
            visibility,
            score,
            model,
            point_id,
            previous_status,
            previous_visibility,
        ) in enumerate(configs):
            session.add(
                QuestionRecord(
                    id=question_id,
                    subject_id=subject_id,
                    type="single_choice",
                    stem=f"待审核题目 {index}",
                    normalized_stem_hash=f"{index + 1}" * 64,
                    options=[
                        {"key": "A", "text": "正确项"},
                        {"key": "B", "text": "干扰一"},
                        {"key": "C", "text": "干扰二"},
                        {"key": "D", "text": "干扰三"},
                    ],
                    answer={"correct_keys": ["A"]},
                    analysis="答案解析",
                    error_cause_hint="错因",
                    difficulty="basic",
                    bloom_level="understand",
                    self_assessed_difficulty="basic",
                    payload={},
                    owner_id=user_id,
                    visibility=visibility.value,
                    source="ai",
                    source_model=model,
                    quality_score=score,
                    quality_detail={
                        "scores": {
                            "answer_correctness": 4.8,
                            "solvability": 4.7,
                            "kp_hit": 4.6,
                        }
                    },
                    status=status.value,
                    previous_status=previous_status,
                    previous_visibility=previous_visibility,
                    version=2 if status is QuestionStatus.SUSPENDED else 1,
                    is_deleted=False,
                    created_by=user_id,
                    created_at=datetime(2026, 12, 15, tzinfo=UTC)
                    + timedelta(minutes=index),
                    updated_at=datetime(2026, 12, 15, tzinfo=UTC)
                    + timedelta(minutes=index),
                )
            )
            await session.flush()
            session.add(
                QuestionKnowledgePointRecord(
                    question_id=question_id,
                    knowledge_point_id=point_id,
                    subject_id=subject_id,
                    is_primary=True,
                )
            )
        session.add(
            TaskStepRecord(
                id=uuid4(),
                task_id=task_id,
                question_index=1,
                stage="persisting",
                status="passed",
                gate=None,
                attempt=1,
                detail={"question_id": str(ids["high"])},
            )
        )
        await session.commit()
    try:
        yield StoreSeed(
            sessions=sessions,
            user_id=user_id,
            subject_id=subject_id,
            point_ids=(first_point, second_point),
            task_id=task_id,
            high_question_id=ids["high"],
            low_question_id=ids["low"],
            active_question_id=ids["active"],
            suspended_question_id=ids["suspended"],
        )
    finally:
        await engine.dispose()


def query(
    *,
    queue: ReviewQueueKind = ReviewQueueKind.PENDING,
    filters: ReviewFilter | None = None,
    page: int = 1,
    size: int = 20,
    sort: ReviewSort = ReviewSort.QUALITY_DESC,
) -> ReviewQueueQuery:
    return ReviewQueueQuery(
        queue=queue,
        filters=filters or ReviewFilter(),
        page=page,
        size=size,
        sort=sort,
    )


@pytest.mark.asyncio
async def test_pending_queue_only_contains_auto_passed_private_and_sorts_quality_desc(
    review_seed: StoreSeed,
) -> None:
    async with review_seed.sessions() as session:
        result = await SqlAlchemyReviewStore(session).list_queue(query())

    assert [item.id for item in result.items] == [
        review_seed.high_question_id,
        review_seed.low_question_id,
    ]
    assert [item.quality_score for item in result.items] == [4.8, 4.2]


@pytest.mark.asyncio
async def test_revision_queue_only_contains_suspended_questions(
    review_seed: StoreSeed,
) -> None:
    async with review_seed.sessions() as session:
        result = await SqlAlchemyReviewStore(session).list_queue(
            query(queue=ReviewQueueKind.REVISION)
        )

    assert [item.id for item in result.items] == [
        review_seed.suspended_question_id
    ]
    assert result.items[0].previous_status == "auto_passed"
    assert result.items[0].previous_visibility == "private"


@pytest.mark.asyncio
async def test_queue_filters_subject_point_type_model_and_generation_task(
    review_seed: StoreSeed,
) -> None:
    async with review_seed.sessions() as session:
        store = SqlAlchemyReviewStore(session)
        point = await store.list_queue(
            query(
                filters=ReviewFilter(
                    subject_id=review_seed.subject_id,
                    knowledge_point_id=review_seed.point_ids[1],
                )
            )
        )
        model = await store.list_queue(
            query(filters=ReviewFilter(model="deepseek-flash"))
        )
        task = await store.list_queue(
            query(filters=ReviewFilter(task_id=review_seed.task_id))
        )
        wrong_type = await store.list_queue(
            query(filters=ReviewFilter(question_type="judge"))
        )

    assert [item.id for item in point.items] == [review_seed.low_question_id]
    assert [item.id for item in model.items] == [review_seed.high_question_id]
    assert [item.id for item in task.items] == [review_seed.high_question_id]
    assert wrong_type.items == ()


@pytest.mark.asyncio
async def test_queue_response_includes_answer_analysis_quality_and_primary_point(
    review_seed: StoreSeed,
) -> None:
    async with review_seed.sessions() as session:
        result = await SqlAlchemyReviewStore(session).list_queue(query())

    item = result.items[0]
    assert item.stem == "待审核题目 0"
    assert item.answer.correct_keys == ["A"]
    assert len(item.options) == 4
    assert item.analysis == "答案解析"
    assert item.quality_score == 4.8
    assert item.quality_detail == {
        "scores": {
            "answer_correctness": 4.8,
            "solvability": 4.7,
            "kp_hit": 4.6,
        }
    }
    assert item.subject.name == "Python 程序设计"
    assert item.knowledge_points[0].is_primary is True
    assert item.knowledge_points[0].id == review_seed.point_ids[0]


@pytest.mark.asyncio
async def test_queue_counts_ignore_filters_and_pagination_bounds_are_enforced(
    review_seed: StoreSeed,
) -> None:
    async with review_seed.sessions() as session:
        store = SqlAlchemyReviewStore(session)
        result = await store.list_queue(
            query(
                filters=ReviewFilter(model="model-b"),
                page=1,
                size=1,
            )
        )
        with pytest.raises(ValueError):
            await store.list_queue(query(page=1, size=101))

    assert result.total == 1
    assert result.counts.pending == 2
    assert result.counts.revision == 1
