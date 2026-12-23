from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import pytest

from app.application.generation_ports import (
    CreateGenerationTaskCommand,
    GenerationActiveScopeExists,
    GenerationCountNotSupported,
    GenerationJobLost,
    GenerationScopeInvalid,
    GenerationTaskNotFound,
    GenerationTypeNotSupported,
    IdempotencyKeyConflict,
    ModelUsage,
)
from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.domain.generation import TaskStatus
from app.domain.questions import QuestionType
from app.infrastructure.db import UserRecord
from app.infrastructure.generation_models import GenerationTaskRecord
from app.infrastructure.generation_store import SqlAlchemyGenerationTaskStore
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)

BACKEND = Path(__file__).resolve().parents[2]


def migrate(test_database_url: str, *arguments: str) -> None:
    arguments = arguments or ("upgrade", "head")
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


@dataclass(frozen=True)
class GenerationIds:
    users: tuple[UUID, ...]
    subject: UUID
    chapter: UUID
    points: tuple[UUID, ...]


@dataclass(frozen=True)
class GenerationHarness:
    sessions: object
    ids: GenerationIds
    database_url: str


@pytest.fixture
async def generation_harness(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[GenerationHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(update={"database_url": test_database_url})
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    users = tuple(uuid4() for _ in range(7))
    subject_id, chapter_id = uuid4(), uuid4()
    point_ids = (uuid4(), uuid4(), uuid4())
    async with sessions() as session:
        session.add_all(
            [
                UserRecord(
                    id=user_id,
                    login=f"generation-{index}@example.com",
                    password_hash="not-used-in-this-test",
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
                    zip(
                        point_ids,
                        ("loops.for", "loops.while", "loops.break"),
                        strict=True,
                    )
                )
            ]
        )
        await session.commit()
    try:
        yield GenerationHarness(
            sessions=sessions,
            ids=GenerationIds(
                users=users,
                subject=subject_id,
                chapter=chapter_id,
                points=point_ids,
            ),
            database_url=test_database_url,
        )
    finally:
        await engine.dispose()


def command(
    harness: GenerationHarness,
    *,
    point_ids: tuple[UUID, ...] | None = None,
    count: int = 5,
) -> CreateGenerationTaskCommand:
    return CreateGenerationTaskCommand(
        subject_id=harness.ids.subject,
        knowledge_point_ids=point_ids or (harness.ids.points[0],),
        question_counts={QuestionType.SINGLE_CHOICE.value: count},
        difficulty=None,
        bloom_levels=(),
        model="deepseek-flash",
    )


async def fetch_rows(database_url: str, query: str, *arguments: object):
    connection = await asyncpg.connect(
        database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        return await connection.fetch(query, *arguments)
    finally:
        await connection.close()


async def create_task(
    harness: GenerationHarness,
    *,
    user_id: UUID | None = None,
    key: str = "generation-request-001",
    request_hash: str = "a" * 64,
    point_ids: tuple[UUID, ...] | None = None,
    global_limit: int = 5,
):
    async with harness.sessions() as session:
        return await SqlAlchemyGenerationTaskStore(session).create_task(
            user_id=user_id or harness.ids.users[0],
            idempotency_key=key,
            request_hash=request_hash,
            command=command(harness, point_ids=point_ids),
            global_limit=global_limit,
        )


@pytest.mark.asyncio
async def test_migration_creates_generation_schema_indexes_and_round_trips(
    generation_harness: GenerationHarness,
) -> None:
    harness = generation_harness
    rows = await fetch_rows(
        harness.database_url,
        "SELECT tablename FROM pg_tables WHERE schemaname='public'",
    )
    tables = {row["tablename"] for row in rows}
    assert {
        "questions",
        "question_kp",
        "exercises",
        "exercise_items",
        "generation_tasks",
        "task_steps",
        "model_usages",
        "idempotency_records",
    } <= tables

    indexes = {
        row["indexname"]
        for row in await fetch_rows(
            harness.database_url,
            "SELECT indexname FROM pg_indexes WHERE schemaname='public'",
        )
    }
    assert {
        "uq_generation_tasks_active_user_group",
        "uq_exercise_active_scope",
        "uq_question_kp_primary",
        "uq_idempotency_operation_key",
        "ix_questions_embedding_hnsw",
    } <= indexes

    connection = await asyncpg.connect(
        harness.database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        assert (
            await connection.fetchval(
                "SELECT extversion FROM pg_extension WHERE extname='vector'"
            )
            == "1.0.0"
        )
    finally:
        await connection.close()

    migrate(harness.database_url, "downgrade", "0004_knowledge_base_rag")
    migrate(harness.database_url, "upgrade", "head")


@pytest.mark.asyncio
async def test_create_task_creates_exercise_task_and_idempotency_together(
    generation_harness: GenerationHarness,
) -> None:
    harness = generation_harness
    created = await create_task(harness)

    assert created.task_id
    assert created.exercise_id
    assert created.status is TaskStatus.PENDING
    assert created.queued is False
    assert created.queue_position is None

    exercises = await fetch_rows(
        harness.database_url,
        "SELECT id, source, status, total_count, kp_scope_hash, params_snapshot "
        "FROM exercises WHERE id = $1",
        created.exercise_id,
    )
    assert len(exercises) == 1
    exercise = exercises[0]
    assert exercise["source"] == "generation"
    assert exercise["status"] == "preparing"
    assert exercise["total_count"] == 5
    expected_hash = hashlib.sha256(
        ",".join(sorted(str(value) for value in (harness.ids.points[0],))).encode()
    ).hexdigest()
    assert exercise["kp_scope_hash"] == expected_hash

    tasks = await fetch_rows(
        harness.database_url,
        "SELECT id, task_type, task_group, status, params, progress, model "
        "FROM generation_tasks WHERE id = $1",
        created.task_id,
    )
    task = tasks[0]
    assert task["task_type"] == "generate"
    assert task["task_group"] == "generation"
    assert task["status"] == "pending"
    assert task["model"] == "deepseek-flash"
    task_params = (
        json.loads(task["params"]) if isinstance(task["params"], str) else task["params"]
    )
    task_progress = (
        json.loads(task["progress"])
        if isinstance(task["progress"], str)
        else task["progress"]
    )
    assert task_params["exercise_id"] == str(created.exercise_id)
    assert task_progress == {
        "stage": "retrieving",
        "target": 5,
        "succeeded": 0,
        "failed": 0,
        "details": [],
    }
    records = await fetch_rows(
        harness.database_url,
        "SELECT operation, request_hash, resource_id FROM idempotency_records",
    )
    assert len(records) == 1
    assert records[0]["operation"] == "generation.create"
    assert records[0]["request_hash"] == "a" * 64
    assert records[0]["resource_id"] == created.task_id


@pytest.mark.asyncio
async def test_idempotency_replays_conflicts_and_reuses_after_expiry(
    generation_harness: GenerationHarness,
) -> None:
    harness = generation_harness
    first = await create_task(harness)
    replay = await create_task(harness)
    assert replay.task_id == first.task_id
    assert replay.exercise_id == first.exercise_id

    with pytest.raises(IdempotencyKeyConflict):
        await create_task(harness, request_hash="b" * 64)

    async with harness.sessions() as session:
        store = SqlAlchemyGenerationTaskStore(session)
        await store.cancel_task(first.task_id, harness.ids.users[0])
    connection = await asyncpg.connect(
        harness.database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    )
    try:
        await connection.execute(
            "UPDATE idempotency_records SET expires_at = now() - interval '1 minute'"
        )
    finally:
        await connection.close()

    reused = await create_task(
        harness,
        request_hash="c" * 64,
        point_ids=(harness.ids.points[1],),
    )
    assert reused.task_id != first.task_id
    records = await fetch_rows(
        harness.database_url,
        "SELECT resource_id, request_hash FROM idempotency_records",
    )
    assert len(records) == 1
    assert records[0]["resource_id"] == reused.task_id
    assert records[0]["request_hash"] == "c" * 64


@pytest.mark.asyncio
async def test_same_user_and_sorted_point_scope_cannot_start_another_task(
    generation_harness: GenerationHarness,
) -> None:
    harness = generation_harness
    first = await create_task(
        harness,
        point_ids=(harness.ids.points[0], harness.ids.points[1]),
    )

    with pytest.raises(GenerationActiveScopeExists) as raised:
        await create_task(
            harness,
            key="generation-request-002",
            point_ids=(harness.ids.points[1], harness.ids.points[0]),
        )
    assert raised.value.existing_exercise_id == first.exercise_id
    assert raised.value.existing_task_id == first.task_id


@pytest.mark.asyncio
async def test_create_task_rejects_unsupported_type_count_scope_and_model(
    generation_harness: GenerationHarness,
) -> None:
    harness = generation_harness
    base = command(harness)
    async with harness.sessions() as session:
        store = SqlAlchemyGenerationTaskStore(session)
        for index, counts in enumerate(
            (
                {QuestionType.SHORT_ANSWER.value: 5},
                {"unknown_type": 5},
                {QuestionType.SINGLE_CHOICE.value: 5, "short_answer": 1},
            )
        ):
            with pytest.raises(GenerationTypeNotSupported):
                await store.create_task(
                    user_id=harness.ids.users[0],
                    idempotency_key=f"generation-request-type-{index}",
                    request_hash="a" * 64,
                    command=CreateGenerationTaskCommand(
                        subject_id=base.subject_id,
                        knowledge_point_ids=base.knowledge_point_ids,
                        question_counts=counts,
                        difficulty=None,
                        bloom_levels=(),
                        model="deepseek-flash",
                    ),
                    global_limit=5,
                )
        for index, counts in enumerate(
            (
                {"single_choice": 4},
                {"single_choice": 21},
                {"single_choice": 0, "judge": 5},
                {"single_choice": -1, "judge": 6},
                {"single_choice": 1, "judge": 0, "code_fill": 4},
                {"single_choice": 5, "judge": 16},
                {"single_choice": 20, "fill_blank": 1},
                {"single_choice": True, "judge": 4},
            )
        ):
            with pytest.raises(GenerationCountNotSupported):
                await store.create_task(
                    user_id=harness.ids.users[0],
                    idempotency_key=f"generation-request-count-{index}",
                    request_hash="b" * 64,
                    command=CreateGenerationTaskCommand(
                        subject_id=base.subject_id,
                        knowledge_point_ids=base.knowledge_point_ids,
                        question_counts=counts,
                        difficulty=None,
                        bloom_levels=(),
                        model="deepseek-flash",
                    ),
                    global_limit=5,
                )
        with pytest.raises(GenerationScopeInvalid):
            await store.create_task(
                user_id=harness.ids.users[0],
                idempotency_key="generation-request-scope",
                request_hash="c" * 64,
                command=CreateGenerationTaskCommand(
                    subject_id=uuid4(),
                    knowledge_point_ids=(uuid4(),),
                    question_counts={"single_choice": 5},
                    difficulty=None,
                    bloom_levels=(),
                    model="deepseek-flash",
                ),
                global_limit=5,
            )
        with pytest.raises(GenerationScopeInvalid):
            await store.create_task(
                user_id=harness.ids.users[0],
                idempotency_key="generation-request-model",
                request_hash="d" * 64,
                command=CreateGenerationTaskCommand(
                    subject_id=base.subject_id,
                    knowledge_point_ids=base.knowledge_point_ids,
                    question_counts={"single_choice": 5},
                    difficulty=None,
                    bloom_levels=(),
                    model="another-model",
                ),
                global_limit=5,
            )
    async with harness.sessions() as session:
        created = await SqlAlchemyGenerationTaskStore(session).create_task(
            user_id=harness.ids.users[0],
            idempotency_key="generation-request-mixed",
            request_hash="e" * 64,
            command=CreateGenerationTaskCommand(
                subject_id=base.subject_id,
                knowledge_point_ids=base.knowledge_point_ids,
                question_counts={
                    "fill_blank": 2,
                    "single_choice": 5,
                    "judge": 3,
                    "code_fill": 2,
                    "multiple_choice": 3,
                },
                difficulty=None,
                bloom_levels=(),
                model="deepseek-flash",
            ),
            global_limit=5,
        )
        task = await session.get(GenerationTaskRecord, created.task_id)
        assert task is not None
        assert task.params["question_counts"] == {
            "single_choice": 5,
            "multiple_choice": 3,
            "judge": 3,
            "fill_blank": 2,
            "code_fill": 2,
        }
        assert task.progress["target"] == 15
        assert task.progress["succeeded"] == 0

    async with harness.sessions() as session:
        upper = await SqlAlchemyGenerationTaskStore(session).create_task(
            user_id=harness.ids.users[1],
            idempotency_key="generation-request-upper-bound",
            request_hash="f" * 64,
            command=CreateGenerationTaskCommand(
                subject_id=base.subject_id,
                knowledge_point_ids=base.knowledge_point_ids,
                question_counts={"single_choice": 20},
                difficulty=None,
                bloom_levels=(),
                model="deepseek-flash",
            ),
            global_limit=5,
        )
        upper_task = await session.get(GenerationTaskRecord, upper.task_id)
        assert upper_task is not None
        assert upper_task.params["question_counts"] == {"single_choice": 20}
        assert upper_task.progress["target"] == 20


@pytest.mark.asyncio
async def test_claim_is_unique_global_limit_is_enforced_and_ownership_checks_hold(
    generation_harness: GenerationHarness,
) -> None:
    harness = generation_harness
    created = []
    for index, user_id in enumerate(harness.ids.users[:6]):
        created.append(
            await create_task(
                harness,
                user_id=user_id,
                key=f"generation-request-{index:03d}",
            )
        )

    async def claim(worker_id: str):
        async with harness.sessions() as session:
            return await SqlAlchemyGenerationTaskStore(session).claim_task(
                worker_id,
                global_limit=5,
                timeout_seconds=90,
            )

    claimed = await asyncio.gather(
        *(claim(f"worker-{index}") for index in range(6))
    )
    live = [task for task in claimed if task is not None]
    assert len(live) == 5
    assert len({task.id for task in live}) == 5
    assert live[0].status is TaskStatus.RUNNING

    async with harness.sessions() as session:
        store = SqlAlchemyGenerationTaskStore(session)
        with pytest.raises(GenerationJobLost):
            await store.heartbeat(live[0].id, "wrong-worker", {"stage": "generating"})
        with pytest.raises(GenerationTaskNotFound):
            await store.get_task_for_user(live[0].id, harness.ids.users[6])


@pytest.mark.asyncio
async def test_create_task_reports_queue_positions_when_global_limit_is_full(
    generation_harness: GenerationHarness,
) -> None:
    harness = generation_harness
    for index in range(5):
        await create_task(
            harness,
            user_id=harness.ids.users[index],
            key=f"generation-running-{index}",
        )
    async with harness.sessions() as session:
        store = SqlAlchemyGenerationTaskStore(session)
        for index in range(5):
            assert (
                await store.claim_task(
                    f"worker-{index}",
                    global_limit=5,
                    timeout_seconds=90,
                )
                is not None
            )

    queued_first = await create_task(
        harness,
        user_id=harness.ids.users[5],
        key="generation-queued-first",
    )
    queued_second = await create_task(
        harness,
        user_id=harness.ids.users[6],
        key="generation-queued-second",
    )
    assert queued_first.queued is True
    assert queued_first.queue_position == 1
    assert queued_second.queued is True
    assert queued_second.queue_position == 2


@pytest.mark.asyncio
async def test_heartbeat_cancel_and_expiry_preserve_progress_semantics(
    generation_harness: GenerationHarness,
) -> None:
    harness = generation_harness
    first = await create_task(harness)
    second = await create_task(
        harness,
        user_id=harness.ids.users[1],
        key="generation-request-002",
    )

    async with harness.sessions() as session:
        store = SqlAlchemyGenerationTaskStore(session)
        claimed_first = await store.claim_task(
            "worker-a",
            global_limit=5,
            timeout_seconds=90,
        )
        claimed_second = await store.claim_task(
            "worker-b",
            global_limit=5,
            timeout_seconds=90,
        )
        assert claimed_first and claimed_second
        await store.heartbeat(
            claimed_first.id,
            "worker-a",
            {"stage": "generating"},
        )
        merged = await store.get_task_for_user(first.task_id, harness.ids.users[0])
        assert merged.progress["target"] == 5
        assert merged.progress["stage"] == "generating"
        cancelled = await store.cancel_task(first.task_id, harness.ids.users[0])
        assert cancelled.status is TaskStatus.CANCELLED
        with pytest.raises(GenerationJobLost):
            await store.heartbeat(claimed_first.id, "worker-a", {"stage": "persisting"})

        await store.heartbeat(
            claimed_second.id,
            "worker-b",
            {"stage": "generating", "target": 5, "succeeded": 1, "failed": 0},
        )
        future = datetime.now(UTC) + timedelta(minutes=5)
        assert await store.expire_stale_tasks(future) == 1

    second_task = await fetch_rows(
        harness.database_url,
        "SELECT status FROM generation_tasks WHERE id = $1",
        second.task_id,
    )
    assert second_task[0]["status"] == "partially_succeeded"
    exercises = await fetch_rows(
        harness.database_url,
        "SELECT id, status, total_count FROM exercises WHERE id = ANY($1::uuid[])",
        [first.exercise_id, second.exercise_id],
    )
    by_id = {row["id"]: row for row in exercises}
    assert by_id[first.exercise_id]["status"] == "abandoned"
    assert by_id[second.exercise_id]["status"] == "ongoing"
    assert by_id[second.exercise_id]["total_count"] == 1


@pytest.mark.asyncio
async def test_record_usage_persists_failed_and_successful_calls_and_aggregates_task(
    generation_harness: GenerationHarness,
) -> None:
    harness = generation_harness
    created = await create_task(harness)
    async with harness.sessions() as session:
        store = SqlAlchemyGenerationTaskStore(session)
        await store.record_usage(
            ModelUsage(
                user_id=harness.ids.users[0],
                task_id=created.task_id,
                feature="generate",
                model="deepseek-flash",
                input_tokens=30,
                output_tokens=12,
                cached_input_tokens=5,
                estimated=False,
                cost_yuan=0.001,
                latency_ms=200,
                status="success",
                error_code=None,
            )
        )
        await store.record_usage(
            ModelUsage(
                user_id=harness.ids.users[0],
                task_id=created.task_id,
                feature="selfcheck",
                model="deepseek-flash",
                input_tokens=10,
                output_tokens=0,
                cached_input_tokens=0,
                estimated=True,
                cost_yuan=0.0,
                latency_ms=500,
                status="failed",
                error_code="LLM_TEMPORARY_FAILURE",
            )
        )

    usages = await fetch_rows(
        harness.database_url,
        "SELECT status, input_tokens, estimated FROM model_usages "
        "WHERE task_id = $1 ORDER BY created_at",
        created.task_id,
    )
    assert [(row["status"], row["input_tokens"], row["estimated"]) for row in usages] == [
        ("success", 30, False),
        ("failed", 10, True),
    ]
    task_rows = await fetch_rows(
        harness.database_url,
        "SELECT tokens_in, tokens_out, cached_tokens_in, cost_yuan "
        "FROM generation_tasks WHERE id = $1",
        created.task_id,
    )
    assert task_rows[0]["tokens_in"] == 40
    assert task_rows[0]["tokens_out"] == 12
    assert task_rows[0]["cached_tokens_in"] == 5
    assert float(task_rows[0]["cost_yuan"]) == pytest.approx(0.001)


@pytest.mark.asyncio
async def test_finish_task_writes_terminal_fields_for_current_worker(
    generation_harness: GenerationHarness,
) -> None:
    harness = generation_harness
    created = await create_task(harness)
    async with harness.sessions() as session:
        store = SqlAlchemyGenerationTaskStore(session)
        claimed = await store.claim_task(
            "worker-finish",
            global_limit=5,
            timeout_seconds=90,
        )
        assert claimed is not None
        await store.finish_task(
            claimed.id,
            "worker-finish",
            status=TaskStatus.SUCCEEDED,
            result={"exercise_id": str(created.exercise_id), "question_ids": []},
            error_code=None,
            error_message=None,
        )
        finished = await store.get_task_for_user(created.task_id, harness.ids.users[0])
        assert finished.status is TaskStatus.SUCCEEDED
        assert finished.result == {
            "exercise_id": str(created.exercise_id),
            "question_ids": [],
        }
        assert finished.finished_at is not None
