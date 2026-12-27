from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import httpx
import pytest
from sqlalchemy import delete, select, update

from app.application.generation_ports import CreateGenerationTaskCommand
from app.application.generation_stream import GenerationStreamSnapshot
from app.core.config import Settings
from app.core.security import PasswordHasher
from app.domain.generation import TaskStatus
from app.domain.knowledge import Difficulty
from app.domain.questions import QuestionType
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.db import UserRecord
from app.infrastructure.generation_models import GenerationTaskRecord
from app.infrastructure.generation_store import SqlAlchemyGenerationTaskStore
from app.infrastructure.generation_stream_reader import (
    SqlAlchemyGenerationStreamReader,
)
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.mastery_models import MasteryHistoryRecord, MasteryRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.wrong_review_models import ReviewPlanRecord, WrongQuestionRecord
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
        "question_counts": {"single_choice": 5},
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
    assert task["target"] == 5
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
        body=payload(harness, question_counts={"single_choice": 5, "judge": 1}),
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
    for index, counts in enumerate(
        (
            {"essay": 5},
            {"unknown_type": 5},
            {"single_choice": 5, "essay": 1},
        )
    ):
        unsupported_type = await create_via_api(
            harness,
            key=f"generation-request-type-{index}",
            body=payload(harness, question_counts=counts),
        )
        assert unsupported_type.status_code == 422
        assert unsupported_type.json()["code"] == "GENERATION_TYPE_NOT_SUPPORTED"
        assert (
            unsupported_type.json()["message"]
            == "当前只支持单选、多选、判断、填空、代码填空、简答、代码编写七种题型"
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
            {"single_choice": 21, "judge": 0},
        )
    ):
        unsupported_count = await create_via_api(
            harness,
            key=f"generation-request-count-{index}",
            body=payload(harness, question_counts=counts),
        )
        assert unsupported_count.status_code == 422, counts
        assert (
            unsupported_count.json()["code"] == "GENERATION_COUNT_NOT_SUPPORTED"
        )
        assert (
            unsupported_count.json()["message"]
            == "每种题型数量必须在 1 到 20 之间，且总题量必须在 5 到 20 之间"
        )

    for index, body in enumerate(
        (
            payload(harness, question_counts={}),
            {
                key: value
                for key, value in payload(harness).items()
                if key != "question_counts"
            },
            payload(harness, question_counts={"single_choice": "5"}),
            payload(harness, question_counts={"single_choice": 3.5}),
            payload(harness, question_counts={"single_choice": True, "judge": 4}),
        )
    ):
        structural = await create_via_api(
            harness,
            key=f"generation-request-structure-{index}",
            body=body,
        )
        assert structural.status_code == 422, body
        assert structural.json()["code"] == "VALIDATION_ERROR"

    accepted = await create_via_api(
        harness,
        key="generation-request-mixed",
        body=payload(
            harness,
            question_counts={
                "single_choice": 5,
                "multiple_choice": 3,
                "judge": 2,
                "fill_blank": 3,
                "code_fill": 2,
            },
        ),
    )
    assert accepted.status_code == 202, accepted.text
    async with harness.app.state.session_factory() as session:
        task = await session.get(
            GenerationTaskRecord, UUID(accepted.json()["task_id"])
        )
        exercise = await session.get(
            ExerciseRecord, UUID(accepted.json()["exercise_id"])
        )
        assert task is not None and exercise is not None
        assert task.params["question_counts"] == {
            "single_choice": 5,
            "multiple_choice": 3,
            "judge": 2,
            "fill_blank": 3,
            "code_fill": 2,
        }
        assert exercise.params_snapshot["question_counts"] == task.params[
            "question_counts"
        ]
        assert task.progress["target"] == 15
        assert exercise.total_count == 15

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
async def test_accepts_lower_and_upper_bound_question_totals(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    cases = (
        ("generation-request-lower", harness.first_student, 5),
        ("generation-request-upper", harness.second_student, 20),
    )
    for key, headers, total in cases:
        response = await create_via_api(
            harness,
            key=key,
            headers=headers,
            body=payload(harness, question_counts={"single_choice": total}),
        )
        assert response.status_code == 202, response.text
        async with harness.app.state.session_factory() as session:
            task = await session.get(
                GenerationTaskRecord, UUID(response.json()["task_id"])
            )
            exercise = await session.get(
                ExerciseRecord, UUID(response.json()["exercise_id"])
            )
            assert task is not None and exercise is not None
            assert task.params["question_counts"] == {"single_choice": total}
            assert task.progress["target"] == total
            assert exercise.total_count == total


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
                    question_counts={QuestionType.SINGLE_CHOICE.value: 5},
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
        body=payload(harness, question_counts={"single_choice": 5}),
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
        body=payload(harness, question_counts={"single_choice": 5}),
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
        body=payload(harness, question_counts={"single_choice": 5}),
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


def submitted_answer(
    *,
    keys: list[str] | None = None,
    judge_value: bool | None = None,
    blanks: list[str] | None = None,
) -> dict[str, object]:
    return {
        "keys": keys or [],
        "judge_value": judge_value,
        "blanks": blanks or [],
        "text": None,
    }


def finish_body(
    *,
    keys: list[str] | None = None,
    judge_value: bool | None = None,
    blanks: list[str] | None = None,
) -> dict[str, object]:
    return {
        "answer": submitted_answer(
            keys=keys,
            judge_value=judge_value,
            blanks=blanks,
        ),
        "duration_ms": 1200,
    }


async def create_wrong_for_review(
    harness: GenerationApiHarness,
    *,
    create_key: str,
    submit_key: str,
) -> tuple[UUID, UUID, UUID, UUID]:
    created = await create_via_api(
        harness,
        key=create_key,
        body=payload(harness, question_counts={"single_choice": 5}),
    )
    assert created.status_code == 202, created.text
    exercise_id = UUID(created.json()["exercise_id"])
    question_ids = await seed_exercise_items(harness, exercise_id)
    async with harness.app.state.session_factory() as session:
        exercise = await session.get(ExerciseRecord, exercise_id)
        assert exercise is not None
        exercise.status = "ongoing"
        exercise.total_count = 2
        await session.commit()
    detail = await harness.client.get(
        f"/api/v1/exercises/{exercise_id}",
        headers=harness.first_student,
    )
    assert detail.status_code == 200
    items = detail.json()["items"]
    submitted = await harness.client.post(
        f"/api/v1/exercises/{exercise_id}/submit",
        headers={**harness.first_student, "Idempotency-Key": submit_key},
        json={
            "answers": [
                {
                    "item_id": items[1]["id"],
                    "answer": submitted_answer(keys=["A"]),
                    "duration_ms": 800,
                }
            ]
        },
    )
    assert submitted.status_code == 200, submitted.text
    wrong = await harness.client.get(
        "/api/v1/wrong-questions",
        headers=harness.first_student,
    )
    assert wrong.status_code == 200
    assert wrong.json()["total"] == 1
    wrong_item = wrong.json()["items"][0]
    async with harness.app.state.session_factory() as session:
        plan = await session.scalar(
            select(ReviewPlanRecord).where(
                ReviewPlanRecord.wrong_question_id == UUID(wrong_item["id"]),
                ReviewPlanRecord.status == "pending",
            )
        )
        assert plan is not None
        plan_id = plan.id
    return exercise_id, UUID(wrong_item["id"]), plan_id, question_ids[0]


async def make_plan_due_today(harness: GenerationApiHarness, plan_id: UUID) -> None:
    from app.core.beijing_time import beijing_today

    async with harness.app.state.session_factory() as session:
        plan = await session.get(ReviewPlanRecord, plan_id)
        assert plan is not None
        plan.due_date = beijing_today()
        await session.commit()


async def finish_active_generation_tasks(harness: GenerationApiHarness) -> None:
    async with harness.app.state.session_factory() as session:
        await session.execute(
            update(GenerationTaskRecord)
            .where(
                GenerationTaskRecord.user_id == harness.scope.users[0],
                GenerationTaskRecord.status.in_(["pending", "running"]),
            )
            .values(status="cancelled")
        )
        await session.commit()


async def create_variant(
    harness: GenerationApiHarness,
    wrong_id: UUID,
    *,
    key: str | None,
    body: dict[str, object] | None = None,
) -> httpx.Response:
    headers = dict(harness.first_student)
    if key is not None:
        headers["Idempotency-Key"] = key
    return await harness.client.post(
        f"/api/v1/wrong-questions/{wrong_id}/variants",
        headers=headers,
        json=body if body is not None else {},
    )


@pytest.mark.asyncio
async def test_exercise_detail_returns_only_owner_visible_question_fields(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    created = await create_via_api(
        harness,
        key="exercise-detail-owner",
        body=payload(harness, question_counts={"single_choice": 5}),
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
        body=payload(harness, question_counts={"single_choice": 5}),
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
        body=payload(harness, question_counts={"single_choice": 5}),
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
        body=payload(harness, question_counts={"single_choice": 5}),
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
    assert point["chapter_name"]
    assert isinstance(point["chapter_sort_order"], int)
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


@pytest.mark.asyncio
async def test_wrong_favorite_remove_and_repeated_wrong_review_are_durable(
    generation_api: GenerationApiHarness,
) -> None:
    from sqlalchemy import select

    from app.core.beijing_time import beijing_today
    from app.infrastructure.wrong_review_models import ReviewPlanRecord

    harness = generation_api
    created = await create_via_api(
        harness,
        key="exercise-wrong-review-flow",
        body=payload(harness, question_counts={"single_choice": 5}),
    )
    exercise_id = UUID(created.json()["exercise_id"])
    await seed_exercise_items(harness, exercise_id)
    async with harness.app.state.session_factory() as session:
        exercise = await session.get(ExerciseRecord, exercise_id)
        assert exercise is not None
        exercise.status = "ongoing"
        await session.commit()
    submitted = await harness.client.post(
        f"/api/v1/exercises/{exercise_id}/submit",
        headers={
            **harness.first_student,
            "Idempotency-Key": "exercise-wrong-review-flow-submit",
        },
        json={"answers": []},
    )
    assert submitted.status_code == 200
    wrong = await harness.client.get(
        "/api/v1/wrong-questions",
        headers=harness.first_student,
    )
    wrong_id = wrong.json()["items"][0]["id"]
    favorited = await harness.client.put(
        f"/api/v1/wrong-questions/{wrong_id}/favorite",
        headers=harness.first_student,
        json={"favorite": True},
    )
    assert favorited.status_code == 200
    assert (
        await harness.client.get(
            "/api/v1/wrong-questions?favorite=true",
            headers=harness.first_student,
        )
    ).json()["total"] == 1
    async with harness.app.state.session_factory() as session:
        plans = list(
            await session.scalars(
                select(ReviewPlanRecord).where(
                    ReviewPlanRecord.wrong_question_id == UUID(wrong_id)
                )
            )
        )
        assert len(plans) == 1
        plans[0].due_date = beijing_today()
        plan_id = plans[0].id
        await session.commit()
    headers = {
        **harness.first_student,
        "Idempotency-Key": "review-finish-key-0001",
    }
    body = {
        "answer": {"keys": [], "judge_value": None, "blanks": [], "text": None},
        "duration_ms": 1000,
    }
    first = await harness.client.post(
        f"/api/v1/review/{plan_id}/finish",
        headers=headers,
        json=body,
    )
    assert first.status_code == 200, first.text
    replay = await harness.client.post(
        f"/api/v1/review/{plan_id}/finish",
        headers=headers,
        json=body,
    )
    assert replay.status_code == 200
    assert replay.json() == first.json()
    after = await harness.client.get(
        "/api/v1/wrong-questions",
        headers=harness.first_student,
    )
    assert after.json()["items"][0]["wrong_count"] == 2
    removed = await harness.client.put(
        f"/api/v1/wrong-questions/{wrong_id}/remove",
        headers=harness.first_student,
    )
    assert removed.status_code == 200
    assert (
        await harness.client.get(
            "/api/v1/wrong-questions?status=removed",
            headers=harness.first_student,
        )
    ).json()["total"] == 1


@pytest.mark.asyncio
async def test_review_finish_progresses_mastery_replays_and_rejects_finished_plan(
    generation_api: GenerationApiHarness,
) -> None:
    from app.core.beijing_time import beijing_today

    harness = generation_api
    _, wrong_id, plan_id, _ = await create_wrong_for_review(
        harness,
        create_key="review-progress-create-001",
        submit_key="review-progress-submit-001",
    )
    await make_plan_due_today(harness, plan_id)

    today_response = await harness.client.get(
        "/api/v1/review/today",
        headers=harness.first_student,
    )
    assert today_response.status_code == 200
    review_items = today_response.json()["items"]
    assert len(review_items) == 1
    review_item = review_items[0]
    assert review_item["plan_id"] == str(plan_id)
    assert review_item["type"] == "single_choice"
    assert review_item["blank_count"] == 1
    assert review_item["options"][0] == {"key": "A", "text": "选项甲"}
    assert {
        "answer",
        "attribution",
        "correct_answer",
        "analysis",
        "error_cause_hint",
    }.isdisjoint(review_item)

    first_headers = {
        **harness.first_student,
        "Idempotency-Key": "review-progress-first-key-001",
    }
    first = await harness.client.post(
        f"/api/v1/review/{plan_id}/finish",
        headers=first_headers,
        json=finish_body(keys=["A"]),
    )
    assert first.status_code == 200, first.text
    first_body = first.json()
    today = beijing_today()
    assert first_body["is_correct"] is True
    assert first_body["score"] == 1.0
    assert first_body["wrong_status"] == "active"
    assert first_body["next_due_date"] == (
        today + timedelta(days=3)
    ).isoformat()
    assert first_body["next_plan_id"] is not None
    assert first_body["attribution"]["version"] == 1
    assert first_body["attribution"]["thresholds"] == {
        "intervention": 0.6,
        "attribution": 0.4,
    }
    assert first_body["attribution"]["conclusion"] in {
        "self_weak",
        "prerequisite_weak",
        "insufficient_data",
        "not_triggered",
    }
    changes = first_body["mastery_changes"]
    assert len(changes) == 2
    assert {change["knowledge_point_id"] for change in changes} == {
        str(harness.scope.points[0]),
        str(harness.scope.points[1]),
    }
    for change in changes:
        assert change["knowledge_point_code"]
        assert change["knowledge_point_name"]
        assert change["bloom_level"] == "understand"
        assert round(change["after_value"], 3) == change["after_value"]
        assert round(change["window_rate"], 3) == change["window_rate"]

    replay = await harness.client.post(
        f"/api/v1/review/{plan_id}/finish",
        headers=first_headers,
        json=finish_body(keys=["A"]),
    )
    assert replay.status_code == 200
    assert replay.json() == first_body
    unavailable = await harness.client.post(
        f"/api/v1/review/{plan_id}/finish",
        headers={
            **harness.first_student,
            "Idempotency-Key": "review-progress-other-key-001",
        },
        json=finish_body(keys=["A"]),
    )
    assert unavailable.status_code == 409
    assert unavailable.json()["code"] == "REVIEW_PLAN_NOT_AVAILABLE"

    async with harness.app.state.session_factory() as session:
        answers = list(
            await session.scalars(
                select(AnswerRecord).where(
                    AnswerRecord.user_id == harness.scope.users[0],
                    AnswerRecord.is_review.is_(True),
                )
            )
        )
        assert len(answers) == 1
        assert answers[0].attribution == first_body["attribution"]
        plans = list(
            await session.scalars(
                select(ReviewPlanRecord).where(
                    ReviewPlanRecord.wrong_question_id == wrong_id
                )
            )
        )
        assert sorted(plan.status for plan in plans) == ["completed", "pending"]
        next_plan = next(plan for plan in plans if plan.status == "pending")
        assert next_plan.round == 2
        assert next_plan.due_date == today + timedelta(days=3)

    await make_plan_due_today(harness, next_plan.id)
    second = await harness.client.post(
        f"/api/v1/review/{next_plan.id}/finish",
        headers={
            **harness.first_student,
            "Idempotency-Key": "review-progress-second-key-001",
        },
        json=finish_body(keys=["A"]),
    )
    assert second.status_code == 200, second.text
    assert second.json()["wrong_status"] == "mastered"
    assert second.json()["next_due_date"] is None
    assert second.json()["next_plan_id"] is None
    async with harness.app.state.session_factory() as session:
        pending = list(
            await session.scalars(
                select(ReviewPlanRecord).where(
                    ReviewPlanRecord.wrong_question_id == wrong_id,
                    ReviewPlanRecord.status == "pending",
                )
            )
        )
        assert pending == []
    assert (
        await harness.client.get(
            "/api/v1/wrong-questions?status=mastered",
            headers=harness.first_student,
        )
    ).json()["total"] == 1


@pytest.mark.asyncio
async def test_review_wrong_and_repeated_formal_wrong_create_new_round_one_plans(
    generation_api: GenerationApiHarness,
) -> None:
    from app.core.beijing_time import beijing_today

    harness = generation_api
    exercise_id, wrong_id, plan_id, _ = await create_wrong_for_review(
        harness,
        create_key="repeat-wrong-create-001",
        submit_key="repeat-wrong-submit-001",
    )
    await make_plan_due_today(harness, plan_id)
    review_wrong = await harness.client.post(
        f"/api/v1/review/{plan_id}/finish",
        headers={
            **harness.first_student,
            "Idempotency-Key": "repeat-wrong-review-key-001",
        },
        json=finish_body(keys=["B"]),
    )
    assert review_wrong.status_code == 200, review_wrong.text
    assert review_wrong.json()["wrong_status"] == "active"
    assert review_wrong.json()["next_due_date"] == (
        beijing_today() + timedelta(days=1)
    ).isoformat()
    after_review_wrong = await harness.client.get(
        "/api/v1/wrong-questions",
        headers=harness.first_student,
    )
    assert after_review_wrong.json()["items"][0]["last_submitted_answer"]["keys"] == [
        "B"
    ]

    repeat_exercise_id, repeat_item_id = uuid4(), uuid4()
    async with harness.app.state.session_factory() as session:
        original = await session.get(ExerciseRecord, exercise_id)
        item = await session.scalar(
            select(ExerciseItemRecord)
            .where(ExerciseItemRecord.exercise_id == exercise_id)
            .order_by(ExerciseItemRecord.seq)
        )
        assert original is not None and item is not None
        session.add(
            ExerciseRecord(
                id=repeat_exercise_id,
                user_id=original.user_id,
                subject_id=original.subject_id,
                source="generation",
                params_snapshot={},
                status="ongoing",
                total_count=1,
                kp_scope_hash=None,
                offline_mode=False,
            )
        )
        await session.flush()
        session.add(
            ExerciseItemRecord(
                id=repeat_item_id,
                exercise_id=repeat_exercise_id,
                question_id=item.question_id,
                snapshot=dict(item.snapshot),
                seq=1,
            )
        )
        await session.commit()

    repeated = await harness.client.post(
        f"/api/v1/exercises/{repeat_exercise_id}/submit",
        headers={
            **harness.first_student,
            "Idempotency-Key": "repeat-formal-wrong-submit-001",
        },
        json={
            "answers": [
                {
                    "item_id": str(repeat_item_id),
                    "answer": submitted_answer(),
                    "duration_ms": 500,
                }
            ]
        },
    )
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["correct_count"] == 0
    wrong = await harness.client.get(
        "/api/v1/wrong-questions",
        headers=harness.first_student,
    )
    assert wrong.json()["items"][0]["wrong_count"] == 3

    async with harness.app.state.session_factory() as session:
        plans = list(
            await session.scalars(
                select(ReviewPlanRecord).where(
                    ReviewPlanRecord.wrong_question_id == wrong_id
                )
            )
        )
        assert sorted(plan.status for plan in plans) == [
            "cancelled",
            "completed",
            "pending",
        ]
        pending = next(plan for plan in plans if plan.status == "pending")
        assert pending.round == 1
        assert pending.due_date == beijing_today() + timedelta(days=1)
        round_one = [plan for plan in plans if plan.round == 1]
        assert len(round_one) == 3


@pytest.mark.asyncio
async def test_wrong_list_filters_patch_pagination_and_owner_isolation(
    generation_api: GenerationApiHarness,
) -> None:
    from datetime import UTC, datetime

    from app.infrastructure.question_models import QuestionKnowledgePointRecord

    harness = generation_api
    first_exercise_id, _, first_plan_id, _ = await create_wrong_for_review(
        harness,
        create_key="wrong-filter-create-001",
        submit_key="wrong-filter-submit-001",
    )
    exercise_id, second_item_id = uuid4(), uuid4()
    async with harness.app.state.session_factory() as session:
        original = await session.get(ExerciseRecord, first_exercise_id)
        original_item = await session.scalar(
            select(ExerciseItemRecord)
            .where(
                ExerciseItemRecord.exercise_id == first_exercise_id,
                ExerciseItemRecord.seq == 2,
            )
        )
        assert original is not None and original_item is not None
        session.add(
            ExerciseRecord(
                id=exercise_id,
                user_id=original.user_id,
                subject_id=original.subject_id,
                source="generation",
                params_snapshot={},
                status="ongoing",
                total_count=1,
                kp_scope_hash=None,
                offline_mode=False,
            )
        )
        await session.flush()
        session.add(
            ExerciseItemRecord(
                id=second_item_id,
                exercise_id=exercise_id,
                question_id=original_item.question_id,
                snapshot=dict(original_item.snapshot),
                seq=1,
            )
        )
        await session.commit()
    submitted = await harness.client.post(
        f"/api/v1/exercises/{exercise_id}/submit",
        headers={
            **harness.first_student,
            "Idempotency-Key": "wrong-filter-submit-002",
        },
        json={"answers": []},
    )
    assert submitted.status_code == 200, submitted.text
    listed = await harness.client.get(
        "/api/v1/wrong-questions",
        headers=harness.first_student,
    )
    assert listed.json()["total"] == 2

    async with harness.app.state.session_factory() as session:
        wrongs = list(
            await session.scalars(
                select(WrongQuestionRecord).where(
                    WrongQuestionRecord.user_id == harness.scope.users[0]
                )
            )
        )
        by_stem: dict[str, WrongQuestionRecord] = {}
        for wrong in wrongs:
            item = await session.get(ExerciseItemRecord, wrong.last_exercise_item_id)
            assert item is not None
            by_stem[str(item.snapshot["stem"])] = wrong
        first = by_stem["第 1 道题"]
        second = by_stem["第 2 道题"]
        first.last_wrong_at = datetime(2026, 12, 14, 15, 30, tzinfo=UTC)
        second.last_wrong_at = datetime(2026, 12, 15, 16, 30, tzinfo=UTC)
        first_id, second_id = first.id, second.id
        await session.commit()

    page_one = await harness.client.get(
        "/api/v1/wrong-questions?page=1&size=1",
        headers=harness.first_student,
    )
    page_two = await harness.client.get(
        "/api/v1/wrong-questions?page=2&size=1",
        headers=harness.first_student,
    )
    assert page_one.json()["total"] == 2
    assert page_one.json()["items"][0]["id"] != page_two.json()["items"][0]["id"]

    favorited = await harness.client.put(
        f"/api/v1/wrong-questions/{first_id}/favorite",
        headers=harness.first_student,
        json={"favorite": True},
    )
    assert favorited.status_code == 200
    patched = await harness.client.patch(
        f"/api/v1/wrong-questions/{first_id}",
        headers=harness.first_student,
        json={"error_cause": "calculation"},
    )
    assert patched.status_code == 200
    assert patched.json()["error_cause"] == "calculation"
    invalid_patch = await harness.client.patch(
        f"/api/v1/wrong-questions/{first_id}",
        headers=harness.first_student,
        json={"error_cause": "unknown"},
    )
    assert invalid_patch.status_code == 422
    common_search = await harness.client.get(
        "/api/v1/wrong-questions",
        headers=harness.first_student,
        params={"search": "道题"},
    )
    assert common_search.status_code == 200
    assert common_search.json()["total"] == 2

    async with harness.app.state.session_factory() as session:
        second = await session.get(WrongQuestionRecord, second_id)
        assert second is not None
        await session.execute(
            delete(QuestionKnowledgePointRecord).where(
                QuestionKnowledgePointRecord.question_id == second.question_id,
                QuestionKnowledgePointRecord.knowledge_point_id == harness.scope.points[1],
            )
        )
        await session.commit()
    by_point = await harness.client.get(
        f"/api/v1/wrong-questions?knowledge_point_id={harness.scope.points[1]}",
        headers=harness.first_student,
    )
    point_ids = {item["id"] for item in by_point.json()["items"]}
    assert str(first_id) in point_ids
    assert str(second_id) not in point_ids
    async with harness.app.state.session_factory() as session:
        second = await session.get(WrongQuestionRecord, second_id)
        assert second is not None
        second.status = "mastered"
        await session.commit()

    active = await harness.client.get(
        "/api/v1/wrong-questions",
        headers=harness.first_student,
    )
    assert active.json()["total"] == 1
    assert active.json()["items"][0]["last_submitted_answer"]["keys"] == []
    assert active.json()["items"][0]["correct_answer"] == {"correct_keys": ["A"]}
    mastered = await harness.client.get(
        "/api/v1/wrong-questions?status=mastered",
        headers=harness.first_student,
    )
    assert mastered.json()["total"] == 1
    assert mastered.json()["items"][0]["id"] == str(second_id)
    by_cause = await harness.client.get(
        "/api/v1/wrong-questions?error_cause=calculation",
        headers=harness.first_student,
    )
    assert [item["id"] for item in by_cause.json()["items"]] == [str(first_id)]
    favorites = await harness.client.get(
        "/api/v1/wrong-questions?favorite=true",
        headers=harness.first_student,
    )
    assert [item["id"] for item in favorites.json()["items"]] == [str(first_id)]
    searched = await harness.client.get(
        "/api/v1/wrong-questions",
        headers=harness.first_student,
        params={"status": "mastered", "search": "第 2 道题"},
    )
    assert [item["id"] for item in searched.json()["items"]] == [str(second_id)]
    by_date = await harness.client.get(
        "/api/v1/wrong-questions?status=mastered&from=2026-12-16&to=2026-12-16",
        headers=harness.first_student,
    )
    assert [item["id"] for item in by_date.json()["items"]] == [str(second_id)]

    for method, suffix, payload_value in (
        ("PUT", f"/wrong-questions/{first_id}/favorite", {"favorite": False}),
        ("PUT", f"/wrong-questions/{first_id}/remove", None),
        ("PATCH", f"/wrong-questions/{first_id}", {"error_cause": "review"}),
    ):
        request_arguments: dict[str, object] = {"headers": harness.second_student}
        if payload_value is not None:
            request_arguments["json"] = payload_value
        denied = await harness.client.request(
            method,
            f"/api/v1{suffix}",
            **request_arguments,
        )
        assert denied.status_code == 404
    foreign_finish = await harness.client.post(
        f"/api/v1/review/{first_plan_id}/finish",
        headers={
            **harness.second_student,
            "Idempotency-Key": "wrong-filter-foreign-key-001",
        },
        json=finish_body(keys=["A"]),
    )
    assert foreign_finish.status_code == 404
    assert foreign_finish.json()["code"] == "REVIEW_PLAN_NOT_FOUND"
    assert (
        await harness.client.get(
            "/api/v1/wrong-questions",
            headers=harness.second_student,
        )
    ).json()["total"] == 0


@pytest.mark.asyncio
async def test_concurrent_same_key_review_and_first_wrong_insert_write_once(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    first_exercise_id, _, plan_id, first_question_id = await create_wrong_for_review(
        harness,
        create_key="concurrency-review-create-001",
        submit_key="concurrency-review-submit-001",
    )
    await make_plan_due_today(harness, plan_id)
    headers = {
        **harness.first_student,
        "Idempotency-Key": "concurrency-review-finish-001",
    }
    responses = await asyncio.gather(
        harness.client.post(
            f"/api/v1/review/{plan_id}/finish",
            headers=headers,
            json=finish_body(keys=["A"]),
        ),
        harness.client.post(
            f"/api/v1/review/{plan_id}/finish",
            headers=headers,
            json=finish_body(keys=["A"]),
        ),
    )
    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()
    async with harness.app.state.session_factory() as session:
        answers = list(
            await session.scalars(
                select(AnswerRecord).where(
                    AnswerRecord.user_id == harness.scope.users[0],
                    AnswerRecord.is_review.is_(True),
                )
            )
        )
        assert len(answers) == 1

    second_exercise_id, third_exercise_id = uuid4(), uuid4()
    second_item_id, third_item_id = uuid4(), uuid4()
    async with harness.app.state.session_factory() as session:
        original = await session.get(ExerciseRecord, first_exercise_id)
        item = await session.scalar(
            select(ExerciseItemRecord)
            .where(
                ExerciseItemRecord.exercise_id == first_exercise_id,
                ExerciseItemRecord.question_id == first_question_id,
            )
        )
        assert original is not None and item is not None
        snapshot = dict(item.snapshot)
        for exercise_id, item_id in (
            (second_exercise_id, second_item_id),
            (third_exercise_id, third_item_id),
        ):
            session.add(
                ExerciseRecord(
                    id=exercise_id,
                    user_id=original.user_id,
                    subject_id=original.subject_id,
                    source="generation",
                    params_snapshot={},
                    status="ongoing",
                    total_count=1,
                    kp_scope_hash=None,
                    offline_mode=False,
                )
            )
            await session.flush()
            session.add(
                ExerciseItemRecord(
                    id=item_id,
                    exercise_id=exercise_id,
                    question_id=first_question_id,
                    snapshot=snapshot,
                    seq=1,
                )
            )
        await session.commit()

    formal = await asyncio.gather(
        harness.client.post(
            f"/api/v1/exercises/{second_exercise_id}/submit",
            headers={
                **harness.first_student,
                "Idempotency-Key": "concurrency-formal-submit-a01",
            },
            json={"answers": []},
        ),
        harness.client.post(
            f"/api/v1/exercises/{third_exercise_id}/submit",
            headers={
                **harness.first_student,
                "Idempotency-Key": "concurrency-formal-submit-b01",
            },
            json={"answers": []},
        ),
    )
    assert [response.status_code for response in formal] == [200, 200], [
        response.text for response in formal
    ]
    async with harness.app.state.session_factory() as session:
        wrong = await session.scalar(
            select(WrongQuestionRecord).where(
                WrongQuestionRecord.user_id == harness.scope.users[0],
                WrongQuestionRecord.question_id == first_question_id,
            )
        )
        assert wrong is not None
        assert wrong.wrong_count == 3
        plans = list(
            await session.scalars(
                select(ReviewPlanRecord).where(
                    ReviewPlanRecord.wrong_question_id == wrong.id
                )
            )
        )
        assert sorted(plan.status for plan in plans) == [
            "cancelled",
            "cancelled",
            "completed",
            "pending",
        ]


@pytest.mark.asyncio
async def test_review_finish_waits_for_wrong_lock_before_locking_plan(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    _, wrong_id, plan_id, _ = await create_wrong_for_review(
        harness,
        create_key="lock-order-review-create-001",
        submit_key="lock-order-review-submit-001",
    )
    await make_plan_due_today(harness, plan_id)
    async with harness.app.state.session_factory() as blocker:
        wrong = await blocker.scalar(
            select(WrongQuestionRecord)
            .where(WrongQuestionRecord.id == wrong_id)
            .with_for_update()
        )
        assert wrong is not None
        finish_task = asyncio.create_task(
            harness.client.post(
                f"/api/v1/review/{plan_id}/finish",
                headers={
                    **harness.first_student,
                    "Idempotency-Key": "lock-order-review-finish-001",
                },
                json=finish_body(keys=["A"]),
            )
        )
        await asyncio.sleep(0.15)
        await blocker.execute(
            update(ReviewPlanRecord)
            .where(ReviewPlanRecord.id == plan_id)
            .values(status="cancelled")
        )
        await blocker.commit()
        response = await finish_task
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "REVIEW_PLAN_NOT_AVAILABLE"


@pytest.mark.asyncio
async def test_suspend_cancels_review_and_restore_rebuilds_one_pending_plan(
    generation_api: GenerationApiHarness,
) -> None:
    from app.core.beijing_time import beijing_today

    harness = generation_api
    _, wrong_id, plan_id, question_id = await create_wrong_for_review(
        harness,
        create_key="suspend-restore-create-001",
        submit_key="suspend-restore-submit-001",
    )
    async with harness.app.state.session_factory() as session:
        admin = await session.get(UserRecord, harness.scope.users[6])
        assert admin is not None
        admin.role = "admin"
        await session.commit()
    admin_headers = await sign_in(
        harness.client,
        "generation-api-6@example.com",
    )
    suspended = await harness.client.post(
        f"/api/v1/admin/questions/{question_id}/suspend",
        headers=admin_headers,
        json={"version": 1, "reason": "验证待办恢复"},
    )
    assert suspended.status_code == 200, suspended.text
    assert suspended.json()["version"] == 2
    listed = await harness.client.get(
        "/api/v1/wrong-questions",
        headers=harness.first_student,
    )
    assert listed.json()["items"][0]["question_available"] is False
    assert (
        await harness.client.get(
            "/api/v1/review/today",
            headers=harness.first_student,
        )
    ).json()["items"] == []
    unavailable = await harness.client.post(
        f"/api/v1/review/{plan_id}/finish",
        headers={
            **harness.first_student,
            "Idempotency-Key": "suspend-restore-finish-001",
        },
        json=finish_body(keys=["A"]),
    )
    assert unavailable.status_code == 409
    assert unavailable.json()["code"] == "REVIEW_PLAN_NOT_AVAILABLE"
    async with harness.app.state.session_factory() as session:
        plans = list(
            await session.scalars(
                select(ReviewPlanRecord).where(
                    ReviewPlanRecord.wrong_question_id == wrong_id
                )
            )
        )
        assert [plan.status for plan in plans] == ["cancelled"]

    restored = await harness.client.post(
        f"/api/v1/admin/review/{question_id}/resolve",
        headers=admin_headers,
        json={"version": 2, "action": "restore"},
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["version"] == 3
    async with harness.app.state.session_factory() as session:
        pending = list(
            await session.scalars(
                select(ReviewPlanRecord).where(
                    ReviewPlanRecord.wrong_question_id == wrong_id,
                    ReviewPlanRecord.status == "pending",
                )
            )
        )
        assert len(pending) == 1
        assert pending[0].round == 1
        assert pending[0].due_date == beijing_today() + timedelta(days=1)

    suspended_again = await harness.client.post(
        f"/api/v1/admin/questions/{question_id}/suspend",
        headers=admin_headers,
        json={"version": 3, "reason": "二次复核"},
    )
    assert suspended_again.status_code == 200
    patch = {
        "stem": "恢复并修订后的题目",
        "options": [
            {"key": "A", "text": "选项甲"},
            {"key": "B", "text": "选项乙"},
            {"key": "C", "text": "选项丙"},
            {"key": "D", "text": "选项丁"},
        ],
        "answer": {"correct_keys": ["A"]},
        "analysis": "修订后的解析",
        "error_cause_hint": "",
        "difficulty": "basic",
        "bloom_level": "understand",
        "self_assessed_difficulty": "basic",
    }
    edited_restore = await harness.client.post(
        f"/api/v1/admin/review/{question_id}/resolve",
        headers=admin_headers,
        json={
            "version": 4,
            "action": "edit_restore",
            "patch": patch,
        },
    )
    assert edited_restore.status_code == 200, edited_restore.text
    assert edited_restore.json()["version"] == 5
    async with harness.app.state.session_factory() as session:
        pending = list(
            await session.scalars(
                select(ReviewPlanRecord).where(
                    ReviewPlanRecord.wrong_question_id == wrong_id,
                    ReviewPlanRecord.status == "pending",
                )
            )
        )
        assert len(pending) == 1


@pytest.mark.asyncio
async def test_variant_task_creation_persists_cause_and_replays_idempotently(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    _, wrong_id, _, question_id = await create_wrong_for_review(
        harness,
        create_key="variant-create-source-001",
        submit_key="variant-create-source-submit",
    )
    await finish_active_generation_tasks(harness)
    patched = await harness.client.patch(
        f"/api/v1/wrong-questions/{wrong_id}",
        headers=harness.first_student,
        json={"error_cause": "method"},
    )
    assert patched.status_code == 200

    first = await create_variant(
        harness,
        wrong_id,
        key="variant-create-key-0001",
        body={"error_cause": "concept", "count": 3},
    )
    assert first.status_code == 202, first.text
    created = first.json()
    assert created["status"] == "pending"
    assert created["queued"] is False
    assert created["queue_position"] is None

    async with harness.app.state.session_factory() as session:
        task = await session.get(GenerationTaskRecord, UUID(created["task_id"]))
        exercise = await session.get(ExerciseRecord, UUID(created["exercise_id"]))
        wrong = await session.get(WrongQuestionRecord, wrong_id)
        assert task is not None and exercise is not None and wrong is not None
        assert task.task_type == "variant"
        assert task.task_group == "generation"
        assert task.params["variant_context"] == {
            "wrong_id": str(wrong_id),
            "parent_question_id": str(question_id),
            "error_cause": "concept",
            "strategy": "context_change",
            "default_count": 3,
            "effective_count": 3,
        }
        assert task.params["question_counts"] == {"single_choice": 3}
        assert task.params["parent_question_snapshot"]["stem"] == "第 1 道题"
        assert exercise.source == "variant"
        assert exercise.kp_scope_hash is None
        assert exercise.total_count == 3
        assert exercise.params_snapshot["wrong_id"] == str(wrong_id)
        assert wrong.error_cause == "concept"

    replay = await create_variant(
        harness,
        wrong_id,
        key="variant-create-key-0001",
        body={"error_cause": "concept", "count": 3},
    )
    assert replay.status_code == 202
    assert replay.json() == created
    conflict = await create_variant(
        harness,
        wrong_id,
        key="variant-create-key-0001",
        body={"error_cause": "concept", "count": 2},
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"
    active = await create_variant(
        harness,
        wrong_id,
        key="variant-create-key-0002",
        body={"error_cause": "concept", "count": 3},
    )
    assert active.status_code == 409
    assert active.json()["code"] == "GENERATION_ACTIVE_SCOPE_EXISTS"
    assert active.json()["details"]["existing_task_id"] == created["task_id"]
    assert active.json()["details"]["existing_exercise_id"] == created["exercise_id"]
    async with harness.app.state.session_factory() as session:
        tasks = list(
            await session.scalars(
                select(GenerationTaskRecord).where(
                    GenerationTaskRecord.user_id == harness.scope.users[0],
                    GenerationTaskRecord.status.in_(["pending", "running"]),
                )
            )
        )
        assert len(tasks) == 1


@pytest.mark.asyncio
async def test_variant_and_normal_generation_share_task_group_across_scopes(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    _, wrong_id, _, _ = await create_wrong_for_review(
        harness,
        create_key="variant-task-group-001",
        submit_key="variant-task-group-submit",
    )
    await finish_active_generation_tasks(harness)
    normal = await create_via_api(
        harness,
        key="variant-task-group-normal-1",
        body=payload(
            harness,
            knowledge_point_ids=[str(harness.scope.points[1])],
        ),
    )
    assert normal.status_code == 202
    blocked_variant = await create_variant(
        harness,
        wrong_id,
        key="variant-task-group-key-001",
        body={"error_cause": "concept"},
    )
    assert blocked_variant.status_code == 409
    assert blocked_variant.json()["details"]["existing_task_id"] == normal.json()[
        "task_id"
    ]

    await finish_active_generation_tasks(harness)
    variant = await create_variant(
        harness,
        wrong_id,
        key="variant-task-group-key-002",
        body={"error_cause": "method"},
    )
    assert variant.status_code == 202
    assert variant.json()["status"] == "pending"
    blocked_normal = await create_via_api(
        harness,
        key="variant-task-group-normal-2",
        body=payload(
            harness,
            knowledge_point_ids=[str(harness.scope.points[1])],
        ),
    )
    assert blocked_normal.status_code == 409
    assert blocked_normal.json()["code"] == "GENERATION_ACTIVE_SCOPE_EXISTS"
    assert blocked_normal.json()["details"]["existing_task_id"] == variant.json()[
        "task_id"
    ]


@pytest.mark.asyncio
async def test_variant_creation_validates_key_cause_type_and_atomic_cause_write(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    _, wrong_id, _, question_id = await create_wrong_for_review(
        harness,
        create_key="variant-validation-create",
        submit_key="variant-validation-submit",
    )
    await finish_active_generation_tasks(harness)

    missing_key = await create_variant(
        harness,
        wrong_id,
        key=None,
        body={"error_cause": "concept"},
    )
    assert missing_key.status_code == 400
    assert missing_key.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"
    invalid_key = await create_variant(
        harness,
        wrong_id,
        key="short",
        body={"error_cause": "concept"},
    )
    assert invalid_key.status_code == 400
    assert invalid_key.json()["code"] == "IDEMPOTENCY_KEY_INVALID"
    missing_cause = await create_variant(
        harness,
        wrong_id,
        key="variant-validation-key-01",
    )
    assert missing_cause.status_code == 422
    assert missing_cause.json()["code"] == "VARIANT_CAUSE_REQUIRED"

    async with harness.app.state.session_factory() as session:
        question = await session.get(QuestionRecord, question_id)
        assert question is not None
        question.status = "suspended"
        await session.commit()
    unavailable = await create_variant(
        harness,
        wrong_id,
        key="variant-validation-key-02",
        body={"error_cause": "concept"},
    )
    assert unavailable.status_code == 409
    assert unavailable.json()["code"] == "VARIANT_SOURCE_UNAVAILABLE"
    async with harness.app.state.session_factory() as session:
        wrong = await session.get(WrongQuestionRecord, wrong_id)
        question = await session.get(QuestionRecord, question_id)
        assert wrong is not None and question is not None
        assert wrong.error_cause is None
        question.status = "auto_passed"
        assert question.type == "single_choice"
        item = await session.scalar(
            select(ExerciseItemRecord).where(
                ExerciseItemRecord.id == wrong.last_exercise_item_id
            )
        )
        assert item is not None
        snapshot = dict(item.snapshot)
        snapshot["type"] = "short_answer"
        item.snapshot = snapshot
        await session.commit()
    unsupported = await create_variant(
        harness,
        wrong_id,
        key="variant-validation-key-03",
        body={"error_cause": "concept"},
    )
    assert unsupported.status_code == 422
    assert unsupported.json()["code"] == "VARIANT_SOURCE_TYPE_UNSUPPORTED"
    async with harness.app.state.session_factory() as session:
        tasks = list(
            await session.scalars(
                select(GenerationTaskRecord).where(
                    GenerationTaskRecord.user_id == harness.scope.users[0],
                    GenerationTaskRecord.status.in_(["pending", "running"]),
                )
            )
        )
        assert tasks == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "is_deleted"),
    [("discarded", False), ("suspended", False), ("active", True)],
)
async def test_variant_source_must_be_available_and_writable_owner(
    generation_api: GenerationApiHarness,
    status: str,
    is_deleted: bool,
) -> None:
    harness = generation_api
    _, wrong_id, _, question_id = await create_wrong_for_review(
        harness,
        create_key=f"variant-source-{status}-create",
        submit_key=f"variant-source-{status}-submit",
    )
    await finish_active_generation_tasks(harness)
    async with harness.app.state.session_factory() as session:
        question = await session.get(QuestionRecord, question_id)
        assert question is not None
        question.status = status
        question.is_deleted = is_deleted
        await session.commit()

    response = await create_variant(
        harness,
        wrong_id,
        key=f"variant-source-{status}-key01",
        body={"error_cause": "review"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "VARIANT_SOURCE_UNAVAILABLE"
    other_user = await harness.client.post(
        f"/api/v1/wrong-questions/{wrong_id}/variants",
        headers={
            **harness.second_student,
            "Idempotency-Key": f"variant-source-{status}-key02",
        },
        json={"error_cause": "review"},
    )
    assert other_user.status_code == 404


@pytest.mark.asyncio
async def test_concurrent_variant_creation_with_same_key_replays_one_task(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    _, wrong_id, _, _ = await create_wrong_for_review(
        harness,
        create_key="variant-concurrency-create",
        submit_key="variant-concurrency-submit",
    )
    await finish_active_generation_tasks(harness)
    responses = await asyncio.gather(
        create_variant(
            harness,
            wrong_id,
            key="variant-concurrency-key-01",
            body={"error_cause": "calculation", "count": 3},
        ),
        create_variant(
            harness,
            wrong_id,
            key="variant-concurrency-key-01",
            body={"error_cause": "calculation", "count": 3},
        ),
    )
    assert [response.status_code for response in responses] == [202, 202]
    assert responses[0].json() == responses[1].json()
    async with harness.app.state.session_factory() as session:
        tasks = list(
            await session.scalars(
                select(GenerationTaskRecord).where(
                    GenerationTaskRecord.user_id == harness.scope.users[0],
                    GenerationTaskRecord.status.in_(["pending", "running"]),
                )
            )
        )
        wrong = await session.get(WrongQuestionRecord, wrong_id)
        assert len(tasks) == 1
        assert wrong is not None and wrong.error_cause == "calculation"


@pytest.mark.asyncio
async def test_formal_result_and_wrong_list_return_persisted_attribution(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    exercise_id, wrong_id, _, _ = await create_wrong_for_review(
        harness,
        create_key="attribution-result-create",
        submit_key="attribution-result-submit",
    )

    result = await harness.client.get(
        f"/api/v1/exercises/{exercise_id}/result",
        headers=harness.first_student,
    )
    assert result.status_code == 200
    assert len(result.json()["items"]) == 2
    for item in result.json()["items"]:
        attribution = item["attribution"]
        assert attribution["version"] == 1
        assert attribution["thresholds"] == {
            "intervention": 0.6,
            "attribution": 0.4,
        }
        assert attribution["evidence"][0]["role"] == "current"

    wrong = await harness.client.get(
        "/api/v1/wrong-questions",
        headers=harness.first_student,
    )
    assert wrong.status_code == 200
    wrong_attribution = wrong.json()["items"][0]["attribution"]
    assert wrong_attribution is not None
    async with harness.app.state.session_factory() as session:
        record = await session.scalar(
            select(AnswerRecord)
            .join(
                WrongQuestionRecord,
                WrongQuestionRecord.last_answer_record_id == AnswerRecord.id,
            )
            .where(WrongQuestionRecord.id == wrong_id)
        )
        assert record is not None
        assert record.attribution == wrong_attribution


@pytest.mark.asyncio
async def test_historical_wrong_diagnosis_is_owner_only_locked_and_state_preserving(
    generation_api: GenerationApiHarness,
) -> None:
    harness = generation_api
    _, wrong_id, _, question_id = await create_wrong_for_review(
        harness,
        create_key="attribution-diagnose-create",
        submit_key="attribution-diagnose-submit",
    )
    async with harness.app.state.session_factory() as session:
        wrong = await session.get(WrongQuestionRecord, wrong_id)
        assert wrong is not None
        answer = await session.get(AnswerRecord, wrong.last_answer_record_id)
        assert answer is not None
        answer.attribution = None
        await session.commit()
        before_wrong = (
            wrong.status,
            wrong.error_cause,
            wrong.interval_round,
            wrong.consecutive_correct,
        )
        before_masteries = [
            (item.id, item.value, item.version)
            for item in await session.scalars(
                select(MasteryRecord).where(
                    MasteryRecord.user_id == harness.scope.users[0]
                )
            )
        ]
        before_histories = list(
            await session.scalars(
                select(MasteryHistoryRecord.id).where(
                    MasteryHistoryRecord.user_id == harness.scope.users[0]
                )
            )
        )

    denied = await harness.client.post(
        f"/api/v1/wrong-questions/{wrong_id}/diagnose",
        headers=harness.second_student,
    )
    assert denied.status_code == 404

    diagnosed = await harness.client.post(
        f"/api/v1/wrong-questions/{wrong_id}/diagnose",
        headers=harness.first_student,
    )
    assert diagnosed.status_code == 200, diagnosed.text
    first_body = diagnosed.json()
    assert first_body["version"] == 1
    assert first_body["current_kp_id"] == str(harness.scope.points[0])
    assert first_body["bloom_level"] == "understand"
    assert first_body["thresholds"] == {
        "intervention": 0.6,
        "attribution": 0.4,
    }

    repeated = await harness.client.post(
        f"/api/v1/wrong-questions/{wrong_id}/diagnose",
        headers=harness.first_student,
    )
    assert repeated.status_code == 200
    repeated_original = repeated.json()
    repeated_body = dict(repeated_original)
    first_body.pop("computed_at")
    repeated_body.pop("computed_at")
    assert repeated_body == first_body

    async with harness.app.state.session_factory() as session:
        wrong = await session.get(WrongQuestionRecord, wrong_id)
        assert wrong is not None
        answer = await session.get(AnswerRecord, wrong.last_answer_record_id)
        assert answer is not None
        assert answer.attribution == repeated_original
        assert (
            wrong.status,
            wrong.error_cause,
            wrong.interval_round,
            wrong.consecutive_correct,
        ) == before_wrong
        after_masteries = [
            (item.id, item.value, item.version)
            for item in await session.scalars(
                select(MasteryRecord).where(
                    MasteryRecord.user_id == harness.scope.users[0]
                )
            )
        ]
        after_histories = list(
            await session.scalars(
                select(MasteryHistoryRecord.id).where(
                    MasteryHistoryRecord.user_id == harness.scope.users[0]
                )
            )
        )
        assert after_masteries == before_masteries
        assert after_histories == before_histories
        await session.execute(
            delete(QuestionKnowledgePointRecord).where(
                QuestionKnowledgePointRecord.question_id == question_id
            )
        )
        await session.commit()

    missing_primary = await harness.client.post(
        f"/api/v1/wrong-questions/{wrong_id}/diagnose",
        headers=harness.first_student,
    )
    assert missing_primary.status_code == 200
    assert missing_primary.json()["conclusion"] == "insufficient_data"
