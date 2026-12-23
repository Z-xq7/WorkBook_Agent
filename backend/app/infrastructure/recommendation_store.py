"""薄弱点推荐的数据集批量加载与存储适配。"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.attribution import AttributionConclusion
from app.domain.knowledge import BloomLevel
from app.domain.recommendation import (
    RECENT_WINDOW_DAYS,
    RecommendationPointState,
    StoredAttribution,
)
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.generation_store import SqlAlchemyGenerationTaskStore
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.mastery_models import MasteryRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    QuestionKnowledgePointRecord,
)


async def load_recommendation_points(
    session: AsyncSession,
    *,
    user_id: UUID,
    subject_id: UUID | None,
    now: datetime,
) -> tuple[RecommendationPointState, ...]:
    """固定五次查询加载推荐所需的启用考点、掌握度、近期统计与同层归因。"""

    point_query = (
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
            SubjectRecord.code,
            ChapterRecord.sort_order,
            ChapterRecord.code,
            KnowledgePointRecord.sort_order,
            KnowledgePointRecord.code,
        )
    )
    if subject_id is not None:
        point_query = point_query.where(SubjectRecord.id == subject_id)
    point_rows = list((await session.execute(point_query)).all())
    if not point_rows:
        return ()
    point_ids = [point.id for point, _chapter, _subject in point_rows]
    cutoff = now - timedelta(days=RECENT_WINDOW_DAYS)

    mastery_rows = list(
        await session.scalars(
            select(MasteryRecord).where(
                MasteryRecord.user_id == user_id,
                MasteryRecord.knowledge_point_id.in_(point_ids),
            )
        )
    )
    masteries_by_kp: dict[UUID, dict[BloomLevel, float]] = {}
    for row in mastery_rows:
        try:
            level = BloomLevel(row.bloom_level)
        except ValueError:
            continue
        masteries_by_kp.setdefault(row.knowledge_point_id, {})[level] = float(row.value)

    recent_rows = (
        await session.execute(
            select(
                QuestionKnowledgePointRecord.knowledge_point_id,
                func.count().label("sample_count"),
                func.count().filter(AnswerRecord.is_correct.is_(True)).label("correct_count"),
            )
            .join(
                AnswerRecord,
                AnswerRecord.question_id == QuestionKnowledgePointRecord.question_id,
            )
            .where(
                AnswerRecord.user_id == user_id,
                AnswerRecord.created_at >= cutoff,
                QuestionKnowledgePointRecord.knowledge_point_id.in_(point_ids),
            )
            .group_by(QuestionKnowledgePointRecord.knowledge_point_id)
        )
    ).all()
    recent_by_kp = {
        kp_id: (int(correct_count), int(sample_count))
        for kp_id, sample_count, correct_count in recent_rows
    }

    last_rows = (
        await session.execute(
            select(
                QuestionKnowledgePointRecord.knowledge_point_id,
                func.max(AnswerRecord.created_at),
            )
            .join(
                AnswerRecord,
                AnswerRecord.question_id == QuestionKnowledgePointRecord.question_id,
            )
            .where(
                AnswerRecord.user_id == user_id,
                QuestionKnowledgePointRecord.knowledge_point_id.in_(point_ids),
            )
            .group_by(QuestionKnowledgePointRecord.knowledge_point_id)
        )
    ).all()
    last_by_kp = {kp_id: last_at for kp_id, last_at in last_rows}

    current_kp_text = AnswerRecord.attribution["current_kp_id"].astext
    attribution_bloom = AnswerRecord.attribution["bloom_level"].astext
    ranked_attributions = (
        select(
            current_kp_text.label("current_kp_id"),
            attribution_bloom.label("bloom_level"),
            AnswerRecord.attribution.label("attribution"),
            func.row_number()
            .over(
                partition_by=(current_kp_text, attribution_bloom),
                order_by=(
                    AnswerRecord.created_at.desc(),
                    ExerciseItemRecord.seq.desc(),
                    AnswerRecord.id.desc(),
                ),
            )
            .label("sample_rank"),
        )
        .join(
            ExerciseItemRecord,
            ExerciseItemRecord.id == AnswerRecord.exercise_item_id,
        )
        .where(
            AnswerRecord.user_id == user_id,
            AnswerRecord.attribution.is_not(None),
        )
        .subquery()
    )
    attribution_rows = (
        await session.execute(
            select(
                ranked_attributions.c.current_kp_id,
                ranked_attributions.c.bloom_level,
                ranked_attributions.c.attribution,
            ).where(
                ranked_attributions.c.sample_rank == 1,
                ranked_attributions.c.current_kp_id.in_([str(value) for value in point_ids]),
            )
        )
    ).all()
    attributions_by_kp: dict[UUID, dict[BloomLevel, StoredAttribution]] = {}
    for raw_kp_id, raw_bloom, raw_attribution in attribution_rows:
        try:
            kp_id = UUID(str(raw_kp_id))
            level = BloomLevel(str(raw_bloom))
        except ValueError:
            continue
        parsed = _parse_attribution(raw_attribution)
        if parsed is None:
            continue
        attributions_by_kp.setdefault(kp_id, {})[level] = parsed

    states: list[RecommendationPointState] = []
    for point, chapter, subject in point_rows:
        levels = _canonical_levels(point.bloom_levels)
        if not levels:
            continue
        correct_count, sample_count = recent_by_kp.get(point.id, (0, 0))
        states.append(
            RecommendationPointState(
                kp_id=point.id,
                kp_code=point.code,
                kp_name=point.name,
                subject_id=subject.id,
                subject_name=subject.name,
                subject_order=subject.sort_order,
                chapter_id=chapter.id,
                chapter_name=chapter.name,
                chapter_order=chapter.sort_order,
                kp_order=point.sort_order,
                bloom_levels=levels,
                masteries=masteries_by_kp.get(point.id, {}),
                recent_correct=correct_count,
                recent_sample_count=sample_count,
                last_practiced_at=last_by_kp.get(point.id),
                attributions=attributions_by_kp.get(point.id, {}),
            )
        )
    return tuple(states)


class SqlAlchemyRecommendationStore(SqlAlchemyGenerationTaskStore):
    """查询推荐数据集；一键生成复用生成任务仓储的事务与统一校验。"""

    async def load_points(
        self,
        *,
        user_id: UUID,
        subject_id: UUID | None,
        now: datetime,
    ) -> tuple[RecommendationPointState, ...]:
        async with self._session.begin():
            return await load_recommendation_points(
                self._session,
                user_id=user_id,
                subject_id=subject_id,
                now=now,
            )


def _canonical_levels(raw: list[str]) -> tuple[BloomLevel, ...]:
    allowed: set[BloomLevel] = set()
    for value in raw:
        try:
            allowed.add(BloomLevel(str(value)))
        except ValueError:
            continue
    return tuple(level for level in BloomLevel if level in allowed)


def _parse_attribution(raw: object) -> StoredAttribution | None:
    if not isinstance(raw, dict):
        return None
    conclusion_raw = raw.get("conclusion")
    reason = raw.get("reason")
    suspect_raw = raw.get("suspect_kp_id")
    try:
        conclusion = AttributionConclusion(str(conclusion_raw))
    except ValueError:
        return None
    if not isinstance(reason, str):
        return None
    suspect_kp_id: UUID | None = None
    if suspect_raw is not None:
        try:
            suspect_kp_id = UUID(str(suspect_raw))
        except ValueError:
            return None
    return StoredAttribution(
        conclusion=conclusion,
        suspect_kp_id=suspect_kp_id,
        reason=reason,
    )
