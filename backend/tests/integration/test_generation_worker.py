from __future__ import annotations

import asyncio
import hashlib
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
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
from app.infrastructure.model_settings_models import UserModelSettingRecord
from app.infrastructure.question_models import ExerciseRecord, QuestionRecord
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
        session.add(
            UserModelSettingRecord(
                id=uuid4(),
                user_id=harness.user_id,
                scope="generation",
                enabled=True,
                api_base="https://api.example.com/v1",
                model="custom-generation-model",
                api_key_ciphertext=encrypt_api_key(harness.settings, "sk-custom"),
                last_tested_at=None,
                created_at=now,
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
