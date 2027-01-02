from __future__ import annotations

import asyncio
import hashlib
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
from sqlalchemy import func, select, update

from app.application.generation_ports import (
    CreateGenerationTaskCommand,
)
from app.application.generation_worker import run_generation_worker
from app.application.knowledge_base_ports import (
    DocumentStatus,
    MediaType,
    NewDocument,
)
from app.application.llm_ports import (
    LlmMessage,
    LlmPermanentError,
    LlmResult,
)
from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.domain.generation import TaskStatus
from app.domain.knowledge import Difficulty
from app.domain.questions import QuestionType
from app.infrastructure.db import UserRecord
from app.infrastructure.deterministic_embeddings import DeterministicEmbeddingProvider
from app.infrastructure.deterministic_llm import DeterministicLlmProvider
from app.infrastructure.document_storage import LocalDocumentStorage
from app.infrastructure.generation_models import (
    GenerationTaskRecord,
    ModelUsageRecord,
)
from app.infrastructure.generation_store import SqlAlchemyGenerationTaskStore
from app.infrastructure.knowledge_base_store import SqlAlchemyDocumentStore
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.model_crypto import encrypt_api_key
from app.infrastructure.model_settings_models import (
    UserModelAssignmentRecord,
    UserModelRecord,
)
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionRecord,
)
from app.worker import run_worker

BACKEND = Path(__file__).resolve().parents[2]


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
class WorkerHarness:
    sessions: object
    settings: Settings
    user_id: UUID
    subject_id: UUID
    chapter_id: UUID
    point_id: UUID
    storage_root: Path


