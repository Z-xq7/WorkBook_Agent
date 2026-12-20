from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import httpx
import pytest

from app.application.generation_ports import CreateGenerationTaskCommand
from app.application.generation_stream import GenerationStreamSnapshot
from app.core.config import Settings
from app.core.security import PasswordHasher
from app.domain.generation import TaskStatus
from app.domain.knowledge import Difficulty
from app.domain.questions import QuestionType
from app.infrastructure.db import UserRecord
from app.infrastructure.generation_store import SqlAlchemyGenerationTaskStore
from app.infrastructure.generation_stream_reader import (
    SqlAlchemyGenerationStreamReader,
)
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.interfaces.http.app import create_app
from app.interfaces.http.generation import generation_event_stream

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "generation api integration password"


def migrate(test_database_url: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = test_database_url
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
class ApiScope:
    users: tuple[UUID, ...]
    subject: UUID
    points: tuple[UUID, ...]


@dataclass(frozen=True)
class GenerationApiHarness:
    client: httpx.AsyncClient
    app: object
    scope: ApiScope
    database_url: str
    first_student: dict[str, str]
    second_student: dict[str, str]


@pytest.fixture
async def generation_api(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[GenerationApiHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(update={"database_url": test_database_url})
    app = create_app(settings)
    users = tuple(uuid4() for _ in range(7))
    subject_id, chapter_id = uuid4(), uuid4()
    point_ids = (uuid4(), uuid4(), uuid4())
    password_hash = PasswordHasher().hash(PASSWORD)
    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=user_id,
                    login=f"generation-api-{index}@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                )
                for index, user_id in enumerate(users)
            ]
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
                    code=code,
                    name=f"考点 {index}",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand", "apply"],
                    sort_order=index,
                    is_active=True,
                )
                for index, (point_id, code) in enumerate(
                    zip(point_ids, ("loops.for", "loops.while", "loops.break"), strict=True)
                )
            ]
        )
        await session.commit()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        first = await sign_in(client, "generation-api-0@example.com")
        second = await sign_in(client, "generation-api-1@example.com")
        yield GenerationApiHarness(
            client=client,
            app=app,
            scope=ApiScope(users=users, subject=subject_id, points=point_ids),
            database_url=test_database_url,
            first_student=first,
            second_student=second,
        )
    await app.state.engine.dispose()


