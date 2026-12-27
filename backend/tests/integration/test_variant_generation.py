from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.generation_ports import GenerationTaskView
from app.application.generation_worker import run_generation_worker
from app.application.llm_ports import LlmMessage, LlmResult
from app.application.question_generation import (
    GenerationRuntimeConfig,
    QuestionGenerator,
)
from app.application.variant_ports import CreateVariantTaskCommand
from app.application.variant_task_service import VariantTaskService
from app.core.config import Settings
from app.core.db import create_engine, create_session_factory
from app.domain.generation import TaskStatus
from app.domain.questions import QuestionType
from app.domain.variant import VariantCause
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.db import UserRecord
from app.infrastructure.deterministic_embeddings import DeterministicEmbeddingProvider
from app.infrastructure.deterministic_llm import DeterministicLlmProvider
from app.infrastructure.generation_models import GenerationTaskRecord, TaskStepRecord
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
from app.infrastructure.wrong_review_models import WrongQuestionRecord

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
class VariantIds:
    user: UUID
    subject: UUID
    point: UUID


@dataclass(frozen=True)
class VariantHarness:
    sessions: object
    settings: Settings
    ids: VariantIds


@pytest.fixture
async def variant_harness(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[VariantHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={
            "database_url": test_database_url,
            "embedding_provider": "deterministic_fake",
            "embedding_model": "fake-embedding",
            "embedding_dimension": 1024,
            "llm_provider": "deterministic_fake",
            "llm_model": "deepseek-flash",
        }
    )
    engine = create_engine(settings)
    sessions = create_session_factory(engine)
    user_id, subject_id, chapter_id, point_id = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    async with sessions() as session:
        session.add(
            UserRecord(
                id=user_id,
                login="variant-pipeline@example.com",
                password_hash="not-used",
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
        yield VariantHarness(
            sessions=sessions,
            settings=settings,
            ids=VariantIds(user=user_id, subject=subject_id, point=point_id),
        )
    finally:
        await engine.dispose()


def source_shape(question_type: QuestionType) -> tuple[list[dict[str, str]], dict[str, object]]:
    if question_type is QuestionType.SINGLE_CHOICE:
        return (
            [
                {"key": "A", "text": "立即结束循环"},
                {"key": "B", "text": "跳过本次循环"},
                {"key": "C", "text": "定义函数"},
                {"key": "D", "text": "创建列表"},
            ],
            {"correct_keys": ["A"]},
        )
    if question_type is QuestionType.MULTIPLE_CHOICE:
        return (
            [
                {"key": "A", "text": "剩余 2"},
                {"key": "B", "text": "剩余 4"},
                {"key": "C", "text": "剩余 3"},
                {"key": "D", "text": "剩余 1"},
            ],
            {"correct_keys": ["A", "B"]},
        )
    if question_type is QuestionType.JUDGE:
        return (
            [{"key": "正确", "text": "正确"}, {"key": "错误", "text": "错误"}],
            {"judge_value": True},
        )
    if question_type in {QuestionType.SHORT_ANSWER, QuestionType.CODING}:
        return (
            [],
            {
                "reference_points": ["要点一", "要点二", "要点三"],
                "reference_answer": "原题参考答案内容。",
            },
        )
    return ([], {"blank_answers": [["1"], ["4"]]})


async def seed_wrong(
    harness: VariantHarness,
    session: AsyncSession,
    question_type: QuestionType,
) -> UUID:
    options, answer = source_shape(question_type)
    question_id, exercise_id, item_id, answer_id = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    now = datetime.now(UTC)
    snapshot: dict[str, object] = {
        "type": question_type.value,
        "stem": "原题：循环中的 break 会做什么？",
        "options": options,
        "answer": answer,
        "analysis": "break 会立即结束当前循环。",
        "difficulty": "intermediate",
        "bloom_level": "understand",
        "knowledge_point_codes": ["loops.break"],
        "primary_knowledge_point_code": "loops.break",
    }
    session.add(
        QuestionRecord(
            id=question_id,
            subject_id=harness.ids.subject,
            type=question_type.value,
            stem=str(snapshot["stem"]),
            normalized_stem_hash=hashlib.sha256(
                str(snapshot["stem"]).encode()
            ).hexdigest(),
            options=options,
            answer=answer,
            analysis=str(snapshot["analysis"]),
            error_cause_hint="概念理解",
            difficulty="intermediate",
            bloom_level="understand",
            self_assessed_difficulty="intermediate",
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
            created_at=now,
            updated_at=now,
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
            correct_count=0,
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
            snapshot=snapshot,
            seq=1,
            answer={"keys": []},
            is_correct=False,
        )
    )
    await session.flush()
    session.add(
        AnswerRecord(
            id=answer_id,
            user_id=harness.ids.user,
            question_id=question_id,
            exercise_item_id=item_id,
            answer={"keys": []},
            is_correct=False,
            score=Decimal("0"),
            error_cause=None,
            difficulty="intermediate",
            bloom_level="understand",
            attribution=None,
            is_review=False,
            duration_ms=None,
            created_at=now,
        )
    )
    await session.flush()
    wrong = WrongQuestionRecord(
        id=uuid4(),
        user_id=harness.ids.user,
        question_id=question_id,
        last_exercise_item_id=item_id,
        last_answer_record_id=answer_id,
        wrong_count=1,
        error_cause="concept",
        interval_round=0,
        consecutive_correct=0,
        status="active",
        is_favorite=False,
        last_wrong_at=now,
        created_at=now,
        updated_at=now,
    )
    session.add(wrong)
    await session.commit()
    return wrong.id


async def create_variant_task(
    harness: VariantHarness,
    session: AsyncSession,
    wrong_id: UUID,
    *,
    cause: VariantCause,
    count: int | None = None,
    key: str = "variant-pipeline-key-01",
) -> tuple[SqlAlchemyGenerationTaskStore, GenerationTaskView]:
    store = SqlAlchemyGenerationTaskStore(session)
    service = VariantTaskService(
        store=store,
        model="deepseek-flash",
        global_limit=5,
    )
    await service.create(
        user_id=harness.ids.user,
        idempotency_key=key,
        command=CreateVariantTaskCommand(
            wrong_id=wrong_id,
            error_cause=cause,
            count=count,
        ),
    )
    claimed = await store.claim_task(
        "variant-worker",
        global_limit=5,
        timeout_seconds=90,
    )
    assert claimed is not None
    return store, claimed


def make_generator(
    harness: VariantHarness,
    session: AsyncSession,
    store: SqlAlchemyGenerationTaskStore,
    llm,
) -> QuestionGenerator:
    return QuestionGenerator(
        store=store,
        documents=SqlAlchemyDocumentStore(session),
        embeddings=DeterministicEmbeddingProvider(harness.settings),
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


class RecordingLlm:
    def __init__(self, fallback: DeterministicLlmProvider) -> None:
        self.fallback = fallback
        self.calls: list[tuple[str, tuple[LlmMessage, ...]]] = []

    async def chat(self, **kwargs):
        self.calls.append((kwargs["feature"], kwargs["messages"]))
        return await self.fallback.chat(**kwargs)

    async def close(self) -> None:
        await self.fallback.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("question_type", list(QuestionType))
async def test_variant_pipeline_persists_same_type_child_with_parent(
    variant_harness: VariantHarness,
    question_type: QuestionType,
) -> None:
    harness = variant_harness
    async with harness.sessions() as session:
        wrong_id = await seed_wrong(harness, session, question_type)
        store, task = await create_variant_task(
            harness,
            session,
            wrong_id,
            cause=VariantCause.CONCEPT,
            count=1,
        )
        llm = RecordingLlm(DeterministicLlmProvider(harness.settings))
        outcome = await make_generator(harness, session, store, llm).generate(
            task,
            "variant-worker",
        )

        assert outcome.status is TaskStatus.SUCCEEDED
        assert outcome.succeeded == 1
        question = await session.scalar(
            select(QuestionRecord).where(
                QuestionRecord.id == outcome.question_ids[0]
            )
        )
        assert question is not None
        assert question.type == question_type.value
        assert question.parent_question_id is not None
        assert question.status == "auto_passed"
        assert question.visibility == "private"
        assert question.owner_id == harness.ids.user
        task_record = await session.get(GenerationTaskRecord, task.id)
        assert task_record is not None
        assert task_record.status == TaskStatus.SUCCEEDED.value
        assert task_record.result is not None
        assert task_record.result["prompt_versions"]["generate"] == "variant.v2"
        generate_prompt = next(
            messages[1].content
            for feature, messages in llm.calls
            if feature == "variant"
        )
        assert "variant.v2" in generate_prompt
        assert f"目标题型: {question_type.value}" in generate_prompt
        assert "变式策略: context_change" in generate_prompt


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("cause", "expected_count", "marker"),
    [
        (VariantCause.REVIEW, 1, "structure_harden"),
        (VariantCause.CALCULATION, 1, "data_replace"),
        (VariantCause.METHOD, 2, "scaffold"),
    ],
)
async def test_variant_pipeline_applies_strategy_and_method_step_order(
    variant_harness: VariantHarness,
    cause: VariantCause,
    expected_count: int,
    marker: str,
) -> None:
    harness = variant_harness
    async with harness.sessions() as session:
        wrong_id = await seed_wrong(harness, session, QuestionType.SINGLE_CHOICE)
        count = None if cause is VariantCause.METHOD else expected_count
        store, task = await create_variant_task(
            harness,
            session,
            wrong_id,
            cause=cause,
            count=count,
        )
        llm = RecordingLlm(DeterministicLlmProvider(harness.settings))
        outcome = await make_generator(harness, session, store, llm).generate(
            task,
            "variant-worker",
        )

        assert outcome.succeeded == expected_count
        prompts = [
            messages[1].content
            for feature, messages in llm.calls
            if feature == "variant"
        ]
        assert len(prompts) == expected_count
        assert all(marker in prompt for prompt in prompts)
        if cause is VariantCause.METHOD:
            assert "引导步骤: 1 foundation" in prompts[0]
            assert "difficulty: basic" in prompts[0]
            assert "引导步骤: 2 standard" in prompts[1]
            assert "difficulty: intermediate" in prompts[1]


@pytest.mark.asyncio
async def test_variant_pipeline_serializes_siblings_for_intra_batch_dedup(
    variant_harness: VariantHarness,
) -> None:
    harness = variant_harness

    class DuplicateSecondProvider:
        def __init__(self) -> None:
            self.fallback = DeterministicLlmProvider(harness.settings)
            self.first: dict[str, object] | None = None
            self.second_attempts = 0

        async def chat(self, **kwargs):
            result = await self.fallback.chat(**kwargs)
            if kwargs["feature"] != "variant":
                return result
            content = kwargs["messages"][1].content
            index_match = re.search(
                r"^question_index:\s*(\d+)$",
                content,
                re.MULTILINE,
            )
            index = int(index_match.group(1)) if index_match else 1
            payload = json.loads(result.text)
            if index == 1:
                self.first = payload
            elif self.first is not None and self.second_attempts == 0:
                self.second_attempts += 1
                payload = dict(self.first)
            return LlmResult(
                text=json.dumps(payload, ensure_ascii=False),
                model=result.model,
                usage=result.usage,
                latency_ms=result.latency_ms,
                provider_request_id=result.provider_request_id,
            )

        async def close(self) -> None:
            await self.fallback.close()

    async with harness.sessions() as session:
        wrong_id = await seed_wrong(harness, session, QuestionType.SINGLE_CHOICE)
        store, task = await create_variant_task(
            harness,
            session,
            wrong_id,
            cause=VariantCause.CONCEPT,
            count=2,
        )
        llm = DuplicateSecondProvider()
        outcome = await make_generator(harness, session, store, llm).generate(
            task,
            "variant-worker",
        )
        assert outcome.succeeded == 2
        questions = list(
            await session.scalars(
                select(QuestionRecord).where(
                    QuestionRecord.id.in_(outcome.question_ids)
                )
            )
        )
        assert len({question.stem for question in questions}) == 2
        assert llm.second_attempts == 1
        steps = list(
            await session.scalars(
                select(TaskStepRecord).where(
                    TaskStepRecord.task_id == task.id,
                    TaskStepRecord.question_index == 2,
                )
            )
        )
        assert len(steps) == 1
        assert steps[0].attempt >= 3


@pytest.mark.asyncio
async def test_variant_worker_stops_after_source_is_suspended_between_siblings(
    variant_harness: VariantHarness,
) -> None:
    harness = variant_harness

    class SuspendOnSecondVariantProvider:
        def __init__(self) -> None:
            self.fallback = DeterministicLlmProvider(harness.settings)
            self.suspended = False

        async def chat(self, **kwargs):
            if (
                kwargs["feature"] == "variant"
                and "question_index: 2" in kwargs["messages"][1].content
                and not self.suspended
            ):
                async with harness.sessions() as session:
                    question = await session.scalar(
                        select(QuestionRecord).where(
                            QuestionRecord.owner_id == harness.ids.user,
                            QuestionRecord.stem == "原题：循环中的 break 会做什么？",
                        )
                    )
                    assert question is not None
                    question.status = "suspended"
                    await session.commit()
                self.suspended = True
            return await self.fallback.chat(**kwargs)

        async def close(self) -> None:
            await self.fallback.close()

    async with harness.sessions() as session:
        wrong_id = await seed_wrong(harness, session, QuestionType.SINGLE_CHOICE)
        store = SqlAlchemyGenerationTaskStore(session)
        service = VariantTaskService(
            store=store,
            model="deepseek-flash",
            global_limit=5,
        )
        created = await service.create(
            user_id=harness.ids.user,
            idempotency_key="variant-source-stop-key-01",
            command=CreateVariantTaskCommand(
                wrong_id=wrong_id,
                error_cause=VariantCause.METHOD,
                count=None,
            ),
        )

    stop = asyncio.Event()
    llm = SuspendOnSecondVariantProvider()
    worker = asyncio.create_task(
        run_generation_worker(
            harness.settings,
            stop,
            worker_id="variant-worker",
            poll_interval=0.01,
            heartbeat_interval=0.05,
            llm_provider=llm,
            embeddings=DeterministicEmbeddingProvider(harness.settings),
        )
    )
    task_record = None
    try:
        for _ in range(200):
            async with harness.sessions() as observer:
                task_record = await observer.get(
                    GenerationTaskRecord,
                    created.task_id,
                )
                if task_record is not None and task_record.status in {
                    "succeeded",
                    "partially_succeeded",
                    "failed",
                    "cancelled",
                }:
                    break
            await asyncio.sleep(0.01)
    finally:
        stop.set()
        await worker

    assert task_record is not None
    assert task_record.status == "partially_succeeded"
    assert task_record.error_code == "VARIANT_SOURCE_UNAVAILABLE"
    assert task_record.progress["succeeded"] == 1
    async with harness.sessions() as observer:
        children = list(
            await observer.scalars(
                select(QuestionRecord).where(
                    QuestionRecord.parent_question_id.is_not(None)
                )
            )
        )
        assert len(children) == 1