@pytest.fixture
async def worker_harness(
    empty_test_database: None,
    test_database_url: str,
    tmp_path: Path,
) -> AsyncIterator[WorkerHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={
            "database_url": test_database_url,
            "storage_root": tmp_path / "storage",
            "embedding_provider": "deterministic_fake",
            "embedding_model": "fake-embedding",
            "embedding_dimension": 1024,
            "llm_provider": "deterministic_fake",
            "llm_model": "deepseek-flash",
            "llm_question_timeout_seconds": 5.0,
            "llm_task_timeout_seconds": 20.0,
        }
    )
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    user_id, subject_id, chapter_id, point_id = uuid4(), uuid4(), uuid4(), uuid4()
    async with sessions() as session:
        session.add(
            UserRecord(
                id=user_id,
                login="generation-worker@example.com",
                password_hash="not-used-in-this-test",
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
        session.add(
            KnowledgePointRecord(
                id=point_id,
                subject_id=subject_id,
                chapter_id=chapter_id,
                code="loops.break",
                name="break 语句",
                description=None,
                reference_difficulty="basic",
                bloom_levels=["understand", "apply"],
                sort_order=0,
                is_active=True,
            )
        )
        await session.commit()
    try:
        yield WorkerHarness(
            sessions=sessions,
            settings=settings,
            user_id=user_id,
            subject_id=subject_id,
            chapter_id=chapter_id,
            point_id=point_id,
            storage_root=tmp_path / "storage",
        )
    finally:
        await engine.dispose()


async def create_generation_task(
    harness: WorkerHarness,
    *,
    key: str = "worker-generation-001",
) -> UUID:
    async with harness.sessions() as session:
        store = SqlAlchemyGenerationTaskStore(session)
        created = await store.create_task(
            user_id=harness.user_id,
            idempotency_key=key,
            request_hash=hashlib.sha256(key.encode()).hexdigest(),
            command=CreateGenerationTaskCommand(
                subject_id=harness.subject_id,
                knowledge_point_ids=(harness.point_id,),
                question_counts={QuestionType.SINGLE_CHOICE.value: 5},
                difficulty=Difficulty.BASIC,
                bloom_levels=(),
                model="deepseek-flash",
            ),
            global_limit=5,
        )
        return created.task_id


async def task_status(harness: WorkerHarness, task_id: UUID) -> TaskStatus:
    async with harness.sessions() as session:
        task = await session.get(GenerationTaskRecord, task_id)
        assert task is not None
        return TaskStatus(task.status)


async def wait_until_terminal(
    harness: WorkerHarness,
    task_id: UUID,
    max_wait_seconds: float = 8.0,
) -> TaskStatus:
    deadline = asyncio.get_running_loop().time() + max_wait_seconds
    while asyncio.get_running_loop().time() < deadline:
        status = await task_status(harness, task_id)
        if status in {
            TaskStatus.SUCCEEDED,
            TaskStatus.PARTIALLY_SUCCEEDED,
            TaskStatus.FAILED,
            TaskStatus.CANCELLED,
        }:
            return status
        await asyncio.sleep(0.02)
    raise AssertionError("等待生成任务终态超时")


class PausingLlmProvider:
    def __init__(self, fallback: DeterministicLlmProvider) -> None:
        self._fallback = fallback
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.calls = 0

    async def chat(
        self,
        *,
        feature: str,
        messages: tuple[LlmMessage, ...],
        temperature: float,
        response_format: dict[str, object] | None,
        timeout_seconds: float,
    ) -> LlmResult:
        self.calls += 1
        self.started.set()
        await self.release.wait()
        return await self._fallback.chat(
            feature=feature,
            messages=messages,
            temperature=temperature,
            response_format=response_format,
            timeout_seconds=timeout_seconds,
        )

    async def close(self) -> None:
        return None


class ForbiddenLlmProvider:
    def __init__(self) -> None:
        self.calls = 0

    async def chat(self, **kwargs: object) -> LlmResult:
        del kwargs
        self.calls += 1
        raise AssertionError("不应调用 LLM")

    async def close(self) -> None:
        return None


@pytest.mark.asyncio
async def test_generation_worker_processes_task_and_stops_gracefully(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    task_id = await create_generation_task(harness)
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_generation_worker(
            harness.settings,
            stop,
            worker_id="generation-worker-a",
            poll_interval=0.01,
            scan_interval=60,
            heartbeat_interval=60,
        )
    )
    try:
        assert await wait_until_terminal(harness, task_id) is TaskStatus.SUCCEEDED
    finally:
        stop.set()
        await asyncio.wait_for(worker, timeout=2)
    async with harness.sessions() as session:
        assert (
            await session.scalar(select(func.count()).select_from(QuestionRecord))
        ) == 5


@pytest.mark.asyncio
async def test_two_generation_workers_claim_and_process_once(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    task_id = await create_generation_task(harness)
    stop = asyncio.Event()
    workers = (
        asyncio.create_task(
            run_generation_worker(
                harness.settings,
                stop,
                worker_id="generation-worker-a",
                poll_interval=0.01,
                scan_interval=60,
                heartbeat_interval=60,
            )
        ),
        asyncio.create_task(
            run_generation_worker(
                harness.settings,
                stop,
                worker_id="generation-worker-b",
                poll_interval=0.01,
                scan_interval=60,
                heartbeat_interval=60,
            )
        ),
    )
    try:
        assert await wait_until_terminal(harness, task_id) is TaskStatus.SUCCEEDED
    finally:
        stop.set()
        await asyncio.gather(*workers)
    async with harness.sessions() as session:
        assert (
            await session.scalar(select(func.count()).select_from(QuestionRecord))
        ) == 5
        usages = list(
            await session.scalars(
                select(ModelUsageRecord).where(ModelUsageRecord.task_id == task_id)
            )
        )
        assert len([row for row in usages if row.feature == "generate"]) == 5


@pytest.mark.asyncio
async def test_parallel_document_and_generation_workers_complete_both_jobs(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    task_id = await create_generation_task(harness)
    content = "并行 Worker 课程资料。".encode()
    document_id = uuid4()
    storage = LocalDocumentStorage(harness.storage_root)
    storage_key = f"documents/{document_id}/source.txt"
    await storage.put(storage_key, content)
    async with harness.sessions() as session:
        document, _ = await SqlAlchemyDocumentStore(session).create_document(
            NewDocument(
                id=document_id,
                subject_id=harness.subject_id,
                chapter_id=None,
                title="并行业务资料",
                original_filename="parallel.txt",
                media_type=MediaType.TXT,
                file_size=len(content),
                sha256=hashlib.sha256(content).hexdigest(),
                storage_key=storage_key,
                knowledge_point_ids=(harness.point_id,),
                uploaded_by=harness.user_id,
            )
        )
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_worker(
            harness.settings,
            stop,
            worker_id="combined-worker",
            poll_interval=0.01,
            scan_interval=60,
            heartbeat_timeout=120,
        )
    )
    try:
        assert await wait_until_terminal(harness, task_id) is TaskStatus.SUCCEEDED
        deadline = asyncio.get_running_loop().time() + 8
        while asyncio.get_running_loop().time() < deadline:
            async with harness.sessions() as session:
                current = await SqlAlchemyDocumentStore(session).get_document(
                    document.id
                )
            if current.status is DocumentStatus.READY:
                break
            await asyncio.sleep(0.02)
        assert current.status is DocumentStatus.READY
    finally:
        stop.set()
        await asyncio.wait_for(worker, timeout=3)


@pytest.mark.asyncio
async def test_cancelled_running_task_is_not_persisted_but_real_call_usage_is_recorded(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    task_id = await create_generation_task(harness)
    llm = PausingLlmProvider(DeterministicLlmProvider(harness.settings))
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_generation_worker(
            harness.settings,
            stop,
            worker_id="cancelled-worker",
            poll_interval=0.01,
            scan_interval=60,
            heartbeat_interval=60,
            llm_provider=llm,
            embeddings=DeterministicEmbeddingProvider(harness.settings),
        )
    )
    await asyncio.wait_for(llm.started.wait(), timeout=5)
    async with harness.sessions() as session:
        await SqlAlchemyGenerationTaskStore(session).cancel_task(
            task_id,
            harness.user_id,
        )
    llm.release.set()
    stop.set()
    await asyncio.wait_for(worker, timeout=3)

    assert await task_status(harness, task_id) is TaskStatus.CANCELLED
    async with harness.sessions() as session:
        assert (
            await session.scalar(select(func.count()).select_from(QuestionRecord))
        ) == 0
        usages = list(
            await session.scalars(
                select(ModelUsageRecord).where(ModelUsageRecord.task_id == task_id)
            )
        )
        assert len(usages) == 1
        assert usages[0].feature == "generate"


@pytest.mark.asyncio
async def test_worker_restart_expires_stale_task_without_calling_llm(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    task_id = await create_generation_task(harness)
    async with harness.sessions() as session:
        store = SqlAlchemyGenerationTaskStore(session)
        claimed = await store.claim_task(
            "stopped-worker",
            global_limit=5,
            timeout_seconds=90,
        )
        assert claimed is not None
    async with harness.sessions() as session:
        await session.execute(
            update(GenerationTaskRecord)
            .where(GenerationTaskRecord.id == task_id)
            .values(heartbeat_at=datetime.now(UTC) - timedelta(minutes=10))
        )
        await session.commit()

    llm = ForbiddenLlmProvider()
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_generation_worker(
            harness.settings,
            stop,
            worker_id="restarted-worker",
            poll_interval=0.01,
            scan_interval=0.01,
            heartbeat_timeout=1,
            heartbeat_interval=60,
            llm_provider=llm,
            embeddings=DeterministicEmbeddingProvider(harness.settings),
        )
    )
    try:
        assert await wait_until_terminal(harness, task_id) is TaskStatus.FAILED
    finally:
        stop.set()
        await asyncio.wait_for(worker, timeout=3)
    assert llm.calls == 0


@pytest.mark.asyncio
async def test_task_timeout_marks_failed_and_abandons_preparing_exercise(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    task_id = await create_generation_task(harness, key="worker-generation-timeout")
    llm = PausingLlmProvider(DeterministicLlmProvider(harness.settings))
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_generation_worker(
            harness.settings,
            stop,
            worker_id="timeout-worker",
            poll_interval=0.01,
            scan_interval=60,
            heartbeat_interval=60,
            task_timeout_seconds=0.05,
            llm_provider=llm,
            embeddings=DeterministicEmbeddingProvider(harness.settings),
        )
    )
    try:
        assert await wait_until_terminal(harness, task_id) is TaskStatus.FAILED
    finally:
        stop.set()
        await asyncio.wait_for(worker, timeout=3)

    async with harness.sessions() as session:
        task = await session.get(GenerationTaskRecord, task_id)
        assert task is not None
        assert task.error_code == "GENERATION_TIMEOUT"
        exercise = await session.scalar(select(ExerciseRecord))
        assert exercise is not None
        assert exercise.status == "abandoned"
        assert exercise.total_count == 0


@pytest.mark.asyncio
async def test_custom_generation_model_recorded_on_task_questions_and_usage(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    now = datetime.now(UTC)
    async with harness.sessions() as session, session.begin():
        model_id = uuid4()
        session.add(
            UserModelRecord(
                id=model_id,
                user_id=harness.user_id,
                name="生成模型",
                api_base="https://api.example.com/v1",
                model="custom-generation-model",
                api_key_ciphertext=encrypt_api_key(harness.settings, "sk-custom"),
                last_tested_at=None,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            UserModelAssignmentRecord(
                user_id=harness.user_id,
                generation_model_id=model_id,
                assistant_model_id=None,
                updated_at=now,
            )
        )
    task_id = await create_generation_task(harness, key="worker-custom-model-001")
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_generation_worker(
            harness.settings,
            stop,
            worker_id="generation-worker-custom",
            poll_interval=0.01,
            scan_interval=60,
            heartbeat_interval=60,
        )
    )
    try:
        assert await wait_until_terminal(harness, task_id) is TaskStatus.SUCCEEDED
    finally:
        stop.set()
        await asyncio.wait_for(worker, timeout=2)
    async with harness.sessions() as session:
        task = await session.get(GenerationTaskRecord, task_id)
        assert task is not None
        assert task.model == "custom-generation-model"
        questions = list(await session.scalars(select(QuestionRecord)))
        assert len(questions) == 5
        assert {question.source_model for question in questions} == {
            "custom-generation-model"
        }
        usages = list(
            await session.scalars(select(ModelUsageRecord))
        )
        assert usages
        for usage in usages:
            assert usage.model == "custom-generation-model"
            assert usage.model_source == "custom"
            assert float(usage.cost_yuan) == 0.0


class SequentialPausingLlmProvider:
    """前 N 次调用直接返回，之后的调用暂停等待手动放行。"""

    def __init__(
        self,
        fallback: DeterministicLlmProvider,
        *,
        pass_calls: int,
    ) -> None:
        self._fallback = fallback
        self._pass_calls = pass_calls
        self.calls = 0
        self.blocked = asyncio.Event()
        self.release = asyncio.Event()

    async def chat(
        self,
        *,
        feature: str,
        messages: tuple[LlmMessage, ...],
        temperature: float,
        response_format: dict[str, object] | None,
        timeout_seconds: float,
    ) -> LlmResult:
        self.calls += 1
        if self.calls > self._pass_calls:
            self.blocked.set()
            await self.release.wait()
        return await self._fallback.chat(
            feature=feature,
            messages=messages,
            temperature=temperature,
            response_format=response_format,
            timeout_seconds=timeout_seconds,
        )

    async def close(self) -> None:
        return None


async def create_supplement_task(
    harness: WorkerHarness,
    *,
    key: str,
    target: int = 2,
    existing: int = 2,
    exercise_status: str = "ongoing",
    knowledge_point_ids: tuple[UUID, ...] | None = None,
) -> tuple[UUID, UUID]:
    """直接插入一条进行中的 workbook 练习与补题任务，返回练习与任务 ID。"""

    now = datetime.now(UTC)
    exercise_id = uuid4()
    task_id = uuid4()
    cycle = (
        QuestionType.SINGLE_CHOICE,
        QuestionType.MULTIPLE_CHOICE,
        QuestionType.JUDGE,
        QuestionType.FILL_BLANK,
        QuestionType.CODE_FILL,
        QuestionType.SHORT_ANSWER,
        QuestionType.CODING,
    )
    if knowledge_point_ids is not None:
        slot_points = knowledge_point_ids
        target = len(slot_points)
    else:
        slot_points = tuple(harness.point_id for _ in range(target))
    type_sequence = [cycle[offset % len(cycle)] for offset in range(target)]
    counts: dict[str, int] = {}
    for question_type in type_sequence:
        counts[question_type.value] = counts.get(question_type.value, 0) + 1
    async with harness.sessions() as session:
        session.add(
            ExerciseRecord(
                id=exercise_id,
                user_id=harness.user_id,
                subject_id=harness.subject_id,
                source="workbook",
                params_snapshot={
                    "source": "workbook",
                    "constraints": {
                        "subject_id": str(harness.subject_id),
                        "total_count": existing + target,
                    },
                    "supplements": [],
                },
                status=exercise_status,
                total_count=existing,
                kp_scope_hash=None,
                correct_count=None,
                started_at=now,
                submitted_at=now if exercise_status == "submitted" else None,
                offline_mode=True,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        for index in range(existing):
            question_id = uuid4()
            stem = f"既有题目 {key} {index}"
            session.add(
                QuestionRecord(
                    id=question_id,
                    subject_id=harness.subject_id,
                    type="single_choice",
                    stem=stem,
                    normalized_stem_hash=hashlib.sha256(
                        stem.encode("utf-8")
                    ).hexdigest(),
                    options=[
                        {"key": "A", "text": "选项 A"},
                        {"key": "B", "text": "选项 B"},
                        {"key": "C", "text": "选项 C"},
                        {"key": "D", "text": "选项 D"},
                    ],
                    answer={"correct_option": "A"},
                    analysis="既有解析",
                    error_cause_hint="",
                    difficulty="basic",
                    bloom_level="understand",
                    self_assessed_difficulty="basic",
                    payload={},
                    owner_id=harness.user_id,
                    visibility="public",
                    source="human",
                    status="active",
                    version=1,
                    is_deleted=False,
                    created_by=harness.user_id,
                    created_at=now,
                    updated_at=now,
                )
            )
        await session.flush()
        existing_questions = list(
            await session.scalars(
                select(QuestionRecord)
                .where(QuestionRecord.stem.like(f"既有题目 {key} %"))
                .order_by(QuestionRecord.stem)
            )
        )
        for index, question in enumerate(existing_questions, start=1):
            session.add(
                ExerciseItemRecord(
                    id=uuid4(),
                    exercise_id=exercise_id,
                    question_id=question.id,
                    snapshot={
                        "type": "single_choice",
                        "stem": question.stem,
                        "options": question.options,
                        "answer": question.answer,
                        "disclaimer": "既有题目",
                    },
                    seq=index,
                    answer=None,
                    is_correct=None,
                    error_cause=None,
                    duration_ms=None,
                )
            )
        session.add(
            GenerationTaskRecord(
                id=task_id,
                user_id=harness.user_id,
                task_type="generate",
                task_group="generation",
                status="pending",
                params={
                    "subject_id": str(harness.subject_id),
                    "knowledge_point_ids": [str(point) for point in slot_points],
                    "primary_knowledge_point_id": str(slot_points[0]),
                    "question_counts": counts,
                    "question_type_sequence": [
                        question_type.value for question_type in type_sequence
                    ],
                    "difficulty": "basic",
                    "difficulty_mode": "fixed",
                    "bloom_levels": ["understand", "apply"],
                    "exercise_id": str(exercise_id),
                    "supplement_exercise_id": str(exercise_id),
                },
                progress={
                    "stage": "retrieving",
                    "target": target,
                    "succeeded": 0,
                    "failed": 0,
                    "details": [],
                },
                result=None,
                error_code=None,
                error_message=None,
                idempotency_key=key,
                model="deepseek-flash",
                tokens_in=0,
                tokens_out=0,
                cached_tokens_in=0,
                cost_yuan=Decimal("0"),
                attempts=0,
                worker_id=None,
                heartbeat_at=None,
                timeout_at=None,
                created_at=now,
                started_at=None,
                finished_at=None,
            )
        )
        await session.commit()
    return exercise_id, task_id


async def wait_progress_succeeded(
    harness: WorkerHarness,
    task_id: UUID,
    expected: int,
    *,
    max_wait_seconds: float = 8.0,
) -> None:
    deadline = asyncio.get_running_loop().time() + max_wait_seconds
    while asyncio.get_running_loop().time() < deadline:
        async with harness.sessions() as session:
            task = await session.get(GenerationTaskRecord, task_id)
            assert task is not None
            raw = task.progress.get("succeeded", 0)
            if isinstance(raw, int) and raw >= expected:
                return
        await asyncio.sleep(0.02)
    raise AssertionError("等待补题进度超时")


@pytest.mark.asyncio
async def test_supplement_worker_appends_items_and_keeps_exercise_ongoing(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    exercise_id, task_id = await create_supplement_task(
        harness,
        key="supp-worker-001",
        target=2,
        existing=2,
    )
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_generation_worker(
            harness.settings,
            stop,
            worker_id="supplement-worker-a",
            poll_interval=0.01,
            scan_interval=60,
            heartbeat_interval=60,
        )
    )
    try:
        assert await wait_until_terminal(harness, task_id) is TaskStatus.SUCCEEDED
    finally:
        stop.set()
        await asyncio.wait_for(worker, timeout=2)

    async with harness.sessions() as session:
        task = await session.get(GenerationTaskRecord, task_id)
        assert task is not None
        assert task.error_code is None
        exercise = await session.get(ExerciseRecord, exercise_id)
        assert exercise is not None
        assert exercise.status == "ongoing"
        assert exercise.total_count == 4
        items = list(
            await session.scalars(
                select(ExerciseItemRecord)
                .where(ExerciseItemRecord.exercise_id == exercise_id)
                .order_by(ExerciseItemRecord.seq)
            )
        )
        assert [item.seq for item in items] == [1, 2, 3, 4]
        supplements = exercise.params_snapshot["supplements"]
        assert isinstance(supplements, list)
        assert len(supplements) == 1
        record = supplements[0]
        assert record["task_id"] == str(task_id)
        assert record["requested"] == 2
        assert record["succeeded"] == 2
        assert record["failed"] == 0
        assert record["status"] == "succeeded"
        assert record["error_code"] is None
        assert record["error_message"] is None
        assert isinstance(record["finished_at"], str)
        generated = list(
            await session.scalars(
                select(QuestionRecord).where(QuestionRecord.stem.not_like("既有题目 %"))
            )
        )
        assert len(generated) == 2
        for question in generated:
            assert question.owner_id == harness.user_id
            assert question.status == "auto_passed"
            assert question.visibility == "private"
            assert question.source_model == "deepseek-flash"
        usages = list(
            await session.scalars(
                select(ModelUsageRecord).where(ModelUsageRecord.task_id == task_id)
            )
        )
        generate_usages = [
            usage for usage in usages if usage.feature == "generate"
        ]
        assert len(generate_usages) == 2
        assert {usage.feature for usage in usages} == {
            "generate",
            "selfcheck",
            "scorecard",
        }


@pytest.mark.asyncio
async def test_cancelled_supplement_keeps_exercise_ongoing_and_records_partial(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    exercise_id, task_id = await create_supplement_task(
        harness,
        key="supp-worker-cancel",
        target=3,
        existing=2,
    )
    llm = SequentialPausingLlmProvider(
        DeterministicLlmProvider(harness.settings),
        pass_calls=3,
    )
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_generation_worker(
            harness.settings,
            stop,
            worker_id="supplement-worker-cancel",
            poll_interval=0.01,
            scan_interval=60,
            heartbeat_interval=60,
            llm_provider=llm,
            embeddings=DeterministicEmbeddingProvider(harness.settings),
        )
    )
    await asyncio.wait_for(llm.blocked.wait(), timeout=5)
    async with harness.sessions() as session:
        await wait_progress_succeeded(harness, task_id, 1)
        await SqlAlchemyGenerationTaskStore(session).cancel_task(
            task_id,
            harness.user_id,
        )
    llm.release.set()
    stop.set()
    await asyncio.wait_for(worker, timeout=3)

    assert await task_status(harness, task_id) is TaskStatus.CANCELLED
    async with harness.sessions() as session:
        exercise = await session.get(ExerciseRecord, exercise_id)
        assert exercise is not None
        assert exercise.status == "ongoing"
        assert exercise.total_count == 3
        items = list(
            await session.scalars(
                select(ExerciseItemRecord).where(
                    ExerciseItemRecord.exercise_id == exercise_id
                )
            )
        )
        assert len(items) == 3
        record = exercise.params_snapshot["supplements"][0]
        assert record["task_id"] == str(task_id)
        assert record["requested"] == 3
        assert record["succeeded"] == 1
        assert record["failed"] == 2
        assert record["status"] == "cancelled"
        assert record["error_message"] == "补题已取消"
        generated = list(
            await session.scalars(
                select(QuestionRecord).where(QuestionRecord.stem.not_like("既有题目 %"))
            )
        )
        assert len(generated) == 1


@pytest.mark.asyncio
async def test_supplement_stops_when_exercise_is_closed(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    exercise_id, task_id = await create_supplement_task(
        harness,
        key="supp-worker-closed",
        target=2,
        existing=2,
        exercise_status="submitted",
    )
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_generation_worker(
            harness.settings,
            stop,
            worker_id="supplement-worker-closed",
            poll_interval=0.01,
            scan_interval=60,
            heartbeat_interval=60,
        )
    )
    try:
        assert await wait_until_terminal(harness, task_id) is TaskStatus.FAILED
    finally:
        stop.set()
        await asyncio.wait_for(worker, timeout=3)

    async with harness.sessions() as session:
        task = await session.get(GenerationTaskRecord, task_id)
        assert task is not None
        assert task.error_code == "SUPPLEMENT_EXERCISE_CLOSED"
        assert task.error_message == "练习已结束，补题已停止"
        exercise = await session.get(ExerciseRecord, exercise_id)
        assert exercise is not None
        assert exercise.status == "submitted"
        assert exercise.total_count == 2
        record = exercise.params_snapshot["supplements"][0]
        assert record["status"] == "failed"
        assert record["requested"] == 2
        assert record["succeeded"] == 0
        assert record["failed"] == 2
        assert record["error_code"] == "SUPPLEMENT_EXERCISE_CLOSED"
        assert record["error_message"] == "练习已结束，补题已停止"
        generated = list(
            await session.scalars(
                select(QuestionRecord).where(QuestionRecord.stem.not_like("既有题目 %"))
            )
        )
        assert generated == []


@pytest.mark.asyncio
async def test_stale_supplement_task_expires_without_touching_exercise_status(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    exercise_id, task_id = await create_supplement_task(
        harness,
        key="supp-worker-expire",
        target=2,
        existing=2,
    )
    old = datetime.now(UTC) - timedelta(minutes=10)
    async with harness.sessions() as session:
        await session.execute(
            update(GenerationTaskRecord)
            .where(GenerationTaskRecord.id == task_id)
            .values(
                status="running",
                worker_id="dead-supplement-worker",
                started_at=old,
                heartbeat_at=old,
                progress={
                    "stage": "persisting",
                    "target": 2,
                    "succeeded": 1,
                    "failed": 0,
                    "details": [],
                },
            )
        )
        await session.commit()
        store = SqlAlchemyGenerationTaskStore(session)
        expired = await store.expire_stale_tasks(
            datetime.now(UTC) - timedelta(minutes=1)
        )
        assert expired == 1
        await session.commit()

    async with harness.sessions() as session:
        task = await session.get(GenerationTaskRecord, task_id)
        assert task is not None
        assert task.status == "partially_succeeded"
        assert task.error_code == "GENERATION_HEARTBEAT_EXPIRED"
        exercise = await session.get(ExerciseRecord, exercise_id)
        assert exercise is not None
        assert exercise.status == "ongoing"
        assert exercise.total_count == 2
        record = exercise.params_snapshot["supplements"][0]
        assert record["status"] == "partially_succeeded"
        assert record["requested"] == 2
        assert record["succeeded"] == 1
        assert record["failed"] == 1
        assert record["error_code"] == "GENERATION_HEARTBEAT_EXPIRED"


@pytest.mark.asyncio
async def test_supplement_uses_custom_generation_model_and_records_it(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    now = datetime.now(UTC)
    async with harness.sessions() as session, session.begin():
        model_id = uuid4()
        session.add(
            UserModelRecord(
                id=model_id,
                user_id=harness.user_id,
                name="生成模型",
                api_base="https://api.example.com/v1",
                model="custom-supplement-model",
                api_key_ciphertext=encrypt_api_key(harness.settings, "sk-custom"),
                last_tested_at=None,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            UserModelAssignmentRecord(
                user_id=harness.user_id,
                generation_model_id=model_id,
                assistant_model_id=None,
                updated_at=now,
            )
        )
    exercise_id, task_id = await create_supplement_task(
        harness,
        key="supp-worker-custom",
        target=2,
        existing=2,
    )
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_generation_worker(
            harness.settings,
            stop,
            worker_id="supplement-worker-custom",
            poll_interval=0.01,
            scan_interval=60,
            heartbeat_interval=60,
        )
    )
    try:
        assert await wait_until_terminal(harness, task_id) is TaskStatus.SUCCEEDED
    finally:
        stop.set()
        await asyncio.wait_for(worker, timeout=2)
    async with harness.sessions() as session:
        task = await session.get(GenerationTaskRecord, task_id)
        assert task is not None
        assert task.model == "custom-supplement-model"
        generated = list(
            await session.scalars(
                select(QuestionRecord).where(QuestionRecord.stem.not_like("既有题目 %"))
            )
        )
        assert len(generated) == 2
        assert {question.source_model for question in generated} == {
            "custom-supplement-model"
        }
        usages = list(
            await session.scalars(
                select(ModelUsageRecord).where(ModelUsageRecord.task_id == task_id)
            )
        )
        assert len(usages) == 6
        assert len([usage for usage in usages if usage.feature == "generate"]) == 2
        for usage in usages:
            assert usage.model == "custom-supplement-model"
            assert usage.model_source == "custom"
            assert float(usage.cost_yuan) == 0.0
        exercise = await session.get(ExerciseRecord, exercise_id)
        assert exercise is not None
        assert exercise.status == "ongoing"
        assert exercise.total_count == 4


class FailingIndexLlmProvider:
    """generate 阶段遇到指定题号时抛出永久模型错误，用于构造部分成功/失败。"""

    def __init__(
        self,
        fallback: DeterministicLlmProvider,
        *,
        fail_indexes: set[int],
    ) -> None:
        self._fallback = fallback
        self._fail_indexes = fail_indexes

    async def chat(
        self,
        *,
        feature: str,
        messages: tuple[LlmMessage, ...],
        temperature: float,
        response_format: dict[str, object] | None,
        timeout_seconds: float,
    ) -> LlmResult:
        combined = "\n".join(message.content for message in messages)
        if feature == "generate" and any(
            f"question_index: {index}" in combined for index in self._fail_indexes
        ):
            raise LlmPermanentError("模型服务拒绝了该题生成")
        return await self._fallback.chat(
            feature=feature,
            messages=messages,
            temperature=temperature,
            response_format=response_format,
            timeout_seconds=timeout_seconds,
        )

    async def close(self) -> None:
        return None


@pytest.mark.asyncio
async def test_supplement_maps_slots_to_points_and_question_type_sequence(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    async with harness.sessions() as session, session.begin():
        second_point = uuid4()
        session.add(
            KnowledgePointRecord(
                id=second_point,
                subject_id=harness.subject_id,
                chapter_id=harness.chapter_id,
                code="loops.for",
                name="for 循环",
                description=None,
                reference_difficulty="basic",
                bloom_levels=["understand", "apply"],
                sort_order=1,
                is_active=True,
            )
        )
    slot_points = (
        second_point,
        harness.point_id,
        second_point,
        harness.point_id,
        second_point,
        harness.point_id,
        second_point,
    )
    exercise_id, task_id = await create_supplement_task(
        harness,
        key="supp-worker-multi-point",
        existing=2,
        knowledge_point_ids=slot_points,
    )
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_generation_worker(
            harness.settings,
            stop,
            worker_id="supplement-worker-multi",
            poll_interval=0.01,
            scan_interval=60,
            heartbeat_interval=60,
        )
    )
    try:
        assert await wait_until_terminal(harness, task_id) is TaskStatus.SUCCEEDED
    finally:
        stop.set()
        await asyncio.wait_for(worker, timeout=2)

    async with harness.sessions() as session:
        exercise = await session.get(ExerciseRecord, exercise_id)
        assert exercise is not None
        assert exercise.total_count == 9
        generated = list(
            await session.scalars(
                select(QuestionRecord).where(QuestionRecord.stem.not_like("既有题目 %"))
            )
        )
        assert len(generated) == 7
        by_type: dict[str, list[str]] = {}
        for question in generated:
            code = "loops.for" if "loops.for" in question.stem else "loops.break"
            by_type.setdefault(question.type, []).append(code)
        # 槽位：kp2→kp1→kp2→kp1→kp2→kp1→kp2；
        # 循环题型：单选/多选/判断/填空/代码填空/简答/代码编写
        assert by_type["single_choice"] == ["loops.for"]
        assert by_type["multiple_choice"] == ["loops.break"]
        assert by_type["judge"] == ["loops.for"]
        assert by_type["fill_blank"] == ["loops.break"]
        assert by_type["code_fill"] == ["loops.for"]
        assert by_type["short_answer"] == ["loops.break"]
        assert by_type["coding"] == ["loops.for"]
        for question in generated:
            if question.type in {"short_answer", "coding"}:
                answer = question.answer
                assert isinstance(answer.get("reference_points"), list)
                assert len(answer["reference_points"]) == 3
                assert str(answer["reference_answer"]).strip()
        appended = list(
            await session.scalars(
                select(ExerciseItemRecord)
                .where(ExerciseItemRecord.exercise_id == exercise_id)
                .order_by(ExerciseItemRecord.seq)
            )
        )
        assert len(appended) == 9
        assert [
            item.snapshot["type"]
            for item in appended
            if item.snapshot["type"] in {"short_answer", "coding"}
        ] == ["short_answer", "coding"]


@pytest.mark.asyncio
async def test_supplement_partial_success_and_all_failed_keep_exercise_ongoing(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    partial_exercise, partial_task = await create_supplement_task(
        harness,
        key="supp-worker-partial",
        target=2,
        existing=2,
    )
    provider = FailingIndexLlmProvider(
        DeterministicLlmProvider(harness.settings),
        fail_indexes={2},
    )
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_generation_worker(
            harness.settings,
            stop,
            worker_id="supplement-worker-partial",
            poll_interval=0.01,
            scan_interval=60,
            heartbeat_interval=60,
            llm_provider=provider,
            embeddings=DeterministicEmbeddingProvider(harness.settings),
        )
    )
    try:
        assert (
            await wait_until_terminal(harness, partial_task)
            is TaskStatus.PARTIALLY_SUCCEEDED
        )
    finally:
        stop.set()
        await asyncio.wait_for(worker, timeout=3)

    async with harness.sessions() as session:
        task = await session.get(GenerationTaskRecord, partial_task)
        assert task is not None
        assert task.error_message == "成功 1/2 题，其余题目未通过质量校验"
        exercise = await session.get(ExerciseRecord, partial_exercise)
        assert exercise is not None
        assert exercise.status == "ongoing"
        assert exercise.total_count == 3
        record = exercise.params_snapshot["supplements"][0]
        assert record["status"] == "partially_succeeded"
        assert record["requested"] == 2
        assert record["succeeded"] == 1
        assert record["failed"] == 1
        assert record["error_message"] == "成功 1/2 题，其余题目未通过质量校验"

    failed_exercise, failed_task = await create_supplement_task(
        harness,
        key="supp-worker-failed",
        target=2,
        existing=2,
    )
    failing_all = FailingIndexLlmProvider(
        DeterministicLlmProvider(harness.settings),
        fail_indexes={1, 2},
    )
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_generation_worker(
            harness.settings,
            stop,
            worker_id="supplement-worker-failed",
            poll_interval=0.01,
            scan_interval=60,
            heartbeat_interval=60,
            llm_provider=failing_all,
            embeddings=DeterministicEmbeddingProvider(harness.settings),
        )
    )
    try:
        assert await wait_until_terminal(harness, failed_task) is TaskStatus.FAILED
    finally:
        stop.set()
        await asyncio.wait_for(worker, timeout=3)

    async with harness.sessions() as session:
        task = await session.get(GenerationTaskRecord, failed_task)
        assert task is not None
        assert task.error_message == "所有题目均未通过质量校验"
        assert task.error_code == "LLM_PERMANENT_FAILURE"
        exercise = await session.get(ExerciseRecord, failed_exercise)
        assert exercise is not None
        assert exercise.status == "ongoing"
        assert exercise.total_count == 2
        record = exercise.params_snapshot["supplements"][0]
        assert record["status"] == "failed"
        assert record["requested"] == 2
        assert record["succeeded"] == 0
        assert record["failed"] == 2
        assert record["error_message"] == "所有题目均未通过质量校验"


@pytest.mark.asyncio
async def test_supplement_stops_after_partial_persist_when_exercise_closes(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    exercise_id, task_id = await create_supplement_task(
        harness,
        key="supp-worker-close-race",
        target=2,
        existing=2,
    )
    llm = SequentialPausingLlmProvider(
        DeterministicLlmProvider(harness.settings),
        pass_calls=3,
    )
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_generation_worker(
            harness.settings,
            stop,
            worker_id="supplement-worker-close-race",
            poll_interval=0.01,
            scan_interval=60,
            heartbeat_interval=60,
            llm_provider=llm,
            embeddings=DeterministicEmbeddingProvider(harness.settings),
        )
    )
    await asyncio.wait_for(llm.blocked.wait(), timeout=5)
    await wait_progress_succeeded(harness, task_id, 1)
    async with harness.sessions() as session:
        await session.execute(
            update(ExerciseRecord)
            .where(ExerciseRecord.id == exercise_id)
            .values(status="submitted", submitted_at=datetime.now(UTC))
        )
        await session.commit()
    llm.release.set()
    try:
        assert (
            await wait_until_terminal(harness, task_id)
            is TaskStatus.PARTIALLY_SUCCEEDED
        )
    finally:
        stop.set()
        await asyncio.wait_for(worker, timeout=3)

    async with harness.sessions() as session:
        task = await session.get(GenerationTaskRecord, task_id)
        assert task is not None
        assert task.error_code == "SUPPLEMENT_EXERCISE_CLOSED"
        assert task.error_message == "练习已结束，补题已停止"
        exercise = await session.get(ExerciseRecord, exercise_id)
        assert exercise is not None
        assert exercise.status == "submitted"
        assert exercise.total_count == 3
        record = exercise.params_snapshot["supplements"][0]
        assert record["status"] == "partially_succeeded"
        assert record["requested"] == 2
        assert record["succeeded"] == 1
        assert record["failed"] == 1
        assert record["error_code"] == "SUPPLEMENT_EXERCISE_CLOSED"
        assert record["error_message"] == "练习已结束，补题已停止"
        generated = list(
            await session.scalars(
                select(QuestionRecord).where(QuestionRecord.stem.not_like("既有题目 %"))
            )
        )
        assert len(generated) == 1


@pytest.mark.asyncio
async def test_generation_worker_persists_short_answer_and_coding_items(
    worker_harness: WorkerHarness,
) -> None:
    harness = worker_harness
    key = "worker-generation-reference-001"
    async with harness.sessions() as session:
        store = SqlAlchemyGenerationTaskStore(session)
        created = await store.create_task(
            user_id=harness.user_id,
            idempotency_key=key,
            request_hash=hashlib.sha256(key.encode()).hexdigest(),
            command=CreateGenerationTaskCommand(
                subject_id=harness.subject_id,
                knowledge_point_ids=(harness.point_id,),
                question_counts={
                    QuestionType.SINGLE_CHOICE.value: 3,
                    QuestionType.SHORT_ANSWER.value: 1,
                    QuestionType.CODING.value: 1,
                },
                difficulty=Difficulty.BASIC,
                bloom_levels=(),
                model="deepseek-flash",
            ),
            global_limit=5,
        )
    stop = asyncio.Event()
    worker = asyncio.create_task(
        run_generation_worker(
            harness.settings,
            stop,
            worker_id="generation-worker-reference",
            poll_interval=0.01,
            scan_interval=60,
            heartbeat_interval=60,
        )
    )
    try:
        assert await wait_until_terminal(harness, created.task_id) is TaskStatus.SUCCEEDED
    finally:
        stop.set()
        await asyncio.wait_for(worker, timeout=2)

    async with harness.sessions() as session:
        questions = list(
            await session.scalars(
                select(QuestionRecord).where(
                    QuestionRecord.type.in_(["short_answer", "coding"])
                )
            )
        )
        assert sorted(question.type for question in questions) == [
            "coding",
            "short_answer",
        ]
        for question in questions:
            answer = question.answer
            assert isinstance(answer.get("reference_points"), list)
            assert len(answer["reference_points"]) == 3
            assert str(answer["reference_answer"]).strip()
        exercise = await session.get(ExerciseRecord, created.exercise_id)
        assert exercise is not None
        items = list(
            await session.scalars(
                select(ExerciseItemRecord)
                .where(ExerciseItemRecord.exercise_id == exercise.id)
                .order_by(ExerciseItemRecord.seq)
            )
        )
        assert len(items) == 5
        reference_snapshots = [
            item.snapshot
            for item in items
            if item.snapshot["type"] in {"short_answer", "coding"}
        ]
        assert len(reference_snapshots) == 2
        for snapshot in reference_snapshots:
            answer = snapshot["answer"]
            assert isinstance(answer, dict)
            assert len(answer["reference_points"]) == 3
            assert str(answer["reference_answer"]).strip()
