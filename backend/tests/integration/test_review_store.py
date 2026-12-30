from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select

from app.application.review_ports import (
    ReviewFilter,
    ReviewQueueKind,
    ReviewQueueQuery,
    ReviewSort,
)
from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.core.security import PasswordHasher
from app.domain.questions import QuestionStatus, QuestionVisibility
from app.infrastructure.db import UserRecord
from app.infrastructure.generation_models import (
    GenerationTaskRecord,
    TaskStepRecord,
)
from app.infrastructure.knowledge_models import (
    AuditLogRecord,
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.question_models import (
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.review_store import SqlAlchemyReviewStore
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "review integration password"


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
    database_url: str
    user_id: UUID
    admin_id: UUID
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
    admin_id = uuid4()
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
                password_hash=PasswordHasher().hash(PASSWORD),
                role="student",
                status="active",
            )
        )
        session.add(
            UserRecord(
                id=admin_id,
                login="review-admin@example.com",
                password_hash=PasswordHasher().hash(PASSWORD),
                role="admin",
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
            database_url=test_database_url,
            user_id=user_id,
            admin_id=admin_id,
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


@asynccontextmanager
async def review_api_client(seed: StoreSeed) -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings.load().model_copy(update={"database_url": seed.database_url})
    app = create_app(settings)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        login = await client.post(
            "/api/v1/auth/login",
            json={"login": "review-admin@example.com", "password": PASSWORD},
        )
        assert login.status_code == 200
        client.headers["Authorization"] = (
            f"Bearer {login.json()['access_token']}"
        )
        yield client
    await app.state.engine.dispose()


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


def valid_patch(**updates: object) -> dict[str, object]:
    value: dict[str, object] = {
        "stem": "修改后的循环题",
        "options": [
            {"key": "A", "text": "结束循环"},
            {"key": "B", "text": "跳过本次循环"},
            {"key": "C", "text": "定义函数"},
            {"key": "D", "text": "创建列表"},
        ],
        "answer": {"correct_keys": ["A"]},
        "analysis": "答案解析",
        "error_cause_hint": "错因",
        "difficulty": "basic",
        "bloom_level": "understand",
        "self_assessed_difficulty": "basic",
    }
    value.update(updates)
    return value


@pytest.mark.asyncio
async def test_admin_lists_queue_and_resolves_publish_reject_and_edit_publish(
    review_seed: StoreSeed,
) -> None:
    async with review_api_client(review_seed) as client:
        queue = await client.get("/api/v1/admin/review-queue")
        assert queue.status_code == 200
        assert queue.json()["counts"] == {"pending": 2, "revision": 1}

        published = await client.post(
            f"/api/v1/admin/review/{review_seed.high_question_id}/resolve",
            json={"version": 1, "action": "publish"},
        )
        rejected = await client.post(
            f"/api/v1/admin/review/{review_seed.low_question_id}/resolve",
            json={"version": 1, "action": "reject"},
        )

    assert published.status_code == 200
    assert published.json()["status"] == "active"
    assert published.json()["visibility"] == "public"
    assert published.json()["version"] == 2
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "discarded"
    assert rejected.json()["visibility"] == "private"


@pytest.mark.asyncio
async def test_edit_publish_validates_content_updates_hash_clears_vector_and_increments_version(
    review_seed: StoreSeed,
) -> None:
    async with review_seed.sessions() as session:
        record = await session.get(
            QuestionRecord,
            review_seed.high_question_id,
        )
        assert record is not None
        record.embedding = [0.0] * 1024
        record.embedding_model = "old-model"
        record.embedding_dimension = 1024
        await session.commit()

    async with review_api_client(review_seed) as client:
        response = await client.post(
            f"/api/v1/admin/review/{review_seed.high_question_id}/resolve",
            json={
                "version": 1,
                "action": "edit_publish",
                "patch": valid_patch(),
                "reason": "修正题干",
            },
        )

    assert response.status_code == 200
    assert response.json()["version"] == 2
    async with review_seed.sessions() as session:
        record = await session.get(
            QuestionRecord,
            review_seed.high_question_id,
        )
        assert record is not None
        assert record.stem == "修改后的循环题"
        assert record.normalized_stem_hash != "1" * 64
        assert record.embedding is None
        assert record.embedding_model is None
        assert record.embedding_dimension is None
        assert record.status == "active"
        assert record.visibility == "public"


@pytest.mark.asyncio
async def test_stale_version_conflicts_and_concurrent_resolvers_only_commit_one_winner(
    review_seed: StoreSeed,
) -> None:
    async with review_api_client(review_seed) as client:
        responses = await asyncio.gather(
            client.post(
                f"/api/v1/admin/review/{review_seed.high_question_id}/resolve",
                json={"version": 1, "action": "publish"},
            ),
            client.post(
                f"/api/v1/admin/review/{review_seed.high_question_id}/resolve",
                json={"version": 1, "action": "publish"},
            ),
        )
        stale = await client.post(
            f"/api/v1/admin/review/{review_seed.high_question_id}/resolve",
            json={"version": 1, "action": "publish"},
        )

    assert sorted(response.status_code for response in responses) == [200, 409]
    conflict = next(
        response.json()
        for response in responses
        if response.status_code == 409
    )
    assert conflict["code"] == "REVIEW_CONFLICT"
    assert conflict["details"]["current_version"] == 2
    assert stale.status_code == 409


@pytest.mark.asyncio
async def test_edit_rejects_bad_content_unknown_field_and_writes_exact_audit(
    review_seed: StoreSeed,
) -> None:
    async with review_api_client(review_seed) as client:
        bad = await client.post(
            f"/api/v1/admin/review/{review_seed.high_question_id}/resolve",
            json={
                "version": 1,
                "action": "edit_publish",
                "patch": valid_patch(answer={"correct_keys": ["E"]}),
            },
        )
        extra = await client.post(
            f"/api/v1/admin/review/{review_seed.high_question_id}/resolve",
            json={
                "version": 1,
                "action": "edit_publish",
                "patch": {**valid_patch(), "status": "active"},
            },
        )
        ok = await client.post(
            f"/api/v1/admin/review/{review_seed.high_question_id}/resolve",
            json={
                "version": 1,
                "action": "edit_publish",
                "patch": valid_patch(),
                "reason": "  修正题干  ",
            },
        )

    assert bad.status_code == 422
    assert bad.json()["code"] == "QUESTION_VALIDATION_FAILED"
    assert extra.status_code == 422
    assert extra.json()["code"] == "REVIEW_PATCH_INVALID"
    assert ok.status_code == 200
    async with review_seed.sessions() as session:
        audits = list(
            await session.scalars(
                select(AuditLogRecord).where(
                    AuditLogRecord.target_id == review_seed.high_question_id
                )
            )
        )
        assert len(audits) == 1
        assert audits[0].action == "question.edit_publish"
        assert audits[0].actor_id == review_seed.admin_id
        assert audits[0].before["status"] == "auto_passed"
        assert audits[0].after["status"] == "active"
        assert audits[0].after["reason"] == "修正题干"


@pytest.mark.asyncio
async def test_student_receives_admin_required_and_missing_question_gets_404(
    review_seed: StoreSeed,
) -> None:
    async with review_api_client(review_seed) as client:
        missing = await client.post(
            f"/api/v1/admin/review/{uuid4()}/resolve",
            json={"version": 1, "action": "publish"},
        )
        del client.headers["Authorization"]
        login = await client.post(
            "/api/v1/auth/login",
            json={"login": "review-store@example.com", "password": PASSWORD},
        )
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        denied = await client.get("/api/v1/admin/review-queue")

    assert missing.status_code == 404
    assert missing.json()["code"] == "QUESTION_NOT_FOUND"
    assert denied.status_code == 403
    assert denied.json()["code"] == "ADMIN_REQUIRED"


@pytest.mark.asyncio
async def test_editing_question_does_not_change_existing_exercise_snapshot(
    review_seed: StoreSeed,
) -> None:
    from app.infrastructure.question_models import (
        ExerciseItemRecord,
        ExerciseRecord,
    )

    exercise_id, item_id = uuid4(), uuid4()
    snapshot = {"stem": "原始练习快照", "answer": {"correct_keys": ["A"]}}
    async with review_seed.sessions() as session:
        session.add(
            ExerciseRecord(
                id=exercise_id,
                user_id=review_seed.user_id,
                subject_id=review_seed.subject_id,
                source="generation",
                params_snapshot={},
                status="ongoing",
                total_count=1,
                kp_scope_hash=None,
            )
        )
        await session.flush()
        session.add(
            ExerciseItemRecord(
                id=item_id,
                exercise_id=exercise_id,
                question_id=review_seed.high_question_id,
                snapshot=snapshot,
                seq=1,
            )
        )
        await session.commit()

    async with review_api_client(review_seed) as client:
        response = await client.post(
            f"/api/v1/admin/review/{review_seed.high_question_id}/resolve",
            json={
                "version": 1,
                "action": "edit_publish",
                "patch": valid_patch(),
            },
        )
    assert response.status_code == 200
    async with review_seed.sessions() as session:
        item = await session.get(ExerciseItemRecord, item_id)
        assert item is not None
        assert item.snapshot == snapshot


@pytest.mark.asyncio
async def test_suspend_and_restore_active_question_to_public_origin(
    review_seed: StoreSeed,
) -> None:
    async with review_api_client(review_seed) as client:
        suspended = await client.post(
            f"/api/v1/admin/questions/{review_seed.active_question_id}/suspend",
            json={"version": 1, "reason": "人工发现命中率不足"},
        )
        revision = await client.get(
            "/api/v1/admin/review-queue?queue=revision"
        )
        restored = await client.post(
            f"/api/v1/admin/review/{review_seed.active_question_id}/resolve",
            json={"version": 2, "action": "restore"},
        )

    assert suspended.status_code == 200
    assert suspended.json()["status"] == "suspended"
    assert suspended.json()["visibility"] == "private"
    assert suspended.json()["version"] == 2
    assert revision.status_code == 200
    assert {
        item["id"] for item in revision.json()["items"]
    } == {
        str(review_seed.active_question_id),
        str(review_seed.suspended_question_id),
    }
    assert restored.status_code == 200
    assert restored.json()["status"] == "active"
    assert restored.json()["visibility"] == "public"
    assert restored.json()["version"] == 3


@pytest.mark.asyncio
async def test_private_restore_edit_restore_discard_and_corrupt_origin(
    review_seed: StoreSeed,
) -> None:
    async with review_api_client(review_seed) as client:
        restored = await client.post(
            f"/api/v1/admin/review/{review_seed.suspended_question_id}/resolve",
            json={"version": 2, "action": "restore"},
        )
        suspended_again = await client.post(
            f"/api/v1/admin/questions/{review_seed.suspended_question_id}/suspend",
            json={"version": 3, "reason": "再次复核"},
        )
        edited = await client.post(
            f"/api/v1/admin/review/{review_seed.suspended_question_id}/resolve",
            json={
                "version": 4,
                "action": "edit_restore",
                "patch": valid_patch(),
            },
        )

    assert (restored.status_code, restored.json()["status"], restored.json()["visibility"]) == (
        200,
        "auto_passed",
        "private",
    )
    assert suspended_again.status_code == 200
    assert edited.status_code == 200
    assert edited.json()["status"] == "auto_passed"
    assert edited.json()["visibility"] == "private"
    assert edited.json()["version"] == 5

    async with review_seed.sessions() as session:
        record = await session.get(
            QuestionRecord,
            review_seed.suspended_question_id,
        )
        assert record is not None
        record.previous_status = "auto_passed"
        record.previous_visibility = "public"
        record.status = "suspended"
        record.visibility = "private"
        await session.commit()
    async with review_api_client(review_seed) as client:
        invalid = await client.post(
            f"/api/v1/admin/review/{review_seed.suspended_question_id}/resolve",
            json={"version": 5, "action": "restore"},
        )
    assert invalid.status_code == 409
    assert invalid.json()["code"] == "QUESTION_STATE_INVALID"


@pytest.mark.asyncio
async def test_batch_reports_success_conflict_unavailable_and_audits_only_successes(
    review_seed: StoreSeed,
) -> None:
    missing = uuid4()
    async with review_api_client(review_seed) as client:
        receipt = await client.post(
            "/api/v1/admin/review/resolve",
            json={
                "action": "publish",
                "items": [
                    {"id": str(review_seed.high_question_id), "version": 1},
                    {"id": str(review_seed.low_question_id), "version": 9},
                    {"id": str(missing), "version": 1},
                ],
                "reason": "批量公共化",
            },
        )
        duplicate = await client.post(
            "/api/v1/admin/review/resolve",
            json={
                "action": "reject",
                "items": [
                    {"id": str(review_seed.low_question_id), "version": 1},
                    {"id": str(review_seed.low_question_id), "version": 1},
                ],
            },
        )
        edit = await client.post(
            "/api/v1/admin/review/resolve",
            json={
                "action": "edit_publish",
                "items": [
                    {"id": str(review_seed.low_question_id), "version": 1}
                ],
            },
        )

    assert receipt.status_code == 200
    body = receipt.json()
    assert [item["id"] for item in body["resolved"]] == [
        str(review_seed.high_question_id)
    ]
    assert body["conflicts"][0]["id"] == str(review_seed.low_question_id)
    assert body["conflicts"][0]["current_version"] == 1
    assert body["unavailable"] == [
        {"id": str(missing), "code": "QUESTION_NOT_FOUND"}
    ]
    assert duplicate.status_code == 422
    assert edit.status_code == 422
    async with review_seed.sessions() as session:
        audits = list(await session.scalars(select(AuditLogRecord)))
        assert len(audits) == 1
        assert audits[0].target_id == review_seed.high_question_id


@pytest.mark.asyncio
async def test_queue_supports_single_question_direct_lookup_for_any_status(
    review_seed: StoreSeed,
) -> None:
    async with review_seed.sessions() as session:
        store = SqlAlchemyReviewStore(session)
        active = await store.list_queue(
            query(
                filters=ReviewFilter(
                    question_id=review_seed.active_question_id
                )
            )
        )
        suspended = await store.list_queue(
            query(
                queue=ReviewQueueKind.REVISION,
                filters=ReviewFilter(
                    question_id=review_seed.suspended_question_id,
                    subject_id=review_seed.subject_id,
                    model="no-such-model",
                ),
            )
        )
        pending = await store.list_queue(
            query(
                queue=ReviewQueueKind.REVISION,
                filters=ReviewFilter(question_id=review_seed.high_question_id),
            )
        )
        missing = await store.list_queue(
            query(filters=ReviewFilter(question_id=uuid4()))
        )

    assert [item.id for item in active.items] == [
        review_seed.active_question_id
    ]
    assert active.total == 1
    assert active.counts.pending == 2
    assert active.counts.revision == 1
    assert [item.id for item in suspended.items] == [
        review_seed.suspended_question_id
    ]
    assert suspended.total == 1
    assert [item.id for item in pending.items] == [
        review_seed.high_question_id
    ]
    assert pending.total == 1
    assert missing.items == ()
    assert missing.total == 0
    assert missing.counts.pending == 2
    assert missing.counts.revision == 1


@pytest.mark.asyncio
async def test_admin_api_direct_question_lookup_validates_id(
    review_seed: StoreSeed,
) -> None:
    async with review_api_client(review_seed) as client:
        found = await client.get(
            "/api/v1/admin/review-queue",
            params={"question_id": str(review_seed.active_question_id)},
        )
        missing = await client.get(
            "/api/v1/admin/review-queue",
            params={"question_id": str(uuid4())},
        )
        malformed = await client.get(
            "/api/v1/admin/review-queue",
            params={"question_id": "not-a-uuid"},
        )

    assert found.status_code == 200, found.text
    body = found.json()
    assert body["total"] == 1
    assert [item["id"] for item in body["items"]] == [
        str(review_seed.active_question_id)
    ]
    assert body["counts"] == {"pending": 2, "revision": 1}
    assert missing.status_code == 200
    assert missing.json()["total"] == 0
    assert missing.json()["items"] == []
    assert malformed.status_code == 422
