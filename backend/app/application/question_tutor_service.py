"""题内三级提示与追问用例编排。"""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.assistant_prompts import preview_text
from app.application.auth_ports import Clock
from app.application.knowledge_base_ports import EmbeddingServiceError
from app.application.llm_ports import LlmMessage, LlmServiceError
from app.application.model_gateway import ResolvedLlm, resolve_assistant_llm
from app.application.tutor_ports import (
    TutorAskResultView,
    TutorEmbeddingUsageRecord,
    TutorEvidenceView,
    TutorExplainView,
    TutorFollowupUsageView,
    TutorFollowupView,
    TutorHintResultView,
    TutorHintView,
    TutorStateView,
    TutorTurnRow,
    TutorUsageRecord,
    TutorUsageView,
)
from app.application.tutor_prompts import (
    build_tutor_ask_messages,
    build_tutor_explain_messages,
    build_tutor_hint_messages,
    tutor_context_hash,
)
from app.core.config import Settings
from app.domain.knowledge_base import validate_embedding_vector
from app.domain.model_settings import (
    CustomModelUnavailable,
    ModelSettingsInvalid,
    ModelSource,
)
from app.domain.tutor import (
    AI_NOTICE,
    HINT_LEVEL_NAMES,
    MAX_HINT_LEVEL,
    MODE_LABELS,
    MODEL_FAILURE_MESSAGE,
    MODEL_UNAVAILABLE_MESSAGE,
    TutorAskLocked,
    TutorBusy,
    TutorFollowupLimitReached,
    TutorLimitReached,
    TutorModelUnavailable,
    TutorProtectionLimit,
    decide_hint_level,
    hint_level_name,
    resolve_mode,
)
from app.infrastructure.embedding_providers import create_embedding_provider
from app.infrastructure.knowledge_base_store import SqlAlchemyDocumentStore
from app.infrastructure.tutor_store import TutorRepository

logger = logging.getLogger(__name__)


