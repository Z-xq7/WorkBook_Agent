"""题库质量统计的 PostgreSQL 只读聚合查询。"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.question_stats_ports import (
    FeedbackHotQuestionView,
    GenerationGateCountView,
    KnowledgePointCountView,
    QuestionDifficultyCountView,
    QuestionSourceCountView,
    QuestionStatsOverview,
    QuestionStatsSubjectNotFound,
    QuestionStatsSubjectView,
    QuestionStatsTrend,
    QuestionStatsTrendPoint,
    QuestionStatsView,
    QuestionStatusCountView,
)
from app.core.beijing_time import BEIJING, beijing_today
from app.domain.question_feedback import (
    FeedbackStatus,
    feedback_type_label,
)
from app.domain.question_stats import (
    DEFAULT_TREND_WINDOW_DAYS,
    DIFFICULTY_LABELS,
    DIFFICULTY_ORDER,
    FEEDBACK_TOP_LIMIT,
    GENERATE_GATE_ORDER,
    POOL_STATUSES,
    QUESTION_STATUS_LABELS,
    REVIEW_PASS_ACTIONS,
    REVIEW_REJECT_ACTIONS,
    SOURCE_LABELS,
    SOURCE_ORDER,
    STATUS_ORDER,
    generate_gate_label,
    pick_top_feedback_type,
    preview_stem,
    question_type_label,
)
from app.domain.questions import (
    QuestionStatus,
    QuestionType,
    QuestionVisibility,
)
from app.infrastructure.generation_models import (
    GenerationTaskRecord,
    TaskStepRecord,
)
from app.infrastructure.knowledge_models import (
    AuditLogRecord,
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.question_feedback_models import QuestionFeedbackRecord
from app.infrastructure.question_models import (
    QuestionKnowledgePointRecord,
    QuestionRecord,
)


def _as_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _as_int(value: object) -> int:
    if isinstance(value, int):
        return value
    return int(str(value))


class SqlAlchemyQuestionStatsStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def stats_for_subject(
        self,
        subject_id: UUID,
        *,
        days: int = DEFAULT_TREND_WINDOW_DAYS,
    ) -> QuestionStatsView:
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
        trend = await self._trend(subject.id, days)
        generation_gates = await self._generation_gates(subject.id, days)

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
            trend=trend,
            generation_gates=generation_gates,
        )

    def _window(self, days: int) -> tuple[date, date, datetime]:
        today = beijing_today()
        start_date = today - timedelta(days=days - 1)
        start_at = datetime.combine(start_date, time.min, tzinfo=BEIJING)
        return start_date, today, start_at

    async def _trend(self, subject_id: UUID, days: int) -> QuestionStatsTrend:
        start_date, today, start_at = self._window(days)
        new_questions = await self._daily_count_questions(
            func.date(func.timezone("Asia/Shanghai", QuestionRecord.created_at)),
            [QuestionRecord.created_at >= start_at],
            subject_id=subject_id,
        )
        review_passed, review_rejected = await self._daily_review_actions(
            subject_id=subject_id, start_at=start_at
        )
        new_feedback = await self._daily_count(
            func.date(func.timezone("Asia/Shanghai", QuestionFeedbackRecord.created_at)),
            [QuestionFeedbackRecord.created_at >= start_at],
            subject_id=subject_id,
        )
        resolved_feedback = await self._daily_count(
            func.date(func.timezone("Asia/Shanghai", QuestionFeedbackRecord.resolved_at)),
            [
                QuestionFeedbackRecord.resolved_at.is_not(None),
                QuestionFeedbackRecord.resolved_at >= start_at,
            ],
            subject_id=subject_id,
        )
        points: list[QuestionStatsTrendPoint] = []
        for offset in range(days):
            current = start_date + timedelta(days=offset)
            points.append(
                QuestionStatsTrendPoint(
                    date=current,
                    new_questions=new_questions.get(current, 0),
                    review_passed=review_passed.get(current, 0),
                    review_rejected=review_rejected.get(current, 0),
                    new_feedback=new_feedback.get(current, 0),
                    resolved_feedback=resolved_feedback.get(current, 0),
                )
            )
        return QuestionStatsTrend(days=days, points=tuple(points))

    async def _daily_count(
        self,
        day_expr: Any,
        conditions: list[Any],
        *,
        subject_id: UUID,
    ) -> dict[date, int]:
        rows = (
            await self._session.execute(
                select(day_expr, func.count())
                .select_from(QuestionFeedbackRecord)
                .join(
                    QuestionRecord,
                    QuestionRecord.id == QuestionFeedbackRecord.question_id,
                )
                .where(
                    QuestionRecord.subject_id == subject_id,
                    QuestionRecord.is_deleted.is_(False),
                    *conditions,
                )
                .group_by(day_expr)
            )
        ).all()
        return {_as_date(day): _as_int(count) for day, count in rows}

    async def _daily_count_questions(
        self,
        day_expr: Any,
        conditions: list[Any],
        *,
        subject_id: UUID,
    ) -> dict[date, int]:
        rows = (
            await self._session.execute(
                select(day_expr, func.count())
                .select_from(QuestionRecord)
                .where(
                    QuestionRecord.subject_id == subject_id,
                    QuestionRecord.is_deleted.is_(False),
                    *conditions,
                )
                .group_by(day_expr)
            )
        ).all()
        return {_as_date(day): _as_int(count) for day, count in rows}

    async def _daily_review_actions(
        self, *, subject_id: UUID, start_at: datetime
    ) -> tuple[dict[date, int], dict[date, int]]:
        day_expr = func.date(
            func.timezone("Asia/Shanghai", AuditLogRecord.created_at)
        )
        bucket = case(
            (AuditLogRecord.action.in_(REVIEW_PASS_ACTIONS), "passed"),
            else_="rejected",
        )
        rows = (
            await self._session.execute(
                select(day_expr, bucket, func.count())
                .select_from(AuditLogRecord)
                .join(
                    QuestionRecord,
                    QuestionRecord.id == AuditLogRecord.target_id,
                )
                .where(
                    AuditLogRecord.target_type == "question",
                    AuditLogRecord.action.in_(
                        REVIEW_PASS_ACTIONS + REVIEW_REJECT_ACTIONS
                    ),
                    AuditLogRecord.created_at >= start_at,
                    QuestionRecord.subject_id == subject_id,
                )
                .group_by(day_expr, bucket)
            )
        ).all()
        passed: dict[date, int] = {}
        rejected: dict[date, int] = {}
        for day, kind, count in rows:
            target = passed if kind == "passed" else rejected
            target[_as_date(day)] = _as_int(count)
        return passed, rejected

    async def _generation_gates(
        self, subject_id: UUID, days: int
    ) -> tuple[GenerationGateCountView, ...]:
        _, _, start_at = self._window(days)
        rows = (
            await self._session.execute(
                select(TaskStepRecord.gate, func.count())
                .select_from(TaskStepRecord)
                .join(
                    GenerationTaskRecord,
                    GenerationTaskRecord.id == TaskStepRecord.task_id,
                )
                .where(
                    TaskStepRecord.status == "rejected",
                    TaskStepRecord.updated_at >= start_at,
                    GenerationTaskRecord.task_group == "generation",
                    GenerationTaskRecord.params.op("->>")("subject_id")
                    == str(subject_id),
                )
                .group_by(TaskStepRecord.gate)
            )
        ).all()
        counts: dict[str, int] = {}
        for gate, count in rows:
            key = str(gate or "").strip()
            counts[key] = counts.get(key, 0) + _as_int(count)
        ordered: list[str] = list(GENERATE_GATE_ORDER)
        ordered.extend(
            sorted(gate for gate in counts if gate not in GENERATE_GATE_ORDER)
        )
        return tuple(
            GenerationGateCountView(
                gate=gate,
                label=generate_gate_label(gate),
                count=counts.get(gate, 0),
            )
            for gate in ordered
            if gate in GENERATE_GATE_ORDER or counts.get(gate, 0) > 0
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
