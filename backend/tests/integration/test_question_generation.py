from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.document_processing import DocumentProcessor
from app.application.generation_ports import (
    CreateGenerationTaskCommand,
    GenerationTaskView,
)
from app.application.knowledge_base_ports import (
    EmbeddingBatch,
    EmbeddingTransientError,
    MediaType,
    NewDocument,
)
from app.application.llm_ports import (
    LlmMessage,
    LlmResult,
    LlmTransientError,
    LlmUsage,
)
from app.application.question_generation import (
    GenerationRuntimeConfig,
    QuestionGenerator,
)
from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.domain.generation import TaskStatus, TaskStepStatus
from app.domain.knowledge import Difficulty
from app.domain.questions import (
    QuestionStatus,
    QuestionVisibility,
    normalize_question_stem,
)
from app.infrastructure.db import UserRecord
from app.infrastructure.deterministic_embeddings import DeterministicEmbeddingProvider
from app.infrastructure.deterministic_llm import DeterministicLlmProvider
from app.infrastructure.document_parsers import DocumentTextParser
from app.infrastructure.document_storage import LocalDocumentStorage
from app.infrastructure.generation_models import ModelUsageRecord, TaskStepRecord
from app.infrastructure.generation_store import SqlAlchemyGenerationTaskStore
from app.infrastructure.knowledge_base_store import SqlAlchemyDocumentStore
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
class PipelineIds:
    users: tuple[UUID, UUID]
    subject: UUID
    point: UUID


@dataclass(frozen=True)
class PipelineHarness:
    sessions: object
    settings: Settings
    ids: PipelineIds
    storage: LocalDocumentStorage


