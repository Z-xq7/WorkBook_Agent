"""单选题目 RAG 生成、质量闸门与逐题持久化用例。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Awaitable
from dataclasses import dataclass
from typing import TypeVar
from uuid import UUID

from pydantic import ValidationError

from app.application.generation_ports import (
    GenerationPipelineStore,
    GenerationScopeContext,
    GenerationTaskView,
    ModelUsage,
)
from app.application.generation_prompts import (
    GENERATION_PROMPT_VERSION,
    SCORECARD_PROMPT_VERSION,
    SELFCHECK_PROMPT_VERSION,
    GenerationTarget,
    build_generation_messages,
    build_scorecard_messages,
    build_selfcheck_messages,
)
from app.application.knowledge_base_ports import (
    DocumentStore,
    EmbeddingModelMismatch,
    EmbeddingProvider,
    EmbeddingServiceError,
    RetrievalHit,
)
from app.application.llm_ports import (
    LlmMessage,
    LlmPermanentError,
    LlmProvider,
    LlmServiceError,
    LlmTransientError,
)
from app.domain.generation import TaskStage, TaskStatus, TaskStepStatus
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.knowledge_base import validate_embedding_vector
from app.domain.questions import (
    AllowedKnowledgePoint,
    GeneratedQuestion,
    InvalidQuestionValue,
    ScoreCardResult,
    SelfCheckResult,
    normalize_question_stem,
    scorecard_total,
    validate_question_context,
)

logger = logging.getLogger(__name__)

MAX_SCHEMA_ATTEMPTS = 3
MAX_DEDUP_ATTEMPTS = 3
MAX_SELFCHECK_ATTEMPTS = 2
T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class GenerationRuntimeConfig:
    llm_model: str
    embedding_model: str
    embedding_dimension: int
    dedup_threshold: float
    scorecard_threshold: float
    rag_top_k: int
    max_transient_retries: int
    question_timeout_seconds: float
    input_price_yuan_per_million: float
    output_price_yuan_per_million: float


@dataclass(frozen=True, slots=True)
class GenerationOutcome:
    status: TaskStatus
    target: int
    succeeded: int
    failed: int
    question_ids: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class _AcceptedCandidate:
    question: GeneratedQuestion
    embedding: tuple[float, ...] | None
    embedding_model: str | None
    embedding_dimension: int | None
    quality_score: float
    quality_detail: dict[str, object]
    attempts: int
    dedup_degraded: bool
    evidence_count: int


@dataclass(frozen=True, slots=True)
class _RejectedCandidate:
    code: str
    message: str
    gate: str
    attempts: int
    detail: dict[str, object]


@dataclass(frozen=True, slots=True)
class _SolvedTarget:
    target: GenerationTarget
    outcome: _AcceptedCandidate | _RejectedCandidate


class QuestionGenerator:
    def __init__(
        self,
        *,
        store: GenerationPipelineStore,
        documents: DocumentStore,
        embeddings: EmbeddingProvider,
        llm: LlmProvider,
        config: GenerationRuntimeConfig,
    ) -> None:
        self._store = store
        self._documents = documents
        self._embeddings = embeddings
        self._llm = llm
        self._config = config
        self._db_lock = asyncio.Lock()

    async def generate(
        self,
        task: GenerationTaskView,
        worker_id: str,
    ) -> GenerationOutcome:
        scope = await self._db(self._store.load_scope(task))
        targets = self._build_targets(task, scope)
        target_count = len(targets)
        succeeded = 0
        failed = 0
        question_ids: list[UUID] = []
        failures: list[dict[str, object]] = []
        await self._heartbeat(task, worker_id, target_count, 0, 0)

        first = await self._run_with_timeout(task, worker_id, targets[0])
        if isinstance(first.outcome, _AcceptedCandidate):
            question_id = await self._persist(task, worker_id, first)
            question_ids.append(question_id)
            succeeded += 1
        else:
            await self._record_rejection(task, worker_id, first)
            failed += 1
            failures.append(self._failure_summary(first))
        await self._heartbeat(task, worker_id, target_count, succeeded, failed)

        remaining_tasks: list[asyncio.Task[_SolvedTarget]] = []
        if len(targets) > 1:
            semaphore = asyncio.Semaphore(3)

            async def process_remaining(
                target: GenerationTarget,
            ) -> _SolvedTarget:
                async with semaphore:
                    return await self._run_with_timeout(task, worker_id, target)

            remaining_tasks = [
                asyncio.create_task(process_remaining(target))
                for target in targets[1:]
            ]
            try:
                for completed in asyncio.as_completed(remaining_tasks):
                    solved = await completed
                    if isinstance(solved.outcome, _AcceptedCandidate):
                        question_id = await self._persist(
                            task, worker_id, solved
                        )
                        question_ids.append(question_id)
                        succeeded += 1
                    else:
                        await self._record_rejection(
                            task, worker_id, solved
                        )
                        failed += 1
                        failures.append(self._failure_summary(solved))
                    await self._heartbeat(
                        task,
                        worker_id,
                        target_count,
                        succeeded,
                        failed,
                    )
            except BaseException:
                for pending in remaining_tasks:
                    if not pending.done():
                        pending.cancel()
                await asyncio.gather(*remaining_tasks, return_exceptions=True)
                raise

        if succeeded == target_count:
            status = TaskStatus.SUCCEEDED
        elif succeeded > 0:
            status = TaskStatus.PARTIALLY_SUCCEEDED
        else:
            status = TaskStatus.FAILED
        result: dict[str, object] = {
            "exercise_id": str(task.exercise_id),
            "target": target_count,
            "succeeded": succeeded,
            "failed": failed,
            "question_ids": [str(value) for value in question_ids],
            "failures": failures,
            "prompt_versions": {
                "generate": GENERATION_PROMPT_VERSION,
                "selfcheck": SELFCHECK_PROMPT_VERSION,
                "scorecard": SCORECARD_PROMPT_VERSION,
            },
        }
        error_code = None
        error_message = None
        if status is TaskStatus.FAILED and failures:
            first_failure = failures[0]
            raw_code = first_failure.get("code")
            error_code = raw_code if isinstance(raw_code, str) else "GENERATION_FAILED"
            error_message = "所有题目均未通过质量校验"
        elif status is TaskStatus.PARTIALLY_SUCCEEDED:
            error_message = f"成功 {succeeded}/{target_count} 题，其余题目未通过质量校验"
        await self._db(
            self._store.finalize_task(
                task.id,
                worker_id,
                status=status,
                result=result,
                error_code=error_code,
                error_message=error_message,
            )
        )
        logger.info(
            "generation_task_finished task_id=%s worker_id=%s status=%s "
            "target=%d succeeded=%d failed=%d",
            task.id,
            worker_id,
            status.value,
            target_count,
            succeeded,
            failed,
        )
        return GenerationOutcome(
            status=status,
            target=target_count,
            succeeded=succeeded,
            failed=failed,
            question_ids=tuple(question_ids),
        )

    def _build_targets(
        self,
        task: GenerationTaskView,
        scope: GenerationScopeContext,
    ) -> tuple[GenerationTarget, ...]:
        raw_target = task.progress.get("target", 0)
        target_count = (
            raw_target
            if isinstance(raw_target, int) and not isinstance(raw_target, bool)
            else 0
        )
        if target_count <= 0:
            raise ValueError("生成任务目标题量无效")
        raw_difficulty = task.params.get("difficulty", "basic")
        difficulty = Difficulty(str(raw_difficulty))
        raw_blooms = task.params.get("bloom_levels", [])
        requested = (
            tuple(BloomLevel(str(value)) for value in raw_blooms)
            if isinstance(raw_blooms, list)
            else ()
        )
        targets: list[GenerationTarget] = []
        for offset in range(target_count):
            point = scope.points[offset % len(scope.points)]
            bloom_level = next(
                (level for level in requested if level in point.bloom_levels),
                point.bloom_levels[0],
            )
            targets.append(
                GenerationTarget(
                    index=offset + 1,
                    subject_id=scope.subject_id,
                    subject_code=scope.subject_code,
                    primary_point=point,
                    difficulty=difficulty,
                    bloom_level=bloom_level,
                )
            )
        return tuple(targets)

    async def _run_with_timeout(
        self,
        task: GenerationTaskView,
        worker_id: str,
        target: GenerationTarget,
    ) -> _SolvedTarget:
        try:
            async with asyncio.timeout(self._config.question_timeout_seconds):
                outcome = await self._process_target(task, worker_id, target)
        except TimeoutError:
            outcome = _RejectedCandidate(
                code="GENERATION_TIMEOUT",
                message="单题生成超时",
                gate="timeout",
                attempts=0,
                detail={"timeout_seconds": self._config.question_timeout_seconds},
            )
        return _SolvedTarget(target=target, outcome=outcome)

    async def _process_target(
        self,
        task: GenerationTaskView,
        worker_id: str,
        target: GenerationTarget,
    ) -> _AcceptedCandidate | _RejectedCandidate:
        await self._record_step(
            task,
            worker_id,
            target.index,
            TaskStage.RETRIEVING,
            TaskStepStatus.RUNNING,
            None,
            0,
            {},
        )
        evidence, rag_degraded = await self._retrieve_evidence(target)
        await self._record_step(
            task,
            worker_id,
            target.index,
            TaskStage.GENERATING,
            TaskStepStatus.RUNNING,
            None,
            0,
            {"evidence_count": len(evidence), "rag_degraded": rag_degraded},
        )

        schema_remaining = MAX_SCHEMA_ATTEMPTS
        dedup_remaining = MAX_DEDUP_ATTEMPTS
        attempts = 0
        feedback: str | None = None
        question: GeneratedQuestion | None = None
        vector: tuple[float, ...] | None = None
        dedup_degraded = False

        try:
            while True:
                attempts += 1
                messages = build_generation_messages(
                    target,
                    evidence,
                    feedback=feedback,
                )
                text = await self._call_llm(
                    task,
                    feature="generate",
                    messages=messages,
                    temperature=0.7,
                )
                await self._record_step(
                    task,
                    worker_id,
                    target.index,
                    TaskStage.VALIDATING,
                    TaskStepStatus.RUNNING,
                    "schema",
                    attempts,
                    {"prompt_version": GENERATION_PROMPT_VERSION},
                )
                try:
                    parsed = self._parse_question(text)
                    points = {
                        point.code: AllowedKnowledgePoint(
                            code=point.code,
                            difficulty=target.difficulty,
                            bloom_levels=point.bloom_levels,
                        )
                        for point in (target.primary_point,)
                    }
                    validate_question_context(
                        parsed,
                        subject_code=target.subject_code,
                        points=points,
                    )
                except (ValidationError, InvalidQuestionValue, ValueError) as error:
                    schema_remaining -= 1
                    feedback = self._schema_error(error)
                    if schema_remaining == 0:
                        return _RejectedCandidate(
                            code="GENERATION_SCHEMA_FAILED",
                            message="模型输出未通过题目结构校验",
                            gate="schema",
                            attempts=attempts,
                            detail={"reason": feedback},
                        )
                    continue

                question = parsed
                normalized_hash = hashlib.sha256(
                    normalize_question_stem(question.stem).encode("utf-8")
                ).hexdigest()
                exact_duplicate = await self._db(
                    self._store.exact_stem_exists(
                        subject_id=target.subject_id,
                        owner_id=task.user_id,
                        normalized_stem_hash=normalized_hash,
                    )
                )
                if exact_duplicate:
                    dedup_remaining -= 1
                    feedback = "题目与历史题重复，请换一种表述并保持答案正确"
                    if dedup_remaining == 0:
                        return _RejectedCandidate(
                            code="GENERATION_DUPLICATE",
                            message="题目与其他题目重复",
                            gate="dedup",
                            attempts=attempts,
                            detail={"reason": "normalized_stem_duplicate"},
                        )
                    continue

                (
                    vector,
                    embedding_model,
                    embedding_dimension,
                    dedup_degraded,
                ) = await self._embed_candidate(question)
                if vector is not None:
                    assert embedding_model is not None
                    assert embedding_dimension is not None
                    semantic_duplicate = await self._db(
                        self._store.similar_question_exists(
                            subject_id=target.subject_id,
                            owner_id=task.user_id,
                            primary_point_id=target.primary_point.id,
                            query_vector=vector,
                            embedding_model=embedding_model,
                            embedding_dimension=embedding_dimension,
                            threshold=self._config.dedup_threshold,
                        )
                    )
                    if semantic_duplicate:
                        dedup_remaining -= 1
                        feedback = "题目与历史题语义过于接近，请换一种考查情境"
                        if dedup_remaining == 0:
                            return _RejectedCandidate(
                                code="GENERATION_DUPLICATE",
                                message="题目与其他题目重复",
                                gate="dedup",
                                attempts=attempts,
                                detail={"reason": "semantic_duplicate"},
                            )
                        continue
                break

            assert question is not None
            selfcheck_passed = False
            selfcheck_attempts = 0
            while selfcheck_attempts < MAX_SELFCHECK_ATTEMPTS:
                selfcheck_attempts += 1
                await self._record_step(
                    task,
                    worker_id,
                    target.index,
                    TaskStage.VALIDATING,
                    TaskStepStatus.RUNNING,
                    "selfcheck",
                    selfcheck_attempts,
                    {"prompt_version": SELFCHECK_PROMPT_VERSION},
                )
                text = await self._call_llm(
                    task,
                    feature="selfcheck",
                    messages=build_selfcheck_messages(question),
                    temperature=0.0,
                )
                try:
                    selfcheck = SelfCheckResult.model_validate_json(text)
                except ValidationError:
                    continue
                if selfcheck.passed:
                    selfcheck_passed = True
                    break
            if not selfcheck_passed:
                return _RejectedCandidate(
                    code="GENERATION_SELFCHECK_FAILED",
                    message="题目未通过答案自检",
                    gate="selfcheck",
                    attempts=selfcheck_attempts,
                    detail={"attempts": selfcheck_attempts},
                )

            await self._record_step(
                task,
                worker_id,
                target.index,
                TaskStage.VALIDATING,
                TaskStepStatus.RUNNING,
                "scorecard",
                1,
                {"prompt_version": SCORECARD_PROMPT_VERSION},
            )
            score_text = await self._call_llm(
                task,
                feature="scorecard",
                messages=build_scorecard_messages(question),
                temperature=0.0,
            )
            try:
                scorecard = ScoreCardResult.model_validate_json(score_text)
            except ValidationError:
                return _RejectedCandidate(
                    code="GENERATION_SCORECARD_FAILED",
                    message="质量评分响应格式无效",
                    gate="scorecard",
                    attempts=1,
                    detail={"reason": "invalid_scorecard_payload"},
                )
            quality_score = scorecard_total(scorecard)
            if quality_score < self._config.scorecard_threshold:
                return _RejectedCandidate(
                    code="GENERATION_SCORECARD_FAILED",
                    message="题目质量评分未达到阈值",
                    gate="scorecard",
                    attempts=1,
                    detail={"score": quality_score},
                )
            return _AcceptedCandidate(
                question=question,
                embedding=vector,
                embedding_model=(
                    self._config.embedding_model if vector is not None else None
                ),
                embedding_dimension=(
                    self._config.embedding_dimension if vector is not None else None
                ),
                quality_score=quality_score,
                quality_detail={
                    "scores": scorecard.scores.model_dump(),
                    "total": quality_score,
                    "selfcheck": selfcheck.model_dump(),
                },
                attempts=attempts + selfcheck_attempts,
                dedup_degraded=dedup_degraded,
                evidence_count=len(evidence),
            )
        except LlmServiceError as error:
            return _RejectedCandidate(
                code=error.code,
                message=self._llm_failure_message(error),
                gate="llm",
                attempts=attempts,
                detail={},
            )

    async def _retrieve_evidence(
        self,
        target: GenerationTarget,
    ) -> tuple[tuple[RetrievalHit, ...], bool]:
        query = (
            f"{target.primary_point.name} {target.primary_point.code} "
            f"{target.bloom_level.value}"
        )
        try:
            batch = await self._embeddings.embed_texts([query])
        except EmbeddingServiceError:
            return (), True
        if (
            batch.model != self._config.embedding_model
            or batch.dimension != self._config.embedding_dimension
            or len(batch.vectors) != 1
        ):
            return (), True
        try:
            query_vector = validate_embedding_vector(
                list(batch.vectors[0]),
                self._config.embedding_dimension,
            )
        except ValueError:
            return (), True
        try:
            evidence = await self._db(
                self._documents.retrieve_chunks(
                    subject_id=target.subject_id,
                    chapter_id=None,
                    knowledge_point_ids=(target.primary_point.id,),
                    query_vector=query_vector,
                    embedding_model=self._config.embedding_model,
                    embedding_dimension=self._config.embedding_dimension,
                    top_k=self._config.rag_top_k,
                    min_similarity=0.0,
                )
            )
        except EmbeddingModelMismatch:
            return (), True
        return evidence, False

    async def _embed_candidate(
        self,
        question: GeneratedQuestion,
    ) -> tuple[
        tuple[float, ...] | None,
        str | None,
        int | None,
        bool,
    ]:
        text = self._embedding_text(question)
        try:
            batch = await self._embeddings.embed_texts([text])
        except EmbeddingServiceError:
            return None, None, None, True
        if (
            batch.model != self._config.embedding_model
            or batch.dimension != self._config.embedding_dimension
            or len(batch.vectors) != 1
        ):
            return None, None, None, True
        try:
            vector = validate_embedding_vector(
                list(batch.vectors[0]),
                self._config.embedding_dimension,
            )
        except ValueError:
            return None, None, None, True
        return (
            vector,
            self._config.embedding_model,
            self._config.embedding_dimension,
            False,
        )

    async def _call_llm(
        self,
        task: GenerationTaskView,
        *,
        feature: str,
        messages: tuple[LlmMessage, ...],
        temperature: float,
    ) -> str:
        retries = 0
        while True:
            started = time.perf_counter()
            try:
                result = await self._llm.chat(
                    feature=feature,
                    messages=messages,
                    temperature=temperature,
                    response_format={"type": "json_object"},
                    timeout_seconds=self._config.question_timeout_seconds,
                )
            except LlmServiceError as error:
                latency_ms = round((time.perf_counter() - started) * 1000)
                await self._record_usage(
                    task,
                    feature=feature,
                    input_tokens=error.input_tokens,
                    output_tokens=error.output_tokens,
                    cached_input_tokens=error.cached_input_tokens,
                    estimated=True,
                    latency_ms=latency_ms,
                    status="failed",
                    error_code=error.code,
                )
                if (
                    isinstance(error, LlmTransientError)
                    and retries < self._config.max_transient_retries
                ):
                    retries += 1
                    continue
                raise

            estimated = result.usage is None
            input_tokens = (
                max(1, sum(len(message.content) for message in messages) // 4)
                if result.usage is None
                else result.usage.input_tokens
            )
            output_tokens = (
                max(1, len(result.text) // 4)
                if result.usage is None
                else result.usage.output_tokens
            )
            cached_tokens = (
                0
                if result.usage is None
                else result.usage.cached_input_tokens
            )
            await self._record_usage(
                task,
                feature=feature,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_input_tokens=cached_tokens,
                estimated=estimated,
                latency_ms=result.latency_ms,
                status="success",
                error_code=None,
            )
            return result.text

    async def _record_usage(
        self,
        task: GenerationTaskView,
        *,
        feature: str,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int,
        estimated: bool,
        latency_ms: int,
        status: str,
        error_code: str | None,
    ) -> None:
        cost = (
            input_tokens
            / 1_000_000
            * self._config.input_price_yuan_per_million
            + output_tokens
            / 1_000_000
            * self._config.output_price_yuan_per_million
        )
        usage = ModelUsage(
            user_id=task.user_id,
            task_id=task.id,
            feature=feature,
            model=self._config.llm_model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
            estimated=estimated,
            cost_yuan=cost,
            latency_ms=latency_ms,
            status="success" if status == "success" else "failed",
            error_code=error_code,
        )
        await self._db(self._store.record_usage(usage))

    async def _persist(
        self,
        task: GenerationTaskView,
        worker_id: str,
        solved: _SolvedTarget,
    ) -> UUID:
        accepted = solved.outcome
        assert isinstance(accepted, _AcceptedCandidate)
        return await self._db(
            self._store.persist_accepted_question(
                task.id,
                worker_id,
                user_id=task.user_id,
                subject_id=solved.target.subject_id,
                primary_knowledge_point_id=solved.target.primary_point.id,
                question_index=solved.target.index,
                question=accepted.question,
                embedding=accepted.embedding,
                embedding_model=accepted.embedding_model,
                embedding_dimension=accepted.embedding_dimension,
                quality_score=accepted.quality_score,
                quality_detail=accepted.quality_detail,
                source_model=self._config.llm_model,
                attempt=accepted.attempts,
                step_detail={
                    "dedup_degraded": accepted.dedup_degraded,
                    "evidence_count": accepted.evidence_count,
                    "quality_score": accepted.quality_score,
                },
            )
        )

    async def _record_rejection(
        self,
        task: GenerationTaskView,
        worker_id: str,
        solved: _SolvedTarget,
    ) -> None:
        rejected = solved.outcome
        assert isinstance(rejected, _RejectedCandidate)
        status = (
            TaskStepStatus.REJECTED
            if rejected.code
            in {
                "GENERATION_SCHEMA_FAILED",
                "GENERATION_DUPLICATE",
                "GENERATION_SELFCHECK_FAILED",
                "GENERATION_SCORECARD_FAILED",
            }
            else TaskStepStatus.FAILED
        )
        await self._record_step(
            task,
            worker_id,
            solved.target.index,
            TaskStage.VALIDATING,
            status,
            rejected.gate,
            rejected.attempts,
            {
                "code": rejected.code,
                **rejected.detail,
            },
        )

    async def _heartbeat(
        self,
        task: GenerationTaskView,
        worker_id: str,
        target: int,
        succeeded: int,
        failed: int,
    ) -> None:
        await self._db(
            self._store.heartbeat(
                task.id,
                worker_id,
                {
                    "stage": TaskStage.GENERATING.value,
                    "target": target,
                    "succeeded": succeeded,
                    "failed": failed,
                },
            )
        )

    async def _record_step(
        self,
        task: GenerationTaskView,
        worker_id: str,
        question_index: int,
        stage: TaskStage,
        status: TaskStepStatus,
        gate: str | None,
        attempt: int,
        detail: dict[str, object],
    ) -> None:
        await self._db(
            self._store.record_step(
                task.id,
                worker_id,
                question_index=question_index,
                stage=stage,
                status=status,
                gate=gate,
                attempt=attempt,
                detail=detail,
            )
        )

    async def _db(self, awaitable: Awaitable[T]) -> T:
        async with self._db_lock:
            return await awaitable

    @staticmethod
    def _parse_question(text: str) -> GeneratedQuestion:
        payload = json.loads(text)
        if not isinstance(payload, dict):
            raise ValueError("模型输出必须是 JSON 对象")
        return GeneratedQuestion.model_validate(payload)

    @staticmethod
    def _schema_error(
        error: ValidationError | InvalidQuestionValue | ValueError,
    ) -> str:
        if isinstance(error, ValidationError):
            messages: list[str] = []
            for item in error.errors()[:3]:
                location = ".".join(str(part) for part in item["loc"])
                messages.append(f"{location}: {item['msg']}")
            return "；".join(messages)[:300]
        if isinstance(error, InvalidQuestionValue):
            return error.message[:300]
        return str(error)[:300] or "题目 JSON 无法解析"

    @staticmethod
    def _embedding_text(question: GeneratedQuestion) -> str:
        options = " ".join(
            f"{option.key}.{option.text}" for option in question.options
        )
        return (
            f"{normalize_question_stem(question.stem)}|{options}|"
            f"{question.primary_knowledge_point_code}"
        )

    @staticmethod
    def _llm_failure_message(error: LlmServiceError) -> str:
        message = str(error).strip()
        if message:
            return message
        if isinstance(error, LlmPermanentError):
            return "LLM 配置或请求无效"
        return "LLM 服务暂时不可用"

    @staticmethod
    def _failure_summary(solved: _SolvedTarget) -> dict[str, object]:
        rejected = solved.outcome
        assert isinstance(rejected, _RejectedCandidate)
        return {
            "index": solved.target.index,
            "code": rejected.code,
            "message": rejected.message,
        }
