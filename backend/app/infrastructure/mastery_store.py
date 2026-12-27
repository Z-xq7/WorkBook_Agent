"""在练习提交事务内更新分层掌握度。"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.exercise_ports import MasteryChangeView
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.mastery import (
    MasteryObservation,
    MasteryParams,
    calculate_window_rate,
    mastery_flags,
    update_mastery,
)
from app.domain.questions import QuestionType
from app.infrastructure.attempt_models import AnswerRecord, ReferenceGradeRecord
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.mastery_models import MasteryHistoryRecord, MasteryRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.scored_answers import scored_answer_filter


class SqlAlchemyMasteryStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def apply_answer(
        self,
        record: AnswerRecord,
        knowledge_point_id: UUID,
        question_type: QuestionType,
        difficulty: Difficulty,
        params: MasteryParams | None = None,
        *,
        weight: float = 1.0,
    ) -> MasteryChangeView:
        if not 0.0 <= weight <= 1.0:
            raise ValueError("掌握度折算权重必须在 0 到 1 之间")
        settings = params or MasteryParams()
        point = await self._session.get(KnowledgePointRecord, knowledge_point_id)
        if point is None:
            raise ValueError("知识点不存在")
        lock_key = int.from_bytes(
            hashlib.sha256(
                f"{record.user_id}:{knowledge_point_id}:{record.bloom_level}".encode()
            ).digest()[:8],
            "big",
            signed=True,
        )
        await self._session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": lock_key},
        )
        mastery = await self._session.scalar(
            select(MasteryRecord)
            .where(
                MasteryRecord.user_id == record.user_id,
                MasteryRecord.knowledge_point_id == knowledge_point_id,
                MasteryRecord.bloom_level == record.bloom_level,
            )
            .with_for_update()
        )
        before = settings.p_init if mastery is None else float(mastery.value)
        update = update_mastery(
            before,
            MasteryObservation(
                question_type,
                difficulty,
                record.is_correct,
            ),
            settings,
        )
        before = round(update.before, 3)
        adjusted_after = update.before + weight * (update.after - update.before)
        after = round(
            min(settings.upper_bound, max(settings.lower_bound, adjusted_after)), 3
        )
        now = datetime.now(UTC)
        if mastery is None:
            mastery = MasteryRecord(
                id=uuid4(),
                user_id=record.user_id,
                knowledge_point_id=knowledge_point_id,
                bloom_level=record.bloom_level,
                value=Decimal(str(after)),
                window_rate=Decimal("0"),
                version=1,
                updated_at=now,
            )
            self._session.add(mastery)
        else:
            mastery.value = Decimal(str(after))
            mastery.version += 1
            mastery.updated_at = now
        await self._session.flush()
        rate = await self._window_rate(
            record,
            knowledge_point_id,
            settings,
        )
        mastery.window_rate = Decimal(str(rate))
        self._session.add(
            MasteryHistoryRecord(
                id=uuid4(),
                user_id=record.user_id,
                knowledge_point_id=knowledge_point_id,
                bloom_level=record.bloom_level,
                answer_record_id=record.id,
                before_value=Decimal(str(before)),
                after_value=Decimal(str(after)),
                window_rate=Decimal(str(rate)),
                params_snapshot=update.params_snapshot,
                created_at=now,
            )
        )
        return MasteryChangeView(
            knowledge_point_id=point.id,
            knowledge_point_code=point.code,
            knowledge_point_name=point.name,
            bloom_level=BloomLevel(record.bloom_level),
            before_value=before,
            after_value=after,
            window_rate=rate,
        )

    async def _window_rate(
        self,
        record: AnswerRecord,
        knowledge_point_id: UUID,
        params: MasteryParams,
    ) -> float:
        values = list(
            await self._session.scalars(
                select(AnswerRecord.is_correct)
                .join(
                    QuestionKnowledgePointRecord,
                    QuestionKnowledgePointRecord.question_id
                    == AnswerRecord.question_id,
                )
                .join(
                    ExerciseItemRecord,
                    ExerciseItemRecord.id == AnswerRecord.exercise_item_id,
                )
                .join(
                    QuestionRecord,
                    QuestionRecord.id == AnswerRecord.question_id,
                )
                .outerjoin(
                    ReferenceGradeRecord,
                    ReferenceGradeRecord.answer_record_id == AnswerRecord.id,
                )
                .where(
                    AnswerRecord.user_id == record.user_id,
                    AnswerRecord.bloom_level == record.bloom_level,
                    QuestionKnowledgePointRecord.knowledge_point_id
                    == knowledge_point_id,
                    scored_answer_filter(),
                )
                .order_by(
                    AnswerRecord.created_at.desc(),
                    ExerciseItemRecord.seq.desc(),
                )
                .limit(params.window_n)
            )
        )
        rate = calculate_window_rate(values, params.window_n, params.window_decay)
        return 0.0 if rate is None else round(rate, 3)

    async def overview(self, user_id: UUID) -> dict[str, object]:
        settings = MasteryParams()
        point_rows = list(
            (
                await self._session.execute(
                    select(KnowledgePointRecord, ChapterRecord, SubjectRecord)
                    .join(ChapterRecord, ChapterRecord.id == KnowledgePointRecord.chapter_id)
                    .join(SubjectRecord, SubjectRecord.id == ChapterRecord.subject_id)
                    .where(
                        KnowledgePointRecord.is_active.is_(True),
                        ChapterRecord.is_active.is_(True),
                        SubjectRecord.is_active.is_(True),
                    )
                    .order_by(
                        SubjectRecord.sort_order,
                        ChapterRecord.sort_order,
                        KnowledgePointRecord.sort_order,
                    )
                )
            ).all()
        )
        masteries = {
            (row.knowledge_point_id, row.bloom_level): row
            for row in await self._session.scalars(
                select(MasteryRecord).where(MasteryRecord.user_id == user_id)
            )
        }
        counts = {
            (kp_id, bloom): int(count)
            for kp_id, bloom, count in (
                await self._session.execute(
                    select(
                        QuestionKnowledgePointRecord.knowledge_point_id,
                        AnswerRecord.bloom_level,
                        func.count(),
                    )
                    .join(
                        AnswerRecord,
                        AnswerRecord.question_id
                        == QuestionKnowledgePointRecord.question_id,
                    )
                    .join(
                        QuestionRecord,
                        QuestionRecord.id == AnswerRecord.question_id,
                    )
                    .outerjoin(
                        ReferenceGradeRecord,
                        ReferenceGradeRecord.answer_record_id
                        == AnswerRecord.id,
                    )
                    .where(
                        AnswerRecord.user_id == user_id,
                        scored_answer_filter(),
                    )
                    .group_by(
                        QuestionKnowledgePointRecord.knowledge_point_id,
                        AnswerRecord.bloom_level,
                    )
                )
            ).all()
        }
        subjects: dict[UUID, dict[str, object]] = {}
        for point, chapter, subject in point_rows:
            subject_value = subjects.setdefault(
                subject.id,
                {
                    "id": str(subject.id),
                    "code": subject.code,
                    "name": subject.name,
                    "knowledge_points": [],
                },
            )
            points = subject_value["knowledge_points"]
            assert isinstance(points, list)
            levels: list[dict[str, object]] = []
            for bloom in point.bloom_levels:
                mastery = masteries.get((point.id, bloom))
                value = settings.p_init if mastery is None else float(mastery.value)
                level_count = counts.get((point.id, bloom), 0)
                levels.append(
                    {
                        "bloom_level": bloom,
                        "value": value,
                        "window_rate": None if mastery is None else float(mastery.window_rate or 0),
                        "version": 0 if mastery is None else mastery.version,
                        "answered_count": level_count,
                        "updated_at": None if mastery is None else mastery.updated_at.isoformat(),
                        **mastery_flags(value, settings),
                    }
                )
            overall = sum(float(str(level["value"])) for level in levels) / len(levels)
            points.append(
                {
                    "id": str(point.id),
                    "code": point.code,
                    "name": point.name,
                    "chapter_id": str(chapter.id),
                    "chapter_code": chapter.code,
                    "chapter_name": chapter.name,
                    "chapter_sort_order": chapter.sort_order,
                    "overall": overall,
                    "answered_count": sum(
                        int(str(level["answered_count"])) for level in levels
                    ),
                    "is_recommendation_candidate": overall < settings.recommendation_threshold,
                    "levels": levels,
                }
            )
        return {"subjects": list(subjects.values())}

    async def history(
        self,
        user_id: UUID,
        knowledge_point_id: UUID,
        page: int,
        size: int,
    ) -> dict[str, object]:
        point = await self._session.get(KnowledgePointRecord, knowledge_point_id)
        if point is None:
            raise ValueError("知识点不存在")
        conditions = [
            MasteryHistoryRecord.user_id == user_id,
            MasteryHistoryRecord.knowledge_point_id == knowledge_point_id,
        ]
        total = int(
            await self._session.scalar(
                select(func.count())
                .select_from(MasteryHistoryRecord)
                .where(*conditions)
            )
            or 0
        )
        rows = list(
            await self._session.scalars(
                select(MasteryHistoryRecord)
                .where(*conditions)
                .order_by(
                    MasteryHistoryRecord.created_at.desc(),
                    MasteryHistoryRecord.id.desc(),
                )
                .offset((page - 1) * size)
                .limit(size)
            )
        )
        return {
            "items": [
                {
                    "id": str(row.id),
                    "knowledge_point_id": str(point.id),
                    "knowledge_point_name": point.name,
                    "bloom_level": row.bloom_level,
                    "before_value": float(row.before_value),
                    "after_value": float(row.after_value),
                    "window_rate": float(row.window_rate),
                    "params_snapshot": row.params_snapshot,
                    "is_positive": row.after_value >= row.before_value,
                    "created_at": row.created_at.isoformat(),
                }
                for row in rows
            ],
            "total": total,
            "page": page,
            "size": size,
        }