class _SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class QuestionTutorService:
    def __init__(
        self,
        *,
        settings: Settings,
        sessions: async_sessionmaker[AsyncSession],
        clock: Clock | None = None,
    ) -> None:
        self._settings = settings
        self._sessions = sessions
        self._clock: Clock = clock or _SystemClock()
        self._store = TutorRepository(sessions)

    # ------------------------------------------------------------------
    # 查询状态
    # ------------------------------------------------------------------

    async def get_state(
        self, *, user_id: UUID, exercise_id: UUID, question_id: UUID
    ) -> TutorStateView:
        context = await self._store.load_context(
            user_id=user_id, exercise_id=exercise_id, question_id=question_id
        )
        mode = resolve_mode(context.exercise_status)
        turns = await self._store.list_turns(
            user_id=user_id, exercise_id=exercise_id, question_id=question_id
        )
        hints_rows, explain_row, ask_rows = _split_turns(turns)
        exercise_used = await self._store.count_exercise_turns(
            user_id=user_id, exercise_id=exercise_id
        )
        usage, followup_usage = self._usage_views(exercise_used, ask_rows)
        unlocked_level = max((row.level for row in hints_rows), default=0)
        hints = tuple(_hint_view(row) for row in hints_rows)
        explain = None if explain_row is None else _explain_view(explain_row)
        followups = tuple(_followup_view(row) for row in ask_rows)
        can_request_hint = (
            mode == "hint"
            and unlocked_level < MAX_HINT_LEVEL
            and usage.remaining > 0
        )
        can_request_explain = (
            mode == "explain"
            and explain is None
            and usage.remaining > 0
        )
        has_base = bool(hints_rows) or explain is not None
        can_ask = (
            has_base
            and followup_usage.used < followup_usage.limit
            and usage.remaining > 0
        )
        return TutorStateView(
            exercise_id=exercise_id,
            question_id=question_id,
            mode=mode,
            mode_label=MODE_LABELS[mode],
            unlocked_level=unlocked_level,
            max_level=MAX_HINT_LEVEL,
            next_hint_level=(
                unlocked_level + 1
                if mode == "hint" and unlocked_level < MAX_HINT_LEVEL
                else None
            ),
            can_request_hint=can_request_hint,
            can_request_explain=can_request_explain,
            hints=hints,
            explain=explain,
            followups=followups,
            followup_used=followup_usage.used,
            followup_limit=followup_usage.limit,
            usage=usage,
            can_ask=can_ask,
            ai_notice=AI_NOTICE,
        )

    # ------------------------------------------------------------------
    # 提示 / 完整讲解
    # ------------------------------------------------------------------

    async def request_hint(
        self,
        *,
        user_id: UUID,
        exercise_id: UUID,
        question_id: UUID,
        requested_level: int | None,
    ) -> TutorHintResultView:
        lock_value = _lock_key(user_id, exercise_id)
        async with self._sessions() as lock_session:
            acquired = await lock_session.scalar(
                text("SELECT pg_try_advisory_lock(:lock_key)"),
                {"lock_key": lock_value},
            )
            if not acquired:
                raise TutorBusy()
            try:
                return await self._request_hint_locked(
                    user_id=user_id,
                    exercise_id=exercise_id,
                    question_id=question_id,
                    requested_level=requested_level,
                )
            finally:
                await lock_session.execute(
                    text("SELECT pg_advisory_unlock(:lock_key)"),
                    {"lock_key": lock_value},
                )
                await lock_session.rollback()

    async def _request_hint_locked(
        self,
        *,
        user_id: UUID,
        exercise_id: UUID,
        question_id: UUID,
        requested_level: int | None,
    ) -> TutorHintResultView:
        now = self._clock.now()
        context = await self._store.load_context(
            user_id=user_id, exercise_id=exercise_id, question_id=question_id
        )
        mode = resolve_mode(context.exercise_status)
        turns = await self._store.list_turns(
            user_id=user_id, exercise_id=exercise_id, question_id=question_id
        )
        hints_rows, explain_row, ask_rows = _split_turns(turns)
        exercise_used = await self._store.count_exercise_turns(
            user_id=user_id, exercise_id=exercise_id
        )
        usage, followup_usage = self._usage_views(exercise_used, ask_rows)

        if mode == "explain":
            if explain_row is not None:
                return TutorHintResultView(
                    exercise_id=exercise_id,
                    question_id=question_id,
                    mode="explain",
                    kind="explain",
                    level=1,
                    level_name="完整讲解",
                    content=explain_row.assistant_content,
                    cached=True,
                    evidence=_evidence_views(explain_row.evidence),
                    usage=usage,
                    followup=followup_usage,
                    ai_notice=AI_NOTICE,
                )
            if usage.remaining <= 0:
                raise TutorLimitReached(usage.limit)
            evidence, degraded = await self._retrieve_evidence(context.detail)
            context_hash = tutor_context_hash(
                question_id=question_id,
                question_version=context.question_version,
                question_digest=context.context_digest,
                mode="explain",
                kind="explain",
                level=1,
                evidence=evidence,
                degraded=degraded,
            )
            cached = await self._store.get_cache(
                question_id=question_id,
                question_version=context.question_version,
                kind="explain",
                level=1,
                context_hash=context_hash,
            )
            if cached is not None:
                content = str(cached["content"])
                model_name = str(cached.get("model") or "") or None
                cached_flag = True
                tokens_in = 0
                tokens_out = 0
            else:
                messages = build_tutor_explain_messages(
                    detail=context.detail, evidence=evidence
                )
                (
                    content,
                    model_name,
                    tokens_in,
                    tokens_out,
                    cached_flag,
                ) = await self._generate_content(
                    user_id=user_id,
                    messages=messages,
                    feature="tutor_explain",
                    now=now,
                )
                content = await self._save_cache_and_use(
                    question_id=question_id,
                    question_version=context.question_version,
                    kind="explain",
                    level=1,
                    context_hash=context_hash,
                    content=content,
                    model=model_name or "",
                    tokens=tokens_in + tokens_out,
                    now=now,
                )
            await self._store.insert_turn(
                user_id=user_id,
                exercise_id=exercise_id,
                question_id=question_id,
                kind="explain",
                mode="explain",
                level=1,
                turn=None,
                user_content=None,
                assistant_content=content,
                evidence=evidence,
                model=model_name,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                now=now,
            )
            new_usage = _usage_view(usage.used + 1, usage.limit)
            return TutorHintResultView(
                exercise_id=exercise_id,
                question_id=question_id,
                mode="explain",
                kind="explain",
                level=1,
                level_name="完整讲解",
                content=content,
                cached=cached_flag,
                evidence=_evidence_views(evidence),
                usage=new_usage,
                followup=followup_usage,
                ai_notice=AI_NOTICE,
            )

        unlocked = frozenset(row.level for row in hints_rows)
        level, reused = decide_hint_level(
            requested_level=requested_level, unlocked_levels=unlocked
        )
        if reused:
            existing = next(row for row in hints_rows if row.level == level)
            return TutorHintResultView(
                exercise_id=exercise_id,
                question_id=question_id,
                mode="hint",
                kind="hint",
                level=level,
                level_name=hint_level_name(level),
                content=existing.assistant_content,
                cached=True,
                evidence=_evidence_views(existing.evidence),
                usage=usage,
                followup=followup_usage,
                ai_notice=AI_NOTICE,
            )
        if usage.remaining <= 0:
            raise TutorLimitReached(usage.limit)
        ordered_hints = sorted(hints_rows, key=lambda row: row.level)
        previous_hints = [
            (row.level, row.assistant_content) for row in ordered_hints
        ]
        base_content = "\n".join(
            f"L{row.level}:{row.assistant_content}" for row in ordered_hints
        )
        evidence, degraded = await self._retrieve_evidence(context.detail)
        context_hash = tutor_context_hash(
            question_id=question_id,
            question_version=context.question_version,
            question_digest=context.context_digest,
            mode="hint",
            kind="hint",
            level=level,
            base_content=base_content,
            evidence=evidence,
            degraded=degraded,
        )
        cached = await self._store.get_cache(
            question_id=question_id,
            question_version=context.question_version,
            kind="hint",
            level=level,
            context_hash=context_hash,
        )
        if cached is not None:
            content = str(cached["content"])
            model_name = str(cached.get("model") or "") or None
            cached_flag = True
            tokens_in = 0
            tokens_out = 0
        else:
            messages = build_tutor_hint_messages(
                detail=context.detail,
                evidence=evidence,
                level=level,
                previous_hints=previous_hints,
            )
            (
                content,
                model_name,
                tokens_in,
                tokens_out,
                cached_flag,
            ) = await self._generate_content(
                user_id=user_id,
                messages=messages,
                feature="tutor_hint",
                now=now,
            )
            content = await self._save_cache_and_use(
                question_id=question_id,
                question_version=context.question_version,
                kind="hint",
                level=level,
                context_hash=context_hash,
                content=content,
                model=model_name or "",
                tokens=tokens_in + tokens_out,
                now=now,
            )
        await self._store.insert_turn(
            user_id=user_id,
            exercise_id=exercise_id,
            question_id=question_id,
            kind="hint",
            mode="hint",
            level=level,
            turn=None,
            user_content=None,
            assistant_content=content,
            evidence=evidence,
            model=model_name,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            now=now,
        )
        return TutorHintResultView(
            exercise_id=exercise_id,
            question_id=question_id,
            mode="hint",
            kind="hint",
            level=level,
            level_name=hint_level_name(level),
            content=content,
            cached=cached_flag,
            evidence=_evidence_views(evidence),
            usage=_usage_view(usage.used + 1, usage.limit),
            followup=followup_usage,
            ai_notice=AI_NOTICE,
        )

    # ------------------------------------------------------------------
    # 追问
    # ------------------------------------------------------------------

    async def ask(
        self,
        *,
        user_id: UUID,
        exercise_id: UUID,
        question_id: UUID,
        content: str,
    ) -> TutorAskResultView:
        lock_value = _lock_key(user_id, exercise_id)
        async with self._sessions() as lock_session:
            acquired = await lock_session.scalar(
                text("SELECT pg_try_advisory_lock(:lock_key)"),
                {"lock_key": lock_value},
            )
            if not acquired:
                raise TutorBusy()
            try:
                return await self._ask_locked(
                    user_id=user_id,
                    exercise_id=exercise_id,
                    question_id=question_id,
                    content=content,
                )
            finally:
                await lock_session.execute(
                    text("SELECT pg_advisory_unlock(:lock_key)"),
                    {"lock_key": lock_value},
                )
                await lock_session.rollback()

    async def _ask_locked(
        self,
        *,
        user_id: UUID,
        exercise_id: UUID,
        question_id: UUID,
        content: str,
    ) -> TutorAskResultView:
        now = self._clock.now()
        context = await self._store.load_context(
            user_id=user_id, exercise_id=exercise_id, question_id=question_id
        )
        mode = resolve_mode(context.exercise_status)
        turns = await self._store.list_turns(
            user_id=user_id, exercise_id=exercise_id, question_id=question_id
        )
        hints_rows, explain_row, ask_rows = _split_turns(turns)
        exercise_used = await self._store.count_exercise_turns(
            user_id=user_id, exercise_id=exercise_id
        )
        usage, followup_usage = self._usage_views(exercise_used, ask_rows)
        if not hints_rows and explain_row is None:
            raise TutorAskLocked()
        if followup_usage.remaining <= 0:
            raise TutorFollowupLimitReached(followup_usage.limit)
        if usage.remaining <= 0:
            raise TutorLimitReached(usage.limit)

        ordered_hints = sorted(hints_rows, key=lambda row: row.level)
        hint_level = (
            max((row.level for row in ordered_hints), default=1)
            if mode == "hint"
            else 1
        )
        history = [
            (row.user_content or "", row.assistant_content) for row in ask_rows
        ]
        if mode == "explain":
            base_content = explain_row.assistant_content if explain_row else ""
        else:
            base_content = "\n".join(
                f"L{row.level}:{row.assistant_content}" for row in ordered_hints
            )
        evidence, degraded = await self._retrieve_evidence(
            context.detail, focus=content
        )
        context_hash = tutor_context_hash(
            question_id=question_id,
            question_version=context.question_version,
            question_digest=context.context_digest,
            mode=mode,
            kind="ask",
            level=hint_level,
            user_content=content,
            history=history,
            base_content=base_content,
            evidence=evidence,
            degraded=degraded,
        )
        cached = await self._store.get_cache(
            question_id=question_id,
            question_version=context.question_version,
            kind=mode,
            level=hint_level,
            context_hash=context_hash,
        )
        if cached is not None:
            answer = str(cached["content"])
            model_name = str(cached.get("model") or "") or None
            cached_flag = True
            tokens_in = 0
            tokens_out = 0
        else:
            messages = build_tutor_ask_messages(
                detail=context.detail,
                evidence=evidence,
                mode=mode,
                hint_level=hint_level,
                unlocked_hints=[
                    (row.level, row.assistant_content) for row in ordered_hints
                ],
                explain_content=(
                    explain_row.assistant_content if explain_row is not None else None
                ),
                followups=history,
                user_content=content,
            )
            (
                answer,
                model_name,
                tokens_in,
                tokens_out,
                cached_flag,
            ) = await self._generate_content(
                user_id=user_id,
                messages=messages,
                feature="tutor_ask",
                now=now,
            )
            answer = await self._save_cache_and_use(
                question_id=question_id,
                question_version=context.question_version,
                kind=mode,
                level=hint_level,
                context_hash=context_hash,
                content=answer,
                model=model_name or "",
                tokens=tokens_in + tokens_out,
                now=now,
            )
        turn_number = max((row.turn or 0 for row in ask_rows), default=0) + 1
        await self._store.insert_turn(
            user_id=user_id,
            exercise_id=exercise_id,
            question_id=question_id,
            kind="ask",
            mode=mode,
            level=hint_level,
            turn=turn_number,
            user_content=content,
            assistant_content=answer,
            evidence=evidence,
            model=model_name,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            now=now,
        )
        return TutorAskResultView(
            exercise_id=exercise_id,
            question_id=question_id,
            mode=mode,
            turn=turn_number,
            content=answer,
            cached=cached_flag,
            evidence=_evidence_views(evidence),
            usage=_usage_view(usage.used + 1, usage.limit),
            followup=_followup_usage_view(
                followup_usage.used + 1, followup_usage.limit
            ),
            ai_notice=AI_NOTICE,
        )

    # ------------------------------------------------------------------
    # 模型、缓存、证据与用量
    # ------------------------------------------------------------------

    async def _save_cache_and_use(
        self,
        *,
        question_id: UUID,
        question_version: int,
        kind: str,
        level: int,
        context_hash: str,
        content: str,
        model: str,
        tokens: int,
        now: datetime,
    ) -> str:
        return await self._store.save_cache(
            question_id=question_id,
            question_version=question_version,
            kind=kind,
            level=level,
            context_hash=context_hash,
            content=content,
            model=model,
            tokens=tokens,
            now=now,
        )

    async def _generate_content(
        self,
        *,
        user_id: UUID,
        messages: tuple[LlmMessage, ...],
        feature: str,
        now: datetime,
    ) -> tuple[str, str, int, int, bool]:
        """调用模型并写入用量；返回 (内容, 模型名, 输入 token, 输出 token, 是否缓存)。"""

        try:
            resolved = await resolve_assistant_llm(
                settings=self._settings,
                sessions=self._sessions,
                user_id=user_id,
            )
        except (CustomModelUnavailable, ModelSettingsInvalid):
            raise TutorModelUnavailable(MODEL_UNAVAILABLE_MESSAGE) from None
        try:
            if await self._protection_triggered(resolved=resolved, now=now):
                raise TutorProtectionLimit()
            started = time.perf_counter()
            try:
                result = await resolved.provider.chat(
                    feature=feature,
                    messages=messages,
                    temperature=0.2,
                    response_format=None,
                    timeout_seconds=resolved.timeout_seconds,
                    max_tokens=self._settings.assistant_max_output_tokens,
                )
            except LlmServiceError as error:
                latency_ms = max(0, round((time.perf_counter() - started) * 1000))
                await self._record_model_usage(
                    user_id=user_id,
                    resolved=resolved,
                    input_tokens=error.input_tokens,
                    output_tokens=error.output_tokens,
                    cached_input_tokens=error.cached_input_tokens,
                    estimated=True,
                    latency_ms=latency_ms,
                    status="failed",
                    error_code=error.code,
                    now=now,
                )
                if resolved.source is ModelSource.CUSTOM:
                    raise TutorModelUnavailable(MODEL_UNAVAILABLE_MESSAGE) from None
                raise TutorModelUnavailable(MODEL_FAILURE_MESSAGE) from None
            latency_ms = max(0, round((time.perf_counter() - started) * 1000))
            usage = result.usage
            tokens_in = (
                usage.input_tokens
                if usage is not None
                else max(1, sum(len(item.content) for item in messages) // 4)
            )
            tokens_out = (
                usage.output_tokens
                if usage is not None
                else max(1, len(result.text) // 4)
            )
            cached_input = usage.cached_input_tokens if usage is not None else 0
            content = result.text.strip()
            if not content:
                await self._record_model_usage(
                    user_id=user_id,
                    resolved=resolved,
                    input_tokens=tokens_in,
                    output_tokens=tokens_out,
                    cached_input_tokens=cached_input,
                    estimated=usage is None,
                    latency_ms=latency_ms,
                    status="failed",
                    error_code="EMPTY_RESPONSE",
                    now=now,
                )
                if resolved.source is ModelSource.CUSTOM:
                    raise TutorModelUnavailable(MODEL_UNAVAILABLE_MESSAGE)
                raise TutorModelUnavailable(MODEL_FAILURE_MESSAGE)
            await self._record_model_usage(
                user_id=user_id,
                resolved=resolved,
                input_tokens=tokens_in,
                output_tokens=tokens_out,
                cached_input_tokens=cached_input,
                estimated=usage is None,
                latency_ms=latency_ms,
                status="success",
                error_code=None,
                now=now,
            )
            return content, resolved.model, tokens_in, tokens_out, False
        finally:
            await resolved.close()

    async def _protection_triggered(
        self, *, resolved: ResolvedLlm, now: datetime
    ) -> bool:
        threshold = self._settings.assistant_monthly_protection_yuan
        if resolved.source is not ModelSource.OFFICIAL or threshold <= 0:
            return False
        spent = await self._store.monthly_official_ai_cost(
            month_start=_month_start_beijing(now)
        )
        return spent >= threshold

    async def _record_model_usage(
        self,
        *,
        user_id: UUID,
        resolved: ResolvedLlm,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int,
        estimated: bool,
        latency_ms: int,
        status: str,
        error_code: str | None,
        now: datetime,
    ) -> float:
        cost = (
            (max(0, input_tokens) / 1_000_000)
            * resolved.input_price_yuan_per_million
            + (max(0, output_tokens) / 1_000_000)
            * resolved.output_price_yuan_per_million
        )
        await self._store.record_model_usage(
            TutorUsageRecord(
                user_id=user_id,
                feature="tutor",
                model=resolved.model,
                model_source=resolved.source.value,
                input_tokens=max(0, input_tokens),
                output_tokens=max(0, output_tokens),
                cached_input_tokens=max(0, cached_input_tokens),
                estimated=estimated,
                cost_yuan=max(0.0, cost),
                latency_ms=max(0, latency_ms),
                status=status,
                error_code=error_code,
                now=now,
            )
        )
        return max(0.0, cost)

    async def _retrieve_evidence(
        self, detail: Mapping[str, object], *, focus: str | None = None
    ) -> tuple[list[dict[str, object]], bool]:
        primary_id = detail.get("primary_knowledge_point_id")
        if not isinstance(primary_id, UUID):
            return [], True
        codes = detail.get("knowledge_point_codes")
        code_text = (
            " ".join(str(code) for code in codes)
            if isinstance(codes, list)
            else ""
        )
        query = (
            f"{detail.get('stem', '')} "
            f"{detail.get('primary_knowledge_point_name', '')} "
            f"{code_text} {focus or ''}"
        )[:1200]
        vectors = await self._embed_and_record([query])
        if vectors is None:
            return [], True
        try:
            async with self._sessions() as session:
                hits = await SqlAlchemyDocumentStore(session).retrieve_chunks(
                    subject_id=UUID(str(detail["subject_id"])),
                    chapter_id=None,
                    knowledge_point_ids=(primary_id,),
                    query_vector=vectors[0],
                    embedding_model=self._settings.embedding_model,
                    embedding_dimension=self._settings.embedding_dimension,
                    top_k=3,
                    min_similarity=0.0,
                )
        except Exception:
            logger.warning("题内提示证据检索失败，降级为空证据", exc_info=True)
            return [], True
        return (
            [
                {
                    "chunk_id": str(hit.chunk_id),
                    "document_title": hit.document_title,
                    "page": hit.page,
                    "snippet": hit.snippet,
                }
                for hit in hits
            ],
            False,
        )

    async def _embed_and_record(
        self, texts: list[str]
    ) -> list[tuple[float, ...]] | None:
        provider = create_embedding_provider(self._settings)
        started = time.perf_counter()
        try:
            batch = await provider.embed_texts(texts)
        except EmbeddingServiceError as error:
            latency_ms = max(0, round((time.perf_counter() - started) * 1000))
            await self._store.record_embedding_usage(
                TutorEmbeddingUsageRecord(
                    model=self._settings.embedding_model,
                    dimension=self._settings.embedding_dimension,
                    prompt_tokens=0,
                    cost_yuan=0.0,
                    latency_ms=latency_ms,
                    success=False,
                    error_code=error.code,
                )
            )
            await provider.close()
            return None
        latency_ms = max(0, round((time.perf_counter() - started) * 1000))
        if (
            batch.model != self._settings.embedding_model
            or batch.dimension != self._settings.embedding_dimension
            or len(batch.vectors) != len(texts)
        ):
            await self._store.record_embedding_usage(
                TutorEmbeddingUsageRecord(
                    model=self._settings.embedding_model,
                    dimension=self._settings.embedding_dimension,
                    prompt_tokens=batch.prompt_tokens,
                    cost_yuan=float(batch.cost_yuan),
                    latency_ms=latency_ms,
                    success=False,
                    error_code="EMBEDDING_MODEL_MISMATCH",
                )
            )
            await provider.close()
            return None
        vectors: list[tuple[float, ...]] = []
        try:
            for vector in batch.vectors:
                vectors.append(
                    validate_embedding_vector(
                        list(vector), self._settings.embedding_dimension
                    )
                )
        except ValueError:
            await self._store.record_embedding_usage(
                TutorEmbeddingUsageRecord(
                    model=self._settings.embedding_model,
                    dimension=self._settings.embedding_dimension,
                    prompt_tokens=batch.prompt_tokens,
                    cost_yuan=float(batch.cost_yuan),
                    latency_ms=latency_ms,
                    success=False,
                    error_code="EMBEDDING_VECTOR_INVALID",
                )
            )
            await provider.close()
            return None
        await self._store.record_embedding_usage(
            TutorEmbeddingUsageRecord(
                model=self._settings.embedding_model,
                dimension=self._settings.embedding_dimension,
                prompt_tokens=batch.prompt_tokens,
                cost_yuan=float(batch.cost_yuan),
                latency_ms=latency_ms,
                success=True,
                error_code=None,
            )
        )
        await provider.close()
        return vectors

    # ------------------------------------------------------------------
    # 视图辅助
    # ------------------------------------------------------------------

    def _usage_views(
        self, exercise_used: int, asks: Sequence[TutorTurnRow]
    ) -> tuple[TutorUsageView, TutorFollowupUsageView]:
        limit = self._settings.tutor_exercise_limit
        followup_limit = self._settings.tutor_followup_limit
        return (
            _usage_view(exercise_used, limit),
            _followup_usage_view(len(asks), followup_limit),
        )


def _lock_key(user_id: UUID, exercise_id: UUID) -> int:
    digest = hashlib.sha256(
        f"tutor:{user_id}:{exercise_id}".encode()
    ).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def _month_start_beijing(now: datetime) -> datetime:
    beijing = now.astimezone(UTC) + timedelta(hours=8)
    start = beijing.replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    )
    return start - timedelta(hours=8)


def _usage_view(used: int, limit: int) -> TutorUsageView:
    return TutorUsageView(
        used=used, limit=limit, remaining=max(0, limit - used)
    )


def _followup_usage_view(used: int, limit: int) -> TutorFollowupUsageView:
    return TutorFollowupUsageView(
        used=used, limit=limit, remaining=max(0, limit - used)
    )


def _split_turns(
    turns: Sequence[TutorTurnRow],
) -> tuple[list[TutorTurnRow], TutorTurnRow | None, list[TutorTurnRow]]:
    hints = sorted(
        (row for row in turns if row.kind == "hint"), key=lambda row: row.level
    )
    explain = next((row for row in turns if row.kind == "explain"), None)
    asks = sorted(
        (row for row in turns if row.kind == "ask"),
        key=lambda row: (row.turn or 0, row.created_at),
    )
    return hints, explain, asks


def _evidence_views(
    evidence: Sequence[Mapping[str, object]],
) -> tuple[TutorEvidenceView, ...]:
    views: list[TutorEvidenceView] = []
    for item in evidence:
        if not isinstance(item, Mapping):
            continue
        raw_page = item.get("page")
        page = (
            raw_page
            if isinstance(raw_page, int) and not isinstance(raw_page, bool)
            else None
        )
        views.append(
            TutorEvidenceView(
                document_title=str(item.get("document_title", "")),
                page=page,
                snippet=preview_text(str(item.get("snippet", "")), 200),
            )
        )
    return tuple(views)


def _hint_view(row: TutorTurnRow) -> TutorHintView:
    return TutorHintView(
        level=row.level,
        level_name=HINT_LEVEL_NAMES.get(row.level, hint_level_name(row.level)),
        content=row.assistant_content,
        evidence=_evidence_views(row.evidence),
        cached=True,
        created_at=row.created_at,
    )


def _explain_view(row: TutorTurnRow) -> TutorExplainView:
    return TutorExplainView(
        content=row.assistant_content,
        evidence=_evidence_views(row.evidence),
        cached=True,
        created_at=row.created_at,
    )


def _followup_view(row: TutorTurnRow) -> TutorFollowupView:
    return TutorFollowupView(
        turn=row.turn or 1,
        mode=row.mode,
        question=row.user_content or "",
        answer=row.assistant_content,
        evidence=_evidence_views(row.evidence),
        created_at=row.created_at,
    )