@pytest.fixture
async def pipeline_harness(
    empty_test_database: None,
    test_database_url: str,
    tmp_path: Path,
) -> AsyncIterator[PipelineHarness]:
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
            "llm_input_price_yuan_per_million": 1.0,
            "llm_output_price_yuan_per_million": 2.0,
        }
    )
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    users = (uuid4(), uuid4())
    subject_id, chapter_id, point_id = uuid4(), uuid4(), uuid4()
    async with sessions() as session:
        session.add_all(
            [
                UserRecord(
                    id=user_id,
                    login=f"pipeline-{index}@example.com",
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

    storage = LocalDocumentStorage(tmp_path / "storage")
    content = "break 语句可以立即结束整个循环。".encode()
    document_id = uuid4()
    storage_key = f"documents/{document_id}/source.txt"
    await storage.put(storage_key, content)
    async with sessions() as session:
        document_store = SqlAlchemyDocumentStore(session)
        await document_store.create_document(
            NewDocument(
                id=document_id,
                subject_id=subject_id,
                chapter_id=chapter_id,
                title="循环讲义",
                original_filename="loops.txt",
                media_type=MediaType.TXT,
                file_size=len(content),
                sha256=hashlib.sha256(content).hexdigest(),
                storage_key=storage_key,
                knowledge_point_ids=(point_id,),
                uploaded_by=users[0],
            )
        )
        processor = DocumentProcessor(
            store=document_store,
            storage=storage,
            parser=DocumentTextParser(),
            embeddings=DeterministicEmbeddingProvider(settings),
            embedding_model="fake-embedding",
            embedding_dimension=1024,
        )
        assert await processor.process_next("seed-document-worker") is True

    try:
        yield PipelineHarness(
            sessions=sessions,
            settings=settings,
            ids=PipelineIds(users=users, subject=subject_id, point=point_id),
            storage=storage,
        )
    finally:
        await engine.dispose()


class ScriptedLlmProvider:
    def __init__(
        self,
        fallback: DeterministicLlmProvider,
        override: Callable[
            [str, tuple[LlmMessage, ...], int],
            str | LlmResult | Exception | None,
        ]
        | None = None,
    ) -> None:
        self._fallback = fallback
        self._override = override
        self.calls: list[tuple[str, tuple[LlmMessage, ...]]] = []
        self.counts: Counter[tuple[str, int]] = Counter()

    async def chat(
        self,
        *,
        feature: str,
        messages: tuple[LlmMessage, ...],
        temperature: float,
        response_format: dict[str, object] | None,
        timeout_seconds: float,
    ) -> LlmResult:
        self.calls.append((feature, messages))
        index = message_index(messages)
        key = (feature, index)
        self.counts[key] += 1
        if self._override is not None:
            replacement = self._override(feature, messages, self.counts[key])
            if isinstance(replacement, Exception):
                raise replacement
            if isinstance(replacement, LlmResult):
                return replacement
            if isinstance(replacement, str):
                return LlmResult(
                    text=replacement,
                    model="deepseek-flash",
                    usage=LlmUsage(input_tokens=12, output_tokens=6),
                    latency_ms=4,
                    provider_request_id=f"scripted-{self.counts[key]}",
                )
        return await self._fallback.chat(
            feature=feature,
            messages=messages,
            temperature=temperature,
            response_format=response_format,
            timeout_seconds=timeout_seconds,
        )

    async def close(self) -> None:
        await self._fallback.close()


class FailingEmbeddingProvider:
    async def embed_texts(self, texts: list[str]) -> EmbeddingBatch:
        del texts
        raise EmbeddingTransientError("Embedding 服务暂时不可用")

    async def close(self) -> None:
        return None


class ConcurrencyObservingLlmProvider:
    def __init__(self, fallback: DeterministicLlmProvider) -> None:
        self._fallback = fallback
        self.active_generate = 0
        self.max_active_generate = 0

    async def chat(
        self,
        *,
        feature: str,
        messages: tuple[LlmMessage, ...],
        temperature: float,
        response_format: dict[str, object] | None,
        timeout_seconds: float,
    ) -> LlmResult:
        if feature == "generate":
            self.active_generate += 1
            self.max_active_generate = max(
                self.max_active_generate,
                self.active_generate,
            )
            await asyncio.sleep(0.02)
            self.active_generate -= 1
        return await self._fallback.chat(
            feature=feature,
            messages=messages,
            temperature=temperature,
            response_format=response_format,
            timeout_seconds=timeout_seconds,
        )

    async def close(self) -> None:
        await self._fallback.close()


def message_index(messages: tuple[LlmMessage, ...]) -> int:
    match = re.search(r"^question_index:\s*(\d+)$", messages[-1].content, re.MULTILINE)
    return int(match.group(1)) if match else 1


def fixed_question_json() -> str:
    return json.dumps(
        {
            "type": "single_choice",
            "subject_code": "python",
            "knowledge_point_codes": ["loops.break"],
            "primary_knowledge_point_code": "loops.break",
            "difficulty": "basic",
            "bloom_level": "understand",
            "stem": "固定重复题：break 语句的作用是什么？",
            "options": [
                {"key": "A", "text": "立即结束循环"},
                {"key": "B", "text": "跳过本轮循环"},
                {"key": "C", "text": "定义函数"},
                {"key": "D", "text": "创建列表"},
            ],
            "answer": {"correct_keys": ["A"]},
            "analysis": "break 会立即结束整个循环。",
            "error_cause_hint": "循环控制",
            "self_assessed_difficulty": "basic",
        },
        ensure_ascii=False,
    )


async def create_and_claim(
    harness: PipelineHarness,
    session: AsyncSession,
    *,
    user_id: UUID,
    count: int = 5,
    question_counts: dict[str, int] | None = None,
    key: str = "pipeline-request-001",
) -> tuple[SqlAlchemyGenerationTaskStore, GenerationTaskView]:
    store = SqlAlchemyGenerationTaskStore(session)
    await store.create_task(
        user_id=user_id,
        idempotency_key=key,
        request_hash=hashlib.sha256(key.encode()).hexdigest(),
        command=CreateGenerationTaskCommand(
            subject_id=harness.ids.subject,
            knowledge_point_ids=(harness.ids.point,),
            question_counts=(
                question_counts
                if question_counts is not None
                else {"single_choice": count}
            ),
            difficulty=Difficulty.BASIC,
            bloom_levels=(),
            model="deepseek-flash",
        ),
        global_limit=5,
    )
    claimed = await store.claim_task(
        "generation-worker",
        global_limit=5,
        timeout_seconds=90,
    )
    assert claimed is not None
    return store, claimed


def generator(
    harness: PipelineHarness,
    session: AsyncSession,
    store: SqlAlchemyGenerationTaskStore,
    *,
    llm,
    embeddings=None,
) -> QuestionGenerator:
    return QuestionGenerator(
        store=store,
        documents=SqlAlchemyDocumentStore(session),
        embeddings=embeddings or DeterministicEmbeddingProvider(harness.settings),
        llm=llm,
        config=GenerationRuntimeConfig(
            llm_model="deepseek-flash",
            embedding_model="fake-embedding",
            embedding_dimension=1024,
            dedup_threshold=0.85,
            scorecard_threshold=4.0,
            rag_top_k=3,
            max_transient_retries=2,
            question_timeout_seconds=20.0,
            input_price_yuan_per_million=1.0,
            output_price_yuan_per_million=2.0,
        ),
    )


@pytest.mark.asyncio
async def test_pipeline_persists_five_private_questions_atomically_with_usage(
    pipeline_harness: PipelineHarness,
) -> None:
    harness = pipeline_harness
    async with harness.sessions() as session:
        store, task = await create_and_claim(
            harness,
            session,
            user_id=harness.ids.users[0],
        )
        llm = DeterministicLlmProvider(harness.settings)
        outcome = await generator(harness, session, store, llm=llm).generate(
            task,
            "generation-worker",
        )

        assert outcome.status is TaskStatus.SUCCEEDED
        assert outcome.succeeded == 5
        assert outcome.failed == 0
        assert len(outcome.question_ids) == 5
        questions = list(
            await session.scalars(
                select(QuestionRecord).order_by(QuestionRecord.created_at)
            )
        )
        assert len(questions) == 5
        assert {question.type for question in questions} == {"single_choice"}
        assert {question.status for question in questions} == {
            QuestionStatus.AUTO_PASSED.value
        }
        assert {question.visibility for question in questions} == {
            QuestionVisibility.PRIVATE.value
        }
        assert {question.owner_id for question in questions} == {harness.ids.users[0]}
        assert all(question.embedding is not None for question in questions)
        assert {question.embedding_model for question in questions} == {"fake-embedding"}
        assert {question.source_model for question in questions} == {"deepseek-flash"}

        items = list(
            await session.scalars(
                select(ExerciseItemRecord).order_by(ExerciseItemRecord.seq)
            )
        )
        assert [item.seq for item in items] == [1, 2, 3, 4, 5]
        assert all(item.snapshot["disclaimer"] == "AI 生成，仅供练习参考" for item in items)
        exercise = await session.get(ExerciseRecord, task.exercise_id)
        assert exercise is not None
        assert exercise.status == "ongoing"
        assert exercise.total_count == 5
        tags = list(await session.scalars(select(QuestionKnowledgePointRecord)))
        assert len(tags) == 5
        assert all(tag.is_primary for tag in tags)

        await session.rollback()
        finished = await store.get_task_for_user(task.id, harness.ids.users[0])
        assert finished.status is TaskStatus.SUCCEEDED
        assert finished.progress["stage"] == "persisting"
        assert finished.progress["succeeded"] == 5
        assert finished.result is not None
        assert len(finished.result["question_ids"]) == 5
        assert finished.tokens_in > 0
        assert finished.tokens_out > 0
        assert finished.cost_yuan > 0

        usages = list(await session.scalars(select(ModelUsageRecord)))
        assert Counter(row.feature for row in usages) == {
            "generate": 5,
            "selfcheck": 5,
            "scorecard": 5,
        }
        assert all(row.status == "success" for row in usages)
        assert all(row.model == "deepseek-flash" for row in usages)
        assert sum(row.input_tokens for row in usages) == finished.tokens_in
        steps = list(await session.scalars(select(TaskStepRecord)))
        assert [step.question_index for step in steps] == [1, 2, 3, 4, 5]
        assert all(step.status == TaskStepStatus.PASSED.value for step in steps)
        assert all(step.detail["evidence_count"] >= 1 for step in steps)
        assert all(step.detail["dedup_degraded"] is False for step in steps)


@pytest.mark.asyncio
async def test_pipeline_retries_schema_failure_then_allows_partial_success(
    pipeline_harness: PipelineHarness,
) -> None:
    harness = pipeline_harness
    async with harness.sessions() as session:
        store, task = await create_and_claim(
            harness,
            session,
            user_id=harness.ids.users[0],
        )

        def override(feature: str, messages: tuple[LlmMessage, ...], call_number: int):
            del call_number
            if feature == "generate" and message_index(messages) == 2:
                return "not-json"
            return None

        llm = ScriptedLlmProvider(
            DeterministicLlmProvider(harness.settings),
            override,
        )
        outcome = await generator(harness, session, store, llm=llm).generate(
            task,
            "generation-worker",
        )

        assert outcome.status is TaskStatus.PARTIALLY_SUCCEEDED
        assert outcome.succeeded == 4
        assert outcome.failed == 1
        questions = list(await session.scalars(select(QuestionRecord)))
        assert len(questions) == 4
        failed_step = await session.scalar(
            select(TaskStepRecord).where(TaskStepRecord.question_index == 2)
        )
        assert failed_step is not None
        assert failed_step.status == TaskStepStatus.REJECTED.value
        assert failed_step.gate == "schema"
        assert failed_step.detail["code"] == "GENERATION_SCHEMA_FAILED"
        exercise = await session.get(ExerciseRecord, task.exercise_id)
        assert exercise is not None
        assert exercise.status == "ongoing"
        assert exercise.total_count == 4
        await session.rollback()
        finished = await store.get_task_for_user(task.id, harness.ids.users[0])
        assert finished.result is not None
        assert finished.result["failed"] == 1
        generate_calls = [
            (feature, message_index(messages))
            for feature, messages in llm.calls
            if feature == "generate"
        ]
        assert generate_calls.count(("generate", 2)) == 3


@pytest.mark.asyncio
async def test_selfcheck_and_scorecard_reject_candidates_without_residue(
    pipeline_harness: PipelineHarness,
) -> None:
    harness = pipeline_harness
    async with harness.sessions() as session:
        store, task = await create_and_claim(
            harness,
            session,
            user_id=harness.ids.users[0],
        )
        llm = ScriptedLlmProvider(
            DeterministicLlmProvider(harness.settings),
            lambda feature, messages, number: (
                json.dumps(
                    {
                        "answer_correct": False,
                        "answer_unique": True,
                        "kp_hit": True,
                        "issue": "答案错误",
                    },
                    ensure_ascii=False,
                )
                if feature == "selfcheck"
                else None
            ),
        )
        outcome = await generator(harness, session, store, llm=llm).generate(
            task,
            "generation-worker",
        )
        assert outcome.status is TaskStatus.FAILED
        assert len(list(await session.scalars(select(QuestionRecord)))) == 0
        assert [feature for feature, _ in llm.calls].count("selfcheck") == 10
        exercise = await session.get(ExerciseRecord, task.exercise_id)
        assert exercise is not None
        assert exercise.status == "abandoned"
        assert exercise.total_count == 0

    async with harness.sessions() as session:
        store, task = await create_and_claim(
            harness,
            session,
            user_id=harness.ids.users[1],
            key="pipeline-request-low-score",
        )
        low_score = json.dumps(
            {
                "scores": {
                    "answer_correctness": 3.0,
                    "solvability": 3.0,
                    "kp_hit": 3.0,
                },
                "issue": "质量不足",
            }
        )
        llm = ScriptedLlmProvider(
            DeterministicLlmProvider(harness.settings),
            lambda feature, messages, number: low_score if feature == "scorecard" else None,
        )
        outcome = await generator(harness, session, store, llm=llm).generate(
            task,
            "generation-worker",
        )
        assert outcome.status is TaskStatus.FAILED
        assert len(list(await session.scalars(select(QuestionRecord)))) == 0
        steps = list(
            await session.scalars(
                select(TaskStepRecord).where(TaskStepRecord.task_id == task.id)
            )
        )
        assert len(steps) == 5
        assert all(
            step.detail["code"] == "GENERATION_SCORECARD_FAILED"
            for step in steps
        )


@pytest.mark.asyncio
async def test_exact_dedup_respects_owner_visibility_and_blocks_own_duplicate(
    pipeline_harness: PipelineHarness,
) -> None:
    harness = pipeline_harness
    fixed = fixed_question_json()
    llm = ScriptedLlmProvider(
        DeterministicLlmProvider(harness.settings),
        lambda feature, messages, number: (
            fixed
            if feature == "generate" and message_index(messages) == 1
            else None
        ),
    )

    async with harness.sessions() as session:
        store, task = await create_and_claim(
            harness,
            session,
            user_id=harness.ids.users[1],
            key="pipeline-request-user-two",
        )
        first = await generator(harness, session, store, llm=llm).generate(
            task,
            "generation-worker",
        )
        assert first.status is TaskStatus.SUCCEEDED
        await session.execute(
            update(ExerciseRecord)
            .where(ExerciseRecord.id == task.exercise_id)
            .values(status="abandoned")
        )
        await session.commit()

    async with harness.sessions() as session:
        store, task = await create_and_claim(
            harness,
            session,
            user_id=harness.ids.users[0],
            key="pipeline-request-user-one",
        )
        isolated = await generator(harness, session, store, llm=llm).generate(
            task,
            "generation-worker",
        )
        assert isolated.status is TaskStatus.SUCCEEDED
        assert (
            await session.scalar(select(func.count()).select_from(QuestionRecord))
        ) == 10
        await session.execute(
            update(ExerciseRecord)
            .where(ExerciseRecord.id == task.exercise_id)
            .values(status="abandoned")
        )
        await session.commit()

    duplicate_llm = ScriptedLlmProvider(
        DeterministicLlmProvider(harness.settings),
        lambda feature, messages, number: fixed if feature == "generate" else None,
    )
    async with harness.sessions() as session:
        store, task = await create_and_claim(
            harness,
            session,
            user_id=harness.ids.users[0],
            key="pipeline-request-duplicate",
        )
        duplicate = await generator(
            harness,
            session,
            store,
            llm=duplicate_llm,
        ).generate(
            task,
            "generation-worker",
        )
        assert duplicate.status is TaskStatus.FAILED
        assert (
            await session.scalar(select(func.count()).select_from(QuestionRecord))
        ) == 10
        await session.rollback()
        finished = await store.get_task_for_user(task.id, harness.ids.users[0])
        assert finished.result is not None
        failures = finished.result["failures"]
        assert isinstance(failures, list)
        assert failures[0]["code"] == "GENERATION_DUPLICATE"


@pytest.mark.asyncio
async def test_embedding_failure_degrades_to_exact_dedup_and_persists_without_vector(
    pipeline_harness: PipelineHarness,
) -> None:
    harness = pipeline_harness
    async with harness.sessions() as session:
        store, task = await create_and_claim(
            harness,
            session,
            user_id=harness.ids.users[0],
        )
        outcome = await generator(
            harness,
            session,
            store,
            llm=DeterministicLlmProvider(harness.settings),
            embeddings=FailingEmbeddingProvider(),
        ).generate(task, "generation-worker")
        assert outcome.status is TaskStatus.SUCCEEDED
        questions = list(await session.scalars(select(QuestionRecord)))
        assert len(questions) == 5
        assert all(question.embedding is None for question in questions)
        assert all(question.embedding_model is None for question in questions)
        steps = list(await session.scalars(select(TaskStepRecord)))
        assert len(steps) == 5
        assert all(step.detail["dedup_degraded"] is True for step in steps)
        assert all(step.detail["evidence_count"] == 0 for step in steps)


@pytest.mark.asyncio
async def test_transient_llm_failure_is_recorded_and_retried_with_missing_usage_estimate(
    pipeline_harness: PipelineHarness,
) -> None:
    harness = pipeline_harness
    fixed = fixed_question_json()

    async with harness.sessions() as session:
        store, task = await create_and_claim(
            harness,
            session,
            user_id=harness.ids.users[0],
        )
        def transient_override(
            feature: str,
            messages: tuple[LlmMessage, ...],
            number: int,
        ):
            if feature == "generate" and number == 1:
                return LlmTransientError(
                    "LLM 暂时不可用",
                    input_tokens=5,
                    output_tokens=0,
                )
            if feature == "generate" and number == 2:
                payload = json.loads(fixed)
                digest = hashlib.sha256(
                    messages[-1].content.encode("utf-8")
                ).hexdigest()[:16]
                payload["stem"] = (
                    f"瞬时失败重试情境 {digest} 的 break 用法"
                )
                return LlmResult(
                    text=json.dumps(payload, ensure_ascii=False),
                    model="deepseek-flash",
                    usage=None,
                    latency_ms=5,
                    provider_request_id="estimate-case",
                )
            return None

        llm = ScriptedLlmProvider(
            DeterministicLlmProvider(harness.settings),
            transient_override,
        )
        outcome = await generator(harness, session, store, llm=llm).generate(
            task,
            "generation-worker",
        )
        assert outcome.status is TaskStatus.SUCCEEDED
        usages = list(
            await session.scalars(
                select(ModelUsageRecord)
                .where(ModelUsageRecord.task_id == task.id)
                .order_by(ModelUsageRecord.created_at)
            )
        )
        generate_usages = [row for row in usages if row.feature == "generate"]
        failed_usages = [row for row in generate_usages if row.status == "failed"]
        succeeded_usages = [
            row for row in generate_usages if row.status == "success"
        ]
        assert len(generate_usages) == 10
        assert len(failed_usages) == 5
        assert all(row.input_tokens == 5 for row in failed_usages)
        assert len(succeeded_usages) == 5
        assert all(row.estimated is True for row in succeeded_usages)
        assert all(row.input_tokens > 0 for row in succeeded_usages)
        assert all(row.output_tokens > 0 for row in succeeded_usages)


@pytest.mark.asyncio
async def test_semantic_dedup_rejects_a_different_stem_with_same_primary_embedding(
    pipeline_harness: PipelineHarness,
) -> None:
    harness = pipeline_harness
    fixed = fixed_question_json()
    payload = json.loads(fixed)
    embedding_text = (
        f"{normalize_question_stem(payload['stem'])}|"
        + " ".join(
            f"{option['key']}.{option['text']}" for option in payload["options"]
        )
        + "|loops.break"
    )
    vector = (
        await DeterministicEmbeddingProvider(harness.settings).embed_texts(
            [embedding_text]
        )
    ).vectors[0]

    async with harness.sessions() as session:
        question_id = uuid4()
        session.add(
            QuestionRecord(
                id=question_id,
                subject_id=harness.ids.subject,
                type="single_choice",
                stem="另一道表面不同的题目",
                normalized_stem_hash=hashlib.sha256(b"different-stem").hexdigest(),
                options=payload["options"],
                answer=payload["answer"],
                analysis=payload["analysis"],
                error_cause_hint="循环控制",
                difficulty="basic",
                bloom_level="understand",
                self_assessed_difficulty="basic",
                payload={},
                owner_id=harness.ids.users[0],
                visibility="private",
                source="ai",
                source_model="deepseek-flash",
                quality_score=4.5,
                quality_detail={},
                status="auto_passed",
                version=1,
                embedding=list(vector),
                embedding_model="fake-embedding",
                embedding_dimension=1024,
                is_deleted=False,
                created_by=harness.ids.users[0],
            )
        )
        await session.flush()
        session.add(
            QuestionKnowledgePointRecord(
                question_id=question_id,
                knowledge_point_id=harness.ids.point,
                subject_id=harness.ids.subject,
                is_primary=True,
            )
        )
        await session.commit()

    async with harness.sessions() as session:
        store, task = await create_and_claim(
            harness,
            session,
            user_id=harness.ids.users[0],
            key="pipeline-request-semantic",
        )
        llm = ScriptedLlmProvider(
            DeterministicLlmProvider(harness.settings),
            lambda feature, messages, number: fixed if feature == "generate" else None,
        )
        outcome = await generator(harness, session, store, llm=llm).generate(
            task,
            "generation-worker",
        )
        assert outcome.status is TaskStatus.FAILED
        assert (
            await session.scalar(select(func.count()).select_from(QuestionRecord))
        ) == 1
        step = await session.scalar(
            select(TaskStepRecord).where(TaskStepRecord.task_id == task.id)
        )
        assert step is not None
        assert step.detail["reason"] == "semantic_duplicate"


@pytest.mark.asyncio
async def test_five_question_task_runs_first_alone_then_remaining_with_three_way_limit(
    pipeline_harness: PipelineHarness,
) -> None:
    harness = pipeline_harness
    async with harness.sessions() as session:
        store, task = await create_and_claim(
            harness,
            session,
            user_id=harness.ids.users[0],
            count=5,
        )
        llm = ConcurrencyObservingLlmProvider(
            DeterministicLlmProvider(harness.settings)
        )
        outcome = await generator(harness, session, store, llm=llm).generate(
            task,
            "generation-worker",
        )
        assert outcome.status is TaskStatus.SUCCEEDED
        assert outcome.succeeded == 5
        assert 2 <= llm.max_active_generate <= 3
        seqs = list(
            await session.scalars(
                select(ExerciseItemRecord.seq).order_by(ExerciseItemRecord.seq)
            )
        )
        assert seqs == [1, 2, 3, 4, 5]


@pytest.mark.asyncio
async def test_mixed_objective_question_task_persists_each_type(
    pipeline_harness: PipelineHarness,
) -> None:
    harness = pipeline_harness
    counts = {
        "single_choice": 1,
        "multiple_choice": 1,
        "judge": 1,
        "fill_blank": 1,
        "code_fill": 1,
    }
    async with harness.sessions() as session:
        store, task = await create_and_claim(
            harness,
            session,
            user_id=harness.ids.users[0],
            question_counts=counts,
        )
        llm = DeterministicLlmProvider(harness.settings)
        outcome = await generator(harness, session, store, llm=llm).generate(
            task,
            "generation-worker",
        )

        assert outcome.status is TaskStatus.SUCCEEDED
        assert outcome.succeeded == 5
        assert outcome.failed == 0
        items = list(
            await session.scalars(
                select(ExerciseItemRecord).order_by(ExerciseItemRecord.seq)
            )
        )
        assert [item.snapshot["type"] for item in items] == [
            "single_choice",
            "multiple_choice",
            "judge",
            "fill_blank",
            "code_fill",
        ]
        questions = list(await session.scalars(select(QuestionRecord)))
        assert len(questions) == 5
        assert {question.type for question in questions} == set(counts)
        assert all(
            question.status == QuestionStatus.AUTO_PASSED.value
            for question in questions
        )
        steps = list(await session.scalars(select(TaskStepRecord)))
        assert len(steps) == 5
        assert all(step.status == TaskStepStatus.PASSED.value for step in steps)


@pytest.mark.asyncio
async def test_type_mismatch_retries_and_recovers_when_model_corrects(
    pipeline_harness: PipelineHarness,
) -> None:
    harness = pipeline_harness
    fixed = fixed_question_json()
    async with harness.sessions() as session:
        store, task = await create_and_claim(
            harness,
            session,
            user_id=harness.ids.users[0],
            question_counts={"judge": 5},
        )
        def mismatch_then_recover(
            feature: str,
            messages: tuple[LlmMessage, ...],
            number: int,
        ):
            if feature != "generate":
                return None
            if number == 1:
                return fixed
            if number == 2:
                digest = hashlib.sha256(
                    messages[-1].content.encode("utf-8")
                ).hexdigest()
                return json.dumps(
                    {
                        "type": "judge",
                        "subject_code": "python",
                        "knowledge_point_codes": ["loops.break"],
                        "primary_knowledge_point_code": "loops.break",
                        "difficulty": "basic",
                        "bloom_level": "understand",
                        "stem": (
                            f"判断陈述 {digest}：break 语句可以结束整个循环。"
                        ),
                        "options": [
                            {"key": "正确", "text": "判断为正确"},
                            {"key": "错误", "text": "判断为错误"},
                        ],
                        "answer": {"judge_value": True},
                        "analysis": "break 会立即结束当前循环。",
                        "error_cause_hint": "循环控制",
                        "self_assessed_difficulty": "basic",
                    },
                    ensure_ascii=False,
                )
            return None

        llm = ScriptedLlmProvider(
            DeterministicLlmProvider(harness.settings),
            mismatch_then_recover,
        )
        outcome = await generator(harness, session, store, llm=llm).generate(
            task,
            "generation-worker",
        )

        assert outcome.status is TaskStatus.SUCCEEDED
        assert outcome.succeeded == 5
        questions = list(await session.scalars(select(QuestionRecord)))
        assert {question.type for question in questions} == {"judge"}
        retries = [
            messages
            for feature, messages in llm.calls
            if feature == "generate"
            and "上一版被拒原因：输出题型必须与目标题型一致" in messages[-1].content
        ]
        assert len(retries) == 5


@pytest.mark.asyncio
async def test_type_mismatch_fails_after_three_schema_attempts(
    pipeline_harness: PipelineHarness,
) -> None:
    harness = pipeline_harness
    fixed = fixed_question_json()
    async with harness.sessions() as session:
        store, task = await create_and_claim(
            harness,
            session,
            user_id=harness.ids.users[0],
            question_counts={"judge": 5},
        )
        llm = ScriptedLlmProvider(
            DeterministicLlmProvider(harness.settings),
            lambda feature, messages, number: fixed if feature == "generate" else None,
        )
        outcome = await generator(harness, session, store, llm=llm).generate(
            task,
            "generation-worker",
        )

        assert outcome.status is TaskStatus.FAILED
        assert outcome.succeeded == 0
        assert outcome.failed == 5
        assert len(list(await session.scalars(select(QuestionRecord)))) == 0
        steps = list(await session.scalars(select(TaskStepRecord)))
        assert len(steps) == 5
        assert all(step.gate == "schema" for step in steps)
        assert all(
            step.detail["code"] == "GENERATION_SCHEMA_FAILED" for step in steps
        )
        generate_calls = [
            (feature, messages)
            for feature, messages in llm.calls
            if feature == "generate"
        ]
        assert len(generate_calls) == 15
