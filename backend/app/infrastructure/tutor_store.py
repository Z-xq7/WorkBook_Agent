"""题内三级提示与追问的持久化实现。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.exercise_ports import ExerciseNotFound
from app.application.tutor_ports import (
    TutorContext,
    TutorEmbeddingUsageRecord,
    TutorTurnRow,
    TutorUsageRecord,
)
from app.domain.tutor import TutorBusy, TutorQuestionNotFound, resolve_mode
from app.infrastructure.assistant_store import AssistantRepository
from app.infrastructure.knowledge_models import (
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionRecord,
)
from app.infrastructure.tutor_models import QuestionTutorTurnRecord


class TutorRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._assistant = AssistantRepository(sessions)

    # ------------------------------------------------------------------
    # 题目上下文与回合记录
    # ------------------------------------------------------------------

    async def load_context(
        self, *, user_id: UUID, exercise_id: UUID, question_id: UUID
    ) -> TutorContext:
        async with self._sessions() as session:
            exercise = await session.scalar(
                select(ExerciseRecord).where(
                    ExerciseRecord.id == exercise_id,
                    ExerciseRecord.user_id == user_id,
                )
            )
            if exercise is None:
                raise ExerciseNotFound()
            resolve_mode(exercise.status)
            item = await session.scalar(
                select(ExerciseItemRecord).where(
                    ExerciseItemRecord.exercise_id == exercise_id,
                    ExerciseItemRecord.question_id == question_id,
                )
            )
            if item is None:
                raise TutorQuestionNotFound()
            question = await session.get(QuestionRecord, question_id)
            if question is None:
                raise TutorQuestionNotFound()
            subject = await session.get(SubjectRecord, question.subject_id)
            snapshot = item.snapshot if isinstance(item.snapshot, dict) else {}
            detail, version, context_digest = await self._build_detail(
                session,
                question=question,
                subject_name=subject.name if subject is not None else "",
                snapshot=snapshot,
            )
            return TutorContext(
                exercise_id=exercise_id,
                question_id=question_id,
                exercise_status=exercise.status,
                question_version=version,
                detail=detail,
                context_digest=context_digest,
            )

    async def _build_detail(
        self,
        session: AsyncSession,
        *,
        question: QuestionRecord,
        subject_name: str,
        snapshot: dict[str, object],
    ) -> tuple[dict[str, object], int, str]:
        raw_codes = snapshot.get("knowledge_point_codes")
        codes = (
            [str(code) for code in raw_codes]
            if isinstance(raw_codes, list)
            else []
        )
        primary_code = str(
            snapshot.get("primary_knowledge_point_code")
            or (codes[0] if codes else "")
        )
        lookup_codes = (
            list(dict.fromkeys([*codes, primary_code]))
            if primary_code
            else codes
        )
        point_rows = {
            row.code: row
            for row in await session.scalars(
                select(KnowledgePointRecord).where(
                    KnowledgePointRecord.subject_id == question.subject_id,
                    KnowledgePointRecord.code.in_(lookup_codes or ["__none__"]),
                )
            )
        }
        primary_row = point_rows.get(primary_code)
        raw_options = snapshot.get("options")
        options = (
            [dict(option) for option in raw_options if isinstance(option, dict)]
            if isinstance(raw_options, list)
            else []
        )
        raw_answer = snapshot.get("answer")
        answer = (
            dict(raw_answer)
            if isinstance(raw_answer, dict)
            else dict(question.answer)
        )
        raw_version = snapshot.get("question_version", snapshot.get("version"))
        version = (
            raw_version
            if isinstance(raw_version, int)
            and not isinstance(raw_version, bool)
            and raw_version >= 0
            else question.version
        )
        detail: dict[str, object] = {
            "question_id": question.id,
            "subject_id": question.subject_id,
            "subject_name": subject_name,
            "type": _snapshot_text(snapshot, "type", question.type),
            "stem": _snapshot_text(snapshot, "stem", question.stem),
            "options": options,
            "answer": answer,
            "analysis": _snapshot_text(
                snapshot, "analysis", question.analysis
            ),
            "difficulty": _snapshot_text(
                snapshot, "difficulty", question.difficulty
            ),
            "bloom_level": _snapshot_text(
                snapshot, "bloom_level", question.bloom_level
            ),
            "knowledge_point_codes": codes,
            "primary_knowledge_point_code": primary_code,
            "primary_knowledge_point_id": (
                primary_row.id if primary_row is not None else None
            ),
            "primary_knowledge_point_name": (
                primary_row.name if primary_row is not None else primary_code
            ),
            "knowledge_point_names": {
                code: (point_rows[code].name if code in point_rows else code)
                for code in codes
            },
        }
        canonical = json.dumps(
            detail,
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        )
        context_digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return detail, version, context_digest

    async def list_turns(
        self, *, user_id: UUID, exercise_id: UUID, question_id: UUID
    ) -> tuple[TutorTurnRow, ...]:
        async with self._sessions() as session:
            rows = list(
                await session.scalars(
                    select(QuestionTutorTurnRecord)
                    .where(
                        QuestionTutorTurnRecord.user_id == user_id,
                        QuestionTutorTurnRecord.exercise_id == exercise_id,
                        QuestionTutorTurnRecord.question_id == question_id,
                    )
                    .order_by(
                        QuestionTutorTurnRecord.created_at,
                        QuestionTutorTurnRecord.id,
                    )
                )
            )
        return tuple(_turn_view(row) for row in rows)

    async def count_exercise_turns(
        self, *, user_id: UUID, exercise_id: UUID
    ) -> int:
        async with self._sessions() as session:
            count = await session.scalar(
                select(func.count())
                .select_from(QuestionTutorTurnRecord)
                .where(
                    QuestionTutorTurnRecord.user_id == user_id,
                    QuestionTutorTurnRecord.exercise_id == exercise_id,
                )
            )
        return int(count or 0)

    async def insert_turn(
        self,
        *,
        user_id: UUID,
        exercise_id: UUID,
        question_id: UUID,
        kind: str,
        mode: str,
        level: int,
        turn: int | None,
        user_content: str | None,
        assistant_content: str,
        evidence: list[dict[str, object]],
        model: str | None,
        tokens_in: int,
        tokens_out: int,
        now: datetime,
    ) -> TutorTurnRow:
        try:
            async with self._sessions() as session, session.begin():
                record = QuestionTutorTurnRecord(
                    id=uuid4(),
                    user_id=user_id,
                    exercise_id=exercise_id,
                    question_id=question_id,
                    kind=kind,
                    mode=mode,
                    level=level,
                    turn=turn,
                    user_content=user_content,
                    assistant_content=assistant_content,
                    evidence=[dict(item) for item in evidence],
                    model=model,
                    tokens_in=max(0, tokens_in),
                    tokens_out=max(0, tokens_out),
                    created_at=now,
                )
                session.add(record)
                await session.flush()
                return _turn_view(record)
        except IntegrityError as error:
            raise TutorBusy() from error

    # ------------------------------------------------------------------
    # 缓存、用量与月度保护（复用助手仓储既有实现）
    # ------------------------------------------------------------------

    async def get_cache(
        self,
        *,
        question_id: UUID,
        question_version: int,
        kind: str,
        level: int,
        context_hash: str,
    ) -> dict[str, object] | None:
        return await self._assistant.get_cache(
            question_id=question_id,
            question_version=question_version,
            kind=kind,
            level=level,
            context_hash=context_hash,
        )

    async def save_cache(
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
        return await self._assistant.save_cache(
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

    async def record_model_usage(self, usage: TutorUsageRecord) -> None:
        await self._assistant.record_model_usage(
            user_id=usage.user_id,
            feature=usage.feature,
            model=usage.model,
            model_source=usage.model_source,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cached_input_tokens=usage.cached_input_tokens,
            estimated=usage.estimated,
            cost_yuan=usage.cost_yuan,
            latency_ms=usage.latency_ms,
            status=usage.status,
            error_code=usage.error_code,
            now=usage.now,
        )

    async def record_embedding_usage(
        self, usage: TutorEmbeddingUsageRecord
    ) -> None:
        await self._assistant.record_embedding_usage(
            model=usage.model,
            dimension=usage.dimension,
            prompt_tokens=usage.prompt_tokens,
            cost_yuan=usage.cost_yuan,
            latency_ms=usage.latency_ms,
            success=usage.success,
            error_code=usage.error_code,
            feature="tutor",
        )

    async def monthly_official_ai_cost(self, *, month_start: datetime) -> float:
        return await self._assistant.monthly_official_assistant_cost(
            month_start=month_start
        )


def _snapshot_text(
    snapshot: dict[str, object], key: str, fallback: str
) -> str:
    value = snapshot.get(key)
    if isinstance(value, str):
        return value
    return fallback


def _turn_view(record: QuestionTutorTurnRecord) -> TutorTurnRow:
    raw_evidence = record.evidence if isinstance(record.evidence, list) else []
    return TutorTurnRow(
        id=record.id,
        kind=record.kind,
        mode=record.mode,
        level=record.level,
        turn=record.turn,
        user_content=record.user_content,
        assistant_content=record.assistant_content,
        evidence=tuple(
            dict(item) for item in raw_evidence if isinstance(item, dict)
        ),
        model=record.model,
        tokens_in=record.tokens_in,
        tokens_out=record.tokens_out,
        created_at=record.created_at,
    )
