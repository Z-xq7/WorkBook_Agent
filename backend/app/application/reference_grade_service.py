"""简答题与代码编写题的 AI 参考评分服务。"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Mapping, Sequence
from typing import Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.generation_ports import ModelUsage
from app.application.knowledge_base_ports import (
    EmbeddingProvider,
    EmbeddingServiceError,
    EmbeddingUsage,
)
from app.application.llm_ports import (
    LlmProvider,
    LlmServiceError,
)
from app.application.model_gateway import resolve_generation_llm
from app.application.reference_grade_prompts import (
    REFERENCE_GRADE_PROMPT_VERSION,
    build_reference_grade_messages,
)
from app.core.config import Settings
from app.domain.model_settings import (
    CustomModelUnavailable,
    ModelSettingsInvalid,
)
from app.domain.questions import QuestionType
from app.domain.reference_grade import (
    InvalidReferenceGradeOutput,
    ReferenceGradeOutcome,
    ReferencePointHit,
    compute_point_hits,
    parse_reference_grade_output,
)
from app.infrastructure.embedding_providers import create_embedding_provider
from app.infrastructure.generation_store import SqlAlchemyGenerationTaskStore
from app.infrastructure.knowledge_base_store import SqlAlchemyDocumentStore
from app.infrastructure.llm_providers import create_llm_provider

logger = logging.getLogger(__name__)

REFERENCE_GRADE_UNAVAILABLE_MESSAGE = "AI 参考评分暂时不可用，请稍后重试"
MAX_LLM_ATTEMPTS = 2


class ReferenceGradeUnavailable(Exception):
    code = "REFERENCE_GRADE_UNAVAILABLE"

    def __init__(self, message: str = REFERENCE_GRADE_UNAVAILABLE_MESSAGE) -> None:
        super().__init__(message)
        self.message = message


class ReferenceGradeSnapshotInvalid(ValueError):
    """题目快照缺少参考评分所需字段。"""


def extract_reference_snapshot(
    snapshot: Mapping[str, object],
) -> tuple[QuestionType, str, str, tuple[str, ...]]:
    raw_type = str(snapshot.get("type", ""))
    try:
        question_type = QuestionType(raw_type)
    except ValueError as error:
        raise ReferenceGradeSnapshotInvalid("不支持参考评分的题型") from error
    if question_type not in {
        QuestionType.SHORT_ANSWER,
        QuestionType.CODING,
    }:
        raise ReferenceGradeSnapshotInvalid("不支持参考评分的题型")
    stem = snapshot.get("stem")
    answer = snapshot.get("answer")
    if not isinstance(stem, str) or not stem.strip():
        raise ReferenceGradeSnapshotInvalid("题目快照缺少题干")
    if not isinstance(answer, Mapping):
        raise ReferenceGradeSnapshotInvalid("题目快照缺少参考答案")
    raw_points = answer.get("reference_points")
    reference_answer = answer.get("reference_answer")
    if not isinstance(raw_points, Sequence) or isinstance(raw_points, (str, bytes)):
        raise ReferenceGradeSnapshotInvalid("题目快照缺少参考要点")
    points = tuple(
        str(point).strip() for point in raw_points if str(point).strip()
    )
    if len(points) < 3 or len(points) > 5:
        raise ReferenceGradeSnapshotInvalid("题目快照参考要点数量无效")
    if not isinstance(reference_answer, str) or not reference_answer.strip():
        raise ReferenceGradeSnapshotInvalid("题目快照缺少参考答案")
    return question_type, stem, reference_answer.strip(), points


class ReferenceGradeService:
    """调用 Embedding 要点比对与 LLM 参考评分，不执行代码。"""

    def __init__(
        self,
        *,
        settings: Settings,
        sessions: async_sessionmaker[AsyncSession],
        embeddings: EmbeddingProvider | None = None,
        shared_llm: LlmProvider | None = None,
    ) -> None:
        self._settings = settings
        self._sessions = sessions
        self._embeddings = embeddings
        self._shared_llm = shared_llm

    async def grade(
        self,
        *,
        user_id: UUID,
        snapshot: Mapping[str, object],
        student_text: str,
    ) -> ReferenceGradeOutcome:
        question_type, stem, reference_answer, points = extract_reference_snapshot(
            snapshot
        )
        if not student_text.strip():
            return ReferenceGradeOutcome(
                score=0,
                reason="未作答",
                points=tuple(
                    ReferencePointHit(text=point, hit=False, similarity=0.0)
                    for point in points
                ),
                model=None,
                prompt_version=None,
            )

        hits = await self._compare_points(points, student_text)
        return await self._score_with_llm(
            user_id=user_id,
            question_type=question_type,
            stem=stem,
            reference_answer=reference_answer,
            hits=hits,
            student_text=student_text,
        )

    async def _compare_points(
        self,
        points: tuple[str, ...],
        student_text: str,
    ) -> tuple[ReferencePointHit, ...]:
        own_embeddings = self._embeddings is None
        embeddings = self._embeddings
        if embeddings is None:
            embeddings = await asyncio.to_thread(
                create_embedding_provider, self._settings
            )
        started = time.perf_counter()
        try:
            batch = await embeddings.embed_texts([student_text, *points])
            latency_ms = round((time.perf_counter() - started) * 1000)
            vectors = list(batch.vectors)
            if len(vectors) != len(points) + 1:
                raise ValueError("Embedding 返回向量数量不正确")
            hits = compute_point_hits(
                vectors[0],
                vectors[1:],
                points,
                threshold=self._settings.reference_point_hit_threshold,
            )
            await self._record_embedding_usage(
                EmbeddingUsage(
                    feature="reference_grade",
                    model=batch.model,
                    dimension=batch.dimension,
                    prompt_tokens=batch.prompt_tokens,
                    cost_yuan=batch.cost_yuan,
                    latency_ms=latency_ms,
                    success=True,
                    error_code=None,
                    document_id=None,
                    job_id=None,
                )
            )
            return hits
        except (EmbeddingServiceError, ValueError) as error:
            await self._record_embedding_usage(
                EmbeddingUsage(
                    feature="reference_grade",
                    model=self._settings.embedding_model,
                    dimension=self._settings.embedding_dimension,
                    prompt_tokens=0,
                    cost_yuan=0.0,
                    latency_ms=round((time.perf_counter() - started) * 1000),
                    success=False,
                    error_code=getattr(error, "code", "EMBEDDING_FAILED"),
                    document_id=None,
                    job_id=None,
                )
            )
            logger.warning(
                "reference_grade_embedding_failed error_type=%s",
                type(error).__name__,
            )
            raise ReferenceGradeUnavailable() from error
        except Exception as error:
            logger.warning(
                "reference_grade_embedding_failed error_type=%s",
                type(error).__name__,
            )
            raise ReferenceGradeUnavailable() from error
        finally:
            if own_embeddings:
                await embeddings.close()

    async def _score_with_llm(
        self,
        *,
        user_id: UUID,
        question_type: QuestionType,
        stem: str,
        reference_answer: str,
        hits: tuple[ReferencePointHit, ...],
        student_text: str,
    ) -> ReferenceGradeOutcome:
        own_shared = self._shared_llm is None
        shared = self._shared_llm
        if shared is None:
            shared = await asyncio.to_thread(create_llm_provider, self._settings)
        resolved = None
        try:
            try:
                resolved = await resolve_generation_llm(
                    settings=self._settings,
                    sessions=self._sessions,
                    user_id=user_id,
                    shared_llm=shared,
                )
            except (CustomModelUnavailable, ModelSettingsInvalid) as error:
                raise ReferenceGradeUnavailable() from error

            messages = build_reference_grade_messages(
                question_type=question_type,
                stem=stem,
                reference_answer=reference_answer,
                points=hits,
                student_text=student_text,
            )
            last_error: Exception | None = None
            for _attempt in range(MAX_LLM_ATTEMPTS):
                started = time.perf_counter()
                try:
                    result = await resolved.provider.chat(
                        feature="reference_grade",
                        messages=messages,
                        temperature=0.0,
                        response_format={"type": "json_object"},
                        timeout_seconds=self._settings.reference_grade_timeout_seconds,
                    )
                except LlmServiceError as error:
                    await self._record_llm_usage(
                        user_id=user_id,
                        resolved_model=resolved.model,
                        model_source=resolved.source.value,
                        input_tokens=error.input_tokens,
                        output_tokens=error.output_tokens,
                        cached_input_tokens=error.cached_input_tokens,
                        estimated=True,
                        input_price=resolved.input_price_yuan_per_million,
                        output_price=resolved.output_price_yuan_per_million,
                        latency_ms=round((time.perf_counter() - started) * 1000),
                        status="failed",
                        error_code=error.code,
                    )
                    last_error = error
                    break
                estimated = result.usage is None
                usage = result.usage
                input_tokens = (
                    max(
                        1,
                        sum(len(message.content) for message in messages) // 4,
                    )
                    if usage is None
                    else usage.input_tokens
                )
                output_tokens = (
                    max(1, len(result.text) // 4)
                    if usage is None
                    else usage.output_tokens
                )
                cached_tokens = 0 if usage is None else usage.cached_input_tokens
                await self._record_llm_usage(
                    user_id=user_id,
                    resolved_model=resolved.model,
                    model_source=resolved.source.value,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cached_input_tokens=cached_tokens,
                    estimated=estimated,
                    input_price=resolved.input_price_yuan_per_million,
                    output_price=resolved.output_price_yuan_per_million,
                    latency_ms=round((time.perf_counter() - started) * 1000),
                    status="success",
                    error_code=None,
                )
                try:
                    parsed = parse_reference_grade_output(result.text)
                except InvalidReferenceGradeOutput as error:
                    last_error = error
                    continue
                return ReferenceGradeOutcome(
                    score=parsed.score,
                    reason=parsed.reason,
                    points=hits,
                    model=resolved.model,
                    prompt_version=REFERENCE_GRADE_PROMPT_VERSION,
                )
            logger.warning(
                "reference_grade_llm_failed error_type=%s",
                type(last_error).__name__ if last_error is not None else "unknown",
            )
            raise ReferenceGradeUnavailable()
        finally:
            if resolved is not None:
                await resolved.close()
            if own_shared:
                await shared.close()

    async def _record_llm_usage(
        self,
        *,
        user_id: UUID,
        resolved_model: str,
        model_source: str,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int,
        estimated: bool,
        input_price: float,
        output_price: float,
        latency_ms: int,
        status: Literal["success", "failed"],
        error_code: str | None,
    ) -> None:
        cost = (
            input_tokens * input_price + output_tokens * output_price
        ) / 1_000_000
        usage = ModelUsage(
            user_id=user_id,
            task_id=None,
            feature="reference_grade",
            model=resolved_model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
            estimated=estimated,
            cost_yuan=round(cost, 6),
            latency_ms=latency_ms,
            status=status,
            error_code=error_code,
            model_source=model_source,
        )
        try:
            async with self._sessions() as session:
                await SqlAlchemyGenerationTaskStore(session).record_usage(usage)
        except Exception as error:  # 用量记录失败不阻断评分
            logger.warning(
                "reference_grade_usage_record_failed error_type=%s",
                type(error).__name__,
            )

    async def _record_embedding_usage(self, usage: EmbeddingUsage) -> None:
        try:
            async with self._sessions() as session:
                await SqlAlchemyDocumentStore(session).record_embedding_usage(usage)
        except Exception as error:
            logger.warning(
                "reference_grade_embedding_usage_failed error_type=%s",
                type(error).__name__,
            )
