"""题库质量统计的 PostgreSQL 只读聚合查询。"""

from __future__ import annotations

from collections import defaultdict
from typing import Any
from uuid import UUID

from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.question_stats_ports import (
    FeedbackHotQuestionView,
    KnowledgePointCountView,
    QuestionDifficultyCountView,
    QuestionSourceCountView,
    QuestionStatsOverview,
    QuestionStatsSubjectNotFound,
    QuestionStatsSubjectView,
    QuestionStatsView,
    QuestionStatusCountView,
)
from app.domain.question_feedback import (
    FeedbackStatus,
    feedback_type_label,
)
from app.domain.question_stats import (
    DIFFICULTY_LABELS,
    DIFFICULTY_ORDER,
    FEEDBACK_TOP_LIMIT,
    POOL_STATUSES,
    QUESTION_STATUS_LABELS,
    SOURCE_LABELS,
    SOURCE_ORDER,
    STATUS_ORDER,
    pick_top_feedback_type,
    preview_stem,
    question_type_label,
)
from app.domain.questions import (
    QuestionStatus,
    QuestionType,
    QuestionVisibility,
)
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.question_feedback_models import QuestionFeedbackRecord
from app.infrastructure.question_models import (
    QuestionKnowledgePointRecord,
    QuestionRecord,
)


class SqlAlchemyQuestionStatsStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def stats_for_subject(self, subject_id: UUID) -> QuestionStatsView:
        subject = await self._session.scalar(
            select(SubjectRecord).where(SubjectRecord.id == subject_id)
        )
        if subject is None:
            raise QuestionStatsSubjectNotFound()

        status_counts = await self._status_counts(subject.id)
        pool_statuses = [status.value for status in POOL_STATUSES]
        pool_total = sum(
            status_counts[status.value]
            for status in POOL_STATUSES
        )
        overview = QuestionStatsOverview(
            pool_total=pool_total,
            pending_public=await self._pending_public(subject.id),
            revision_backlog=await self._revision_backlog(subject.id),
            pending_feedback=await self._pending_feedback(subject.id),
        )
        difficulty_counts = await self._difficulty_counts(
            subject.id, pool_statuses
        )
        source_counts = await self._source_counts(subject.id, pool_statuses)
        knowledge_points = await self._knowledge_point_counts(
            subject.id, pool_statuses
        )
        feedback_top = await self._feedback_top(subject.id, pool_statuses)

        return QuestionStatsView(
            subject=QuestionStatsSubjectView(
                id=subject.id,
                code=subject.code,
                name=subject.name,
                is_active=subject.is_active,
            ),
            overview=overview,
            status_distribution=tuple(
                QuestionStatusCountView(
                    status=status,
                    label=QUESTION_STATUS_LABELS[status.value],
                    count=status_counts[status.value],
                )
                for status in STATUS_ORDER
            ),
            difficulty_distribution=tuple(
                QuestionDifficultyCountView(
                    difficulty=difficulty,
                    label=DIFFICULTY_LABELS[difficulty.value],
                    count=difficulty_counts[difficulty.value],
                )
                for difficulty in DIFFICULTY_ORDER
            ),
            source_distribution=tuple(
                QuestionSourceCountView(
                    source=source,
                    label=SOURCE_LABELS[source.value],
                    count=source_counts[source.value],
                )
                for source in SOURCE_ORDER
            ),
            knowledge_points=knowledge_points,
            feedback_top=feedback_top,
        )

    async def _scalar_count(self, statement: Any) -> int:
        value: Any = await self._session.scalar(statement)
        return int(value or 0)

    async def _status_counts(self, subject_id: UUID) -> dict[str, int]:
        counts = {status.value: 0 for status in STATUS_ORDER}
        rows = (
            await self._session.execute(
                select(QuestionRecord.status, func.count())
                .where(
                    QuestionRecord.subject_id == subject_id,
                    QuestionRecord.is_deleted.is_(False),
                )
                .group_by(QuestionRecord.status)
            )
        ).all()
        for status, count in rows:
            counts[str(status)] = int(count)
        return counts

    async def _pending_public(self, subject_id: UUID) -> int:
        return await self._scalar_count(
            select(func.count())
            .select_from(QuestionRecord)
            .where(
                QuestionRecord.subject_id == subject_id,
                QuestionRecord.is_deleted.is_(False),
                QuestionRecord.status == QuestionStatus.AUTO_PASSED.value,
                QuestionRecord.visibility == QuestionVisibility.PRIVATE.value,
            )
        )

    async def _revision_backlog(self, subject_id: UUID) -> int:
        revision_condition = or_(
            QuestionRecord.status == QuestionStatus.SUSPENDED.value,
            and_(
                QuestionRecord.status != QuestionStatus.DISCARDED.value,
                exists(
                    select(QuestionFeedbackRecord.id).where(
                        QuestionFeedbackRecord.question_id
                        == QuestionRecord.id,
                        QuestionFeedbackRecord.status
                        == FeedbackStatus.PENDING.value,
                    )
                ),
            ),
        )
        return await self._scalar_count(
            select(func.count())
            .select_from(QuestionRecord)
            .where(
                QuestionRecord.subject_id == subject_id,
                QuestionRecord.is_deleted.is_(False),
                revision_condition,
            )
        )

    async def _pending_feedback(self, subject_id: UUID) -> int:
        return await self._scalar_count(
            select(func.count())
            .select_from(QuestionFeedbackRecord)
            .join(
                QuestionRecord,
                QuestionRecord.id == QuestionFeedbackRecord.question_id,
            )
            .where(
                QuestionRecord.subject_id == subject_id,
                QuestionRecord.is_deleted.is_(False),
                QuestionRecord.status != QuestionStatus.DISCARDED.value,
                QuestionFeedbackRecord.status == FeedbackStatus.PENDING.value,
            )
        )

    async def _difficulty_counts(
        self, subject_id: UUID, pool_statuses: list[str]
    ) -> dict[str, int]:
        counts = {difficulty.value: 0 for difficulty in DIFFICULTY_ORDER}
        rows = (
            await self._session.execute(
                select(QuestionRecord.difficulty, func.count())
                .where(
                    QuestionRecord.subject_id == subject_id,
                    QuestionRecord.is_deleted.is_(False),
                    QuestionRecord.status.in_(pool_statuses),
                )
                .group_by(QuestionRecord.difficulty)
            )
        ).all()
        for difficulty, count in rows:
            counts[str(difficulty)] = int(count)
        return counts

    async def _source_counts(
        self, subject_id: UUID, pool_statuses: list[str]
    ) -> dict[str, int]:
        counts = {source.value: 0 for source in SOURCE_ORDER}
        rows = (
            await self._session.execute(
                select(QuestionRecord.source, func.count())
                .where(
                    QuestionRecord.subject_id == subject_id,
                    QuestionRecord.is_deleted.is_(False),
                    QuestionRecord.status.in_(pool_statuses),
                )
                .group_by(QuestionRecord.source)
            )
        ).all()
        for source, count in rows:
            counts[str(source)] = int(count)
        return counts

    async def _knowledge_point_counts(
        self, subject_id: UUID, pool_statuses: list[str]
    ) -> tuple[KnowledgePointCountView, ...]:
        points = (
            await self._session.execute(
                select(KnowledgePointRecord, ChapterRecord.name)
                .join(
                    ChapterRecord,
                    ChapterRecord.id == KnowledgePointRecord.chapter_id,
                )
                .where(KnowledgePointRecord.subject_id == subject_id)
                .order_by(
                    ChapterRecord.sort_order.asc(),
                    ChapterRecord.code.asc(),
                    KnowledgePointRecord.sort_order.asc(),
                    KnowledgePointRecord.code.asc(),
                )
            )
        ).all()
        count_rows = (
            await self._session.execute(
                select(
                    QuestionKnowledgePointRecord.knowledge_point_id,
                    func.count(),
                )
                .join(
                    QuestionRecord,
                    QuestionRecord.id
                    == QuestionKnowledgePointRecord.question_id,
                )
                .where(
                    QuestionRecord.subject_id == subject_id,
                    QuestionRecord.is_deleted.is_(False),
                    QuestionRecord.status.in_(pool_statuses),
                )
                .group_by(QuestionKnowledgePointRecord.knowledge_point_id)
            )
        ).all()
        counts = {
            point_id: int(count)
            for point_id, count in count_rows
        }
        return tuple(
            KnowledgePointCountView(
                id=point.id,
                code=point.code,
                name=point.name,
                chapter_id=point.chapter_id,
                chapter_name=chapter_name,
                is_active=point.is_active,
                count=counts.get(point.id, 0),
            )
            for point, chapter_name in points
        )

    async def _feedback_top(
        self, subject_id: UUID, pool_statuses: list[str]
    ) -> tuple[FeedbackHotQuestionView, ...]:
        top_rows = (
            await self._session.execute(
                select(
                    QuestionFeedbackRecord.question_id,
                    func.count(),
                    func.count(
                        case(
                            (
                                QuestionFeedbackRecord.status
                                == FeedbackStatus.PENDING.value,
                                1,
                            )
                        )
                    ),
                    func.max(QuestionFeedbackRecord.created_at),
                )
                .join(
                    QuestionRecord,
                    QuestionRecord.id
                    == QuestionFeedbackRecord.question_id,
                )
                .where(
                    QuestionRecord.subject_id == subject_id,
                    QuestionRecord.is_deleted.is_(False),
                    QuestionRecord.status.in_(pool_statuses),
                )
                .group_by(QuestionFeedbackRecord.question_id)
                .order_by(
                    func.count().desc(),
                    func.max(QuestionFeedbackRecord.created_at).desc(),
                    QuestionFeedbackRecord.question_id.asc(),
                )
                .limit(FEEDBACK_TOP_LIMIT)
            )
        ).all()
        if not top_rows:
            return ()
        question_ids = [question_id for question_id, _total, _pending, _at in top_rows]
        records = {
            record.id: record
            for record in await self._session.scalars(
                select(QuestionRecord).where(
                    QuestionRecord.id.in_(question_ids)
                )
            )
        }
        type_counts: dict[UUID, dict[str, int]] = defaultdict(dict)
        type_rows = (
            await self._session.execute(
                select(
                    QuestionFeedbackRecord.question_id,
                    QuestionFeedbackRecord.feedback_type,
                    func.count(),
                )
                .where(QuestionFeedbackRecord.question_id.in_(question_ids))
                .group_by(
                    QuestionFeedbackRecord.question_id,
                    QuestionFeedbackRecord.feedback_type,
                )
            )
        ).all()
        for question_id, feedback_type, count in type_rows:
            type_counts[question_id][str(feedback_type)] = int(count)

        items: list[FeedbackHotQuestionView] = []
        for question_id, total, pending, latest_at in top_rows:
            record = records[question_id]
            top_type = pick_top_feedback_type(type_counts.get(question_id, {}))
            status_label = (
                QUESTION_STATUS_LABELS.get(record.status) or record.status
            )
            items.append(
                FeedbackHotQuestionView(
                    question_id=record.id,
                    stem_preview=preview_stem(record.stem),
                    type=QuestionType(record.type),
                    type_label=question_type_label(record.type),
                    status=QuestionStatus(record.status),
                    status_label=status_label,
                    visibility=QuestionVisibility(record.visibility),
                    feedback_count=int(total),
                    pending_feedback_count=int(pending),
                    top_feedback_type=top_type,
                    top_feedback_type_label=(
                        feedback_type_label(top_type)
                        if top_type is not None
                        else None
                    ),
                    latest_feedback_at=latest_at,
                )
            )
        return tuple(items)
