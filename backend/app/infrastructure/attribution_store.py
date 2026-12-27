"""从 PostgreSQL 加载归因所需的掌握度、图谱与近期作答。"""

from __future__ import annotations

from collections import defaultdict
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.attribution_ports import (
    AttributionContext,
    AttributionPointState,
)
from app.domain.mastery import MasteryParams
from app.infrastructure.attempt_models import AnswerRecord, ReferenceGradeRecord
from app.infrastructure.knowledge_models import (
    KnowledgePointRecord,
    KnowledgeRelationRecord,
)
from app.infrastructure.mastery_models import MasteryRecord
from app.infrastructure.question_models import (
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.scored_answers import scored_answer_filter


class SqlAlchemyAttributionStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def load_context(
        self,
        *,
        user_id: UUID,
        current_kp_id: UUID,
        bloom_level: str,
        recent_limit: int,
    ) -> AttributionContext:
        params = MasteryParams()
        current_point = await self._session.scalar(
            select(KnowledgePointRecord).where(
                KnowledgePointRecord.id == current_kp_id
            )
        )
        if current_point is None:
            missing = AttributionPointState(
                kp_id=current_kp_id,
                kp_name="未知考点",
                mastery=None,
                mastery_degraded=False,
                recent_accuracy=None,
                recent_sample_count=0,
            )
            return AttributionContext(current=missing, predecessors=())

        predecessor_rows = list(
            (
                await self._session.execute(
                    select(KnowledgeRelationRecord, KnowledgePointRecord)
                    .join(
                        KnowledgePointRecord,
                        KnowledgePointRecord.id
                        == KnowledgeRelationRecord.prerequisite_id,
                    )
                    .where(
                        KnowledgeRelationRecord.knowledge_point_id
                        == current_kp_id
                    )
                    .order_by(
                        KnowledgeRelationRecord.strength.desc(),
                        KnowledgePointRecord.id,
                    )
                )
            ).all()
        )
        all_kp_ids = [current_kp_id, *(
            point.id for _relation, point in predecessor_rows
        )]
        masteries = list(
            await self._session.scalars(
                select(MasteryRecord).where(
                    MasteryRecord.user_id == user_id,
                    MasteryRecord.knowledge_point_id.in_(all_kp_ids),
                )
            )
        )
        by_unit = {
            (item.knowledge_point_id, item.bloom_level): float(item.value)
            for item in masteries
        }
        ranked = (
            select(
                QuestionKnowledgePointRecord.knowledge_point_id.label("kp_id"),
                AnswerRecord.is_correct.label("is_correct"),
                func.row_number()
                .over(
                    partition_by=QuestionKnowledgePointRecord.knowledge_point_id,
                    order_by=(
                        AnswerRecord.created_at.desc(),
                        AnswerRecord.id.desc(),
                    ),
                )
                .label("sample_rank"),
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
                ReferenceGradeRecord.answer_record_id == AnswerRecord.id,
            )
            .where(
                AnswerRecord.user_id == user_id,
                AnswerRecord.bloom_level == bloom_level,
                QuestionKnowledgePointRecord.knowledge_point_id.in_(all_kp_ids),
                scored_answer_filter(),
            )
            .subquery()
        )
        recent_rows = (
            await self._session.execute(
                select(ranked.c.kp_id, ranked.c.is_correct)
                .where(ranked.c.sample_rank <= recent_limit)
                .order_by(ranked.c.kp_id, ranked.c.sample_rank)
            )
        ).all()
        recent_by_kp: dict[UUID, list[bool]] = defaultdict(list)
        for raw_kp_id, correct in recent_rows:
            kp_id = UUID(str(raw_kp_id))
            recent_by_kp[kp_id].append(bool(correct))

        current_mastery = by_unit.get((current_kp_id, bloom_level))
        accuracy, count = _accuracy(recent_by_kp[current_kp_id])
        current = AttributionPointState(
            kp_id=current_point.id,
            kp_name=current_point.name,
            mastery=(
                None
                if current_mastery is None
                else round(current_mastery, 3)
            ),
            mastery_degraded=False,
            recent_accuracy=accuracy,
            recent_sample_count=count,
        )
        predecessors: list[AttributionPointState] = []
        for relation, point in predecessor_rows:
            exact = by_unit.get((point.id, bloom_level))
            degraded = exact is None
            if exact is None:
                levels = tuple(str(level) for level in point.bloom_levels)
                values = [
                    by_unit.get((point.id, level), params.p_init)
                    for level in levels
                ]
                mastery = (
                    round(sum(values) / len(values), 3)
                    if values
                    else None
                )
            else:
                mastery = round(exact, 3)
            accuracy, count = _accuracy(recent_by_kp[point.id])
            predecessors.append(
                AttributionPointState(
                    kp_id=point.id,
                    kp_name=point.name,
                    mastery=mastery,
                    mastery_degraded=degraded,
                    recent_accuracy=accuracy,
                    recent_sample_count=count,
                    relation_strength=float(relation.strength),
                )
            )
        return AttributionContext(
            current=current,
            predecessors=tuple(predecessors),
        )


def _accuracy(values: list[bool]) -> tuple[float | None, int]:
    if not values:
        return None, 0
    return round(sum(values) / len(values), 3), len(values)