async def sign_in(client: httpx.AsyncClient, login: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def payload(harness: GenerationApiHarness, **updates: object) -> dict[str, object]:
    value: dict[str, object] = {
        "subject_id": str(harness.scope.subject),
        "knowledge_point_ids": [str(harness.scope.points[0])],
        "question_counts": {"single_choice": 2},
        "difficulty": "auto",
        "bloom_levels": [],
    }
    value.update(updates)
    return value


async def create_via_api(
    harness: GenerationApiHarness,
    *,
    key: str = "generation-request-001",
    headers: dict[str, str] | None = None,
    body: dict[str, object] | None = None,
) -> httpx.Response:
    return await harness.client.post(
        "/api/v1/generation-tasks",
        headers={
            **(headers or harness.first_student),
            **({"Idempotency-Key": key} if key else {}),
        },
        json=body or payload(harness),
    )


async def fetch_rows(database_url: str, query: str, *arguments: object):
    connection = await asyncpg.connect(
        database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        return await connection.fetch(query, *arguments)
    finally:
        await connection.close()


@pytest.mark.asyncio
async def test_create_query_cancel_and_owner_isolation(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    assert (
        await harness.client.post(
            "/api/v1/generation-tasks",
            headers={"Idempotency-Key": "generation-request-001"},
            json=payload(harness),
        )
    ).status_code == 401

    created = await create_via_api(harness)
    assert created.status_code == 202
    body = created.json()
    task_id = body["task_id"]
    exercise_id = body["exercise_id"]
    assert body["status"] == "pending"
    assert body["queued"] is False
    assert body["queue_position"] is None

    queried = await harness.client.get(
        f"/api/v1/generation-tasks/{task_id}",
        headers=harness.first_student,
    )
    assert queried.status_code == 200
    task = queried.json()
    assert task["task_id"] == task_id
    assert task["exercise_id"] == exercise_id
    assert task["status"] == "pending"
    assert task["stage"] == "retrieving"
    assert task["target"] == 2
    assert task["succeeded"] == 0
    assert task["failed"] == 0
    assert task["model"] == "deepseek-flash"
    assert "worker_id" not in task
    assert "params" not in task

    hidden = await harness.client.get(
        f"/api/v1/generation-tasks/{task_id}",
        headers=harness.second_student,
    )
    assert hidden.status_code == 404
    hidden_cancel = await harness.client.delete(
        f"/api/v1/generation-tasks/{task_id}",
        headers=harness.second_student,
    )
    assert hidden_cancel.status_code == 404

    cancelled = await harness.client.delete(
        f"/api/v1/generation-tasks/{task_id}",
        headers=harness.first_student,
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    repeated = await harness.client.delete(
        f"/api/v1/generation-tasks/{task_id}",
        headers=harness.first_student,
    )
    assert repeated.status_code == 200
    assert repeated.json()["status"] == "cancelled"

    exercise = await fetch_rows(
        harness.database_url,
        "SELECT status FROM exercises WHERE id = $1",
        UUID(exercise_id),
    )
    assert exercise[0]["status"] == "abandoned"


@pytest.mark.asyncio
async def test_idempotency_validation_conflicts_and_replay(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    missing = await create_via_api(harness, key="")
    assert missing.status_code == 400
    assert missing.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"

    invalid = await create_via_api(harness, key="short")
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "IDEMPOTENCY_KEY_INVALID"

    first = await create_via_api(harness)
    assert first.status_code == 202
    replay = await create_via_api(harness)
    assert replay.status_code == 202
    assert replay.json()["task_id"] == first.json()["task_id"]
    assert replay.json()["exercise_id"] == first.json()["exercise_id"]

    conflict = await create_via_api(
        harness,
        body=payload(harness, question_counts={"single_choice": 1}),
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    same_scope = await create_via_api(
        harness,
        key="generation-request-002",
    )
    assert same_scope.status_code == 409
    assert same_scope.json()["code"] == "GENERATION_ACTIVE_SCOPE_EXISTS"
    assert same_scope.json()["details"]["existing_task_id"] == first.json()["task_id"]
    assert same_scope.json()["details"]["existing_exercise_id"] == first.json()[
        "exercise_id"
    ]


@pytest.mark.asyncio
async def test_rejects_unsupported_types_counts_and_invalid_scope(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    unsupported_type = await create_via_api(
        harness,
        key="generation-request-type",
        body=payload(harness, question_counts={"multiple_choice": 1}),
    )
    assert unsupported_type.status_code == 422
    assert unsupported_type.json()["code"] == "GENERATION_TYPE_NOT_SUPPORTED"

    unsupported_count = await create_via_api(
        harness,
        key="generation-request-count",
        body=payload(harness, question_counts={"single_choice": 6}),
    )
    assert unsupported_count.status_code == 422
    assert unsupported_count.json()["code"] == "GENERATION_COUNT_NOT_SUPPORTED"

    invalid_scope = await create_via_api(
        harness,
        key="generation-request-scope",
        body=payload(harness, subject_id=str(uuid4())),
    )
    assert invalid_scope.status_code == 422
    assert invalid_scope.json()["code"] == "GENERATION_SCOPE_INVALID"

    invalid_bloom = await create_via_api(
        harness,
        key="generation-request-bloom",
        body=payload(harness, bloom_levels=["remember"]),
    )
    assert invalid_bloom.status_code == 422
    assert invalid_bloom.json()["code"] == "GENERATION_SCOPE_INVALID"


@pytest.mark.asyncio
async def test_completed_task_cannot_be_cancelled(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    created = await create_via_api(
        harness,
        key="generation-request-complete",
    )
    task_id = UUID(created.json()["task_id"])
    async with harness.app.state.session_factory() as session:
        store = SqlAlchemyGenerationTaskStore(session)
        claimed = await store.claim_task(
            "worker-api",
            global_limit=5,
            timeout_seconds=90,
        )
        assert claimed is not None
        await store.finish_task(
            task_id,
            "worker-api",
            status=TaskStatus.SUCCEEDED,
            result={"exercise_id": created.json()["exercise_id"]},
            error_code=None,
            error_message=None,
        )

    response = await harness.client.delete(
        f"/api/v1/generation-tasks/{task_id}",
        headers=harness.first_student,
    )
    assert response.status_code == 409
    assert response.json()["code"] == "GENERATION_TASK_NOT_CANCELLABLE"


@pytest.mark.asyncio
async def test_api_reports_queue_position_when_five_tasks_are_running(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    async with harness.app.state.session_factory() as session:
        store = SqlAlchemyGenerationTaskStore(session)
        for index, user_id in enumerate(harness.scope.users[2:]):
            await store.create_task(
                user_id=user_id,
                idempotency_key=f"generation-running-{index:03d}",
                request_hash=f"{index:064x}",
                command=CreateGenerationTaskCommand(
                    subject_id=harness.scope.subject,
                    knowledge_point_ids=(harness.scope.points[0],),
                    question_counts={QuestionType.SINGLE_CHOICE: 1},
                    difficulty=Difficulty.BASIC,
                    bloom_levels=(),
                ),
                global_limit=5,
            )
        claimed = [
            await store.claim_task(
                f"worker-queue-{index}",
                global_limit=5,
                timeout_seconds=90,
            )
            for index in range(5)
        ]
        assert all(task is not None for task in claimed)

    response = await create_via_api(
        harness,
        key="generation-request-queued",
        body=payload(harness, question_counts={"single_choice": 1}),
    )
    assert response.status_code == 202
    assert response.json()["queued"] is True
    assert response.json()["queue_position"] == 1


@pytest.mark.asyncio
async def test_stream_requires_owner_and_terminal_task_replays_and_closes(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    created = await create_via_api(
        harness,
        key="generation-stream-terminal",
        body=payload(harness, question_counts={"single_choice": 1}),
    )
    task_id = created.json()["task_id"]
    cancelled = await harness.client.delete(
        f"/api/v1/generation-tasks/{task_id}",
        headers=harness.first_student,
    )
    assert cancelled.status_code == 200

    denied = await harness.client.get(
        f"/api/v1/generation-tasks/{task_id}/stream",
        headers=harness.second_student,
    )
    assert denied.status_code == 404
    assert denied.json()["code"] == "GENERATION_TASK_NOT_FOUND"

    async with harness.client.stream(
        "GET",
        f"/api/v1/generation-tasks/{task_id}/stream",
        headers=harness.first_student,
    ) as response:
        body = (await response.aread()).decode("utf-8")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache, no-transform"
    assert response.headers["x-accel-buffering"] == "no"
    assert "event: stage_changed" in body
    assert body.count("event: task_finished") == 1
    assert '"status":"cancelled"' in body


@pytest.mark.asyncio
async def test_stream_reader_closes_each_short_session_before_returning(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    created = await create_via_api(
        harness,
        key="generation-stream-session",
        body=payload(harness, question_counts={"single_choice": 1}),
    )
    factory = TrackingSessionFactory(harness.app.state.session_factory)

    snapshot = await SqlAlchemyGenerationStreamReader(factory).read(
        UUID(created.json()["task_id"]),
        harness.scope.users[0],
    )

    assert snapshot.task_id == UUID(created.json()["task_id"])
    assert factory.active == 0
    assert factory.opened == 1


@pytest.mark.asyncio
async def test_stream_database_failure_after_start_ends_without_leaking_trace() -> None:
    snapshot = GenerationStreamSnapshot(
        task_id=uuid4(),
        exercise_id=uuid4(),
        status=TaskStatus.RUNNING,
        stage="generating",
        target=1,
        succeeded=0,
        failed=0,
        question_ids=(),
        error_code=None,
        error_message=None,
        tokens_in=0,
        tokens_out=0,
        cost_yuan=0.0,
    )
    calls = 0

    async def load() -> GenerationStreamSnapshot:
        nonlocal calls
        calls += 1
        if calls == 1:
            return snapshot
        raise RuntimeError("private-database-detail")

    chunks = [
        chunk
        async for chunk in generation_event_stream(
            load,
            poll_interval=0,
            heartbeat_interval=60,
        )
    ]

    body = "".join(chunks)
    assert "event: stage_changed" in body
    assert body.endswith(": stream unavailable\n\n")
    assert "private-database-detail" not in body
    assert "RuntimeError" not in body


class _TrackingContext:
    def __init__(self, inner: object, factory: TrackingSessionFactory) -> None:
        self._inner = inner
        self._factory = factory

    async def __aenter__(self):
        self._factory.active += 1
        return await self._inner.__aenter__()

    async def __aexit__(self, *args: object) -> object:
        try:
            return await self._inner.__aexit__(*args)
        finally:
            self._factory.active -= 1


class TrackingSessionFactory:
    def __init__(self, factory: object) -> None:
        self._factory = factory
        self.active = 0
        self.opened = 0

    def __call__(self) -> _TrackingContext:
        self.opened += 1
        return _TrackingContext(self._factory(), self)


async def seed_exercise_items(
    harness: GenerationApiHarness,
    exercise_id: UUID,
) -> tuple[UUID, UUID]:
    question_ids = (uuid4(), uuid4())
    async with harness.app.state.session_factory() as session:
        for index, question_id in enumerate(question_ids, 1):
            session.add(
                QuestionRecord(
                    id=question_id,
                    subject_id=harness.scope.subject,
                    type="single_choice",
                    stem=f"第 {index} 道题",
                    normalized_stem_hash=f"{index}" * 64,
                    options=[
                        {"key": "A", "text": "选项甲"},
                        {"key": "B", "text": "选项乙"},
                        {"key": "C", "text": "选项丙"},
                        {"key": "D", "text": "选项丁"},
                    ],
                    answer={"correct_keys": ["A"]},
                    analysis="不应提前返回的解析",
                    error_cause_hint="不应提前返回的错因",
                    difficulty="basic",
                    bloom_level="understand",
                    self_assessed_difficulty="basic",
                    payload={"disclaimer": "AI 生成，仅供练习参考"},
                    owner_id=harness.scope.users[0],
                    visibility="private",
                    source="ai",
                    source_model="deepseek-flash",
                    quality_score=Decimal("4.50"),
                    quality_detail={"total": 4.5},
                    status="auto_passed",
                    version=1,
                    is_deleted=False,
                    created_by=harness.scope.users[0],
                )
            )
        await session.flush()
        for question_id in question_ids:
            session.add(
                QuestionKnowledgePointRecord(
                    question_id=question_id,
                    knowledge_point_id=harness.scope.points[0],
                    subject_id=harness.scope.subject,
                    is_primary=True,
                )
            )
            session.add(
                QuestionKnowledgePointRecord(
                    question_id=question_id,
                    knowledge_point_id=harness.scope.points[1],
                    subject_id=harness.scope.subject,
                    is_primary=False,
                )
            )
        for index, question_id in enumerate(question_ids, 1):
            session.add(
                ExerciseItemRecord(
                    id=uuid4(),
                    exercise_id=exercise_id,
                    question_id=question_id,
                    seq=index,
                    snapshot={
                        "type": "single_choice",
                        "stem": f"第 {index} 道题",
                        "options": [
                            {"key": "A", "text": "选项甲"},
                            {"key": "B", "text": "选项乙"},
                            {"key": "C", "text": "选项丙"},
                            {"key": "D", "text": "选项丁"},
                        ],
                        "answer": {"correct_keys": ["A"]},
                        "analysis": "不应提前返回的解析",
                        "error_cause_hint": "不应提前返回的错因",
                        "difficulty": "basic",
                        "bloom_level": "understand",
                        "knowledge_point_codes": ["loops.break"],
                        "primary_knowledge_point_code": "loops.break",
                        "quality_score": 4.5,
                        "quality_detail": {"total": 4.5},
                        "source_model": "deepseek-flash",
                        "disclaimer": "AI 生成，仅供练习参考",
                    },
                )
            )
        await session.commit()
    return question_ids


@pytest.mark.asyncio
async def test_exercise_detail_returns_only_owner_visible_question_fields(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    created = await create_via_api(
        harness,
        key="exercise-detail-owner",
        body=payload(harness, question_counts={"single_choice": 2}),
    )
    exercise_id = UUID(created.json()["exercise_id"])
    question_ids = await seed_exercise_items(harness, exercise_id)

    response = await harness.client.get(
        f"/api/v1/exercises/{exercise_id}",
        headers=harness.first_student,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(exercise_id)
    assert body["subject"] == {
        "id": str(harness.scope.subject),
        "code": "python",
        "name": "Python 程序设计",
    }
    assert body["source"] == "generation"
    assert [item["seq"] for item in body["items"]] == [1, 2]
    assert [item["question_id"] for item in body["items"]] == [
        str(question_id) for question_id in question_ids
    ]
    assert body["items"][0]["stem"] == "第 1 道题"
    assert body["items"][0]["options"][0] == {"key": "A", "text": "选项甲"}
    assert body["items"][0]["primary_knowledge_point_code"] == "loops.break"


@pytest.mark.asyncio
async def test_exercise_detail_hides_answer_analysis_quality_and_model_fields(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    created = await create_via_api(
        harness,
        key="exercise-detail-whitelist",
        body=payload(harness, question_counts={"single_choice": 2}),
    )
    await seed_exercise_items(harness, UUID(created.json()["exercise_id"]))

    response = await harness.client.get(
        f"/api/v1/exercises/{created.json()['exercise_id']}",
        headers=harness.first_student,
    )

    assert response.status_code == 200
    forbidden = {
        "answer",
        "analysis",
        "error_cause_hint",
        "quality_score",
        "quality_detail",
        "source_model",
        "embedding",
        "embedding_model",
    }
    assert all(
        forbidden.isdisjoint(set(item)) for item in response.json()["items"]
    )
    assert "不应提前返回" not in response.text
    assert "deepseek-flash" not in response.text


@pytest.mark.asyncio
async def test_exercise_detail_returns_404_for_other_user_and_missing_id(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    created = await create_via_api(
        harness,
        key="exercise-detail-isolation",
        body=payload(harness, question_counts={"single_choice": 1}),
    )
    await seed_exercise_items(harness, UUID(created.json()["exercise_id"]))

    other = await harness.client.get(
        f"/api/v1/exercises/{created.json()['exercise_id']}",
        headers=harness.second_student,
    )
    missing = await harness.client.get(
        f"/api/v1/exercises/{uuid4()}",
        headers=harness.first_student,
    )

    assert other.status_code == 404
    assert other.json()["code"] == "EXERCISE_NOT_FOUND"
    assert missing.status_code == 404
    assert missing.json()["code"] == "EXERCISE_NOT_FOUND"


@pytest.mark.asyncio
async def test_draft_submit_idempotency_result_and_real_item_denominator(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    created = await create_via_api(
        harness,
        key="exercise-attempt-submit",
        body=payload(harness, question_counts={"single_choice": 2}),
    )
    exercise_id = UUID(created.json()["exercise_id"])
    await seed_exercise_items(harness, exercise_id)
    async with harness.app.state.session_factory() as session:
        exercise = await session.get(ExerciseRecord, exercise_id)
        assert exercise is not None
        exercise.status = "ongoing"
        exercise.total_count = 99
        await session.commit()

    detail = await harness.client.get(
        f"/api/v1/exercises/{exercise_id}",
        headers=harness.first_student,
    )
    assert detail.status_code == 200
    items = detail.json()["items"]
    assert detail.json()["item_count"] == 2
    first_id = items[0]["id"]
    payload_answer = {
        "keys": ["A"],
        "judge_value": None,
        "blanks": [],
        "text": None,
    }
    draft = await harness.client.post(
        f"/api/v1/exercises/{exercise_id}/draft",
        headers=harness.first_student,
        json={
            "item_id": first_id,
            "answer": payload_answer,
            "marked_for_review": True,
            "duration_ms": 1200,
        },
    )
    assert draft.status_code == 200
    refreshed = await harness.client.get(
        f"/api/v1/exercises/{exercise_id}",
        headers=harness.first_student,
    )
    assert refreshed.json()["items"][0]["marked_for_review"] is True
    assert refreshed.json()["items"][0]["draft_answer"]["keys"] == ["A"]

    submit_headers = {
        **harness.first_student,
        "Idempotency-Key": "exercise-submit-key-0001",
    }
    body = {
        "answers": [
            {
                "item_id": first_id,
                "answer": payload_answer,
                "duration_ms": 1300,
            }
        ]
    }
    submitted = await harness.client.post(
        f"/api/v1/exercises/{exercise_id}/submit",
        headers=submit_headers,
        json=body,
    )
    assert submitted.status_code == 200, submitted.text
    result = submitted.json()
    assert result["correct_count"] == 1
    assert result["total"] == 2
    assert len(result["mastery_changes"]) == 4
    assert {change["knowledge_point_id"] for change in result["mastery_changes"]} == {
        str(harness.scope.points[0]),
        str(harness.scope.points[1]),
    }

    replay = await harness.client.post(
        f"/api/v1/exercises/{exercise_id}/submit",
        headers=submit_headers,
        json=body,
    )
    assert replay.status_code == 200
    assert replay.json()["correct_count"] == 1
    changed = await harness.client.post(
        f"/api/v1/exercises/{exercise_id}/submit",
        headers=submit_headers,
        json={"answers": []},
    )
    assert changed.status_code == 409
    assert changed.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    stored = await harness.client.get(
        f"/api/v1/exercises/{exercise_id}/result",
        headers=harness.first_student,
    )
    assert stored.status_code == 200
    assert stored.json()["total"] == 2
    assert stored.json()["items"][1]["submitted_answer"]["keys"] == []

    history = await harness.client.get(
        "/api/v1/exercises?status=submitted",
        headers=harness.first_student,
    )
    assert history.status_code == 200
    assert history.json()["items"][0]["item_count"] == 2

    mastery = await harness.client.get(
        "/api/v1/mastery",
        headers=harness.first_student,
    )
    assert mastery.status_code == 200
    point = mastery.json()["subjects"][0]["knowledge_points"][0]
    understand = next(
        level for level in point["levels"] if level["bloom_level"] == "understand"
    )
    assert understand["answered_count"] == 2
    assert understand["value"] != 0.3
    point_history = await harness.client.get(
        f"/api/v1/mastery/{harness.scope.points[0]}/history",
        headers=harness.first_student,
    )
    assert point_history.status_code == 200
    assert point_history.json()["total"] == 2
    secondary = mastery.json()["subjects"][0]["knowledge_points"][1]
    secondary_level = next(
        level for level in secondary["levels"] if level["bloom_level"] == "understand"
    )
    assert secondary_level["answered_count"] == 2
    assert secondary_level["value"] != 0.3

    wrong = await harness.client.get(
        "/api/v1/wrong-questions",
        headers=harness.first_student,
    )
    assert wrong.status_code == 200
    assert wrong.json()["total"] == 1
    wrong_item = wrong.json()["items"][0]
    assert wrong_item["wrong_count"] == 1
    assert wrong_item["question_available"] is True
    today = await harness.client.get(
        "/api/v1/review/today",
        headers=harness.first_student,
    )
    assert today.status_code == 200
    assert today.json()["items"] == []
