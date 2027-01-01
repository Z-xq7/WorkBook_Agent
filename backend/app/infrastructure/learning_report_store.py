"""学情看板的只读聚合查询。"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from typing import cast
from uuid import UUID

from sqlalchemy import ColumnElement, case, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.learning_report_ports import (
    LearningReportScope,
    LearningReportStore,
    LearningReportSubjectNotFound,
    LearningReportSubjectView,
    LearningReportSummary,
    LearningReportView,
)
from app.core.beijing_time import BEIJING
from app.domain.learning_report import (
    ACTIVITY_DAYS,
    DIFFICULTY_ORDER,
    ActivityCalendar,
    PeriodComparison,
    WeakPointUnit,
    build_activity,
    build_period_stats,
    build_trend,
    classify_weak_point_moves,
    compute_calibration,
    compute_digestion,
    compute_mastery_delta,
    compute_streak,
    ratio,
)
from app.infrastructure.attempt_models import AnswerRecord, ReferenceGradeRecord
from app.infrastructure.knowledge_models import (
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.mastery_models import (
    MasteryHistoryRecord,
    MasteryRecord,
)
from app.infrastructure.question_models import ExerciseItemRecord, QuestionRecord
from app.infrastructure.scored_answers import scored_answer_filter
from app.infrastructure.wrong_review_models import WrongQuestionRecord


def _as_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


class SqlAlchemyLearningReportStore(LearningReportStore):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @staticmethod
    def _scored_answer_filter() -> ColumnElement[bool]:
        """参考评分题仅在完成评分或空作答时计入学习报告。"""

        return scored_answer_filter()

    async def report(
        self,
        user_id: UUID,
        subject_id: UUID | None,
        days: int,
        today: date,
    ) -> LearningReportView:
        subject = await self._subject(subject_id)
        window_start = today - timedelta(days=days - 1)
        subject_filter = (
            [QuestionRecord.subject_id == subject_id] if subject_id is not None else []
        )

        practice_days, total_answered, total_correct = await self._lifetime_counts(
            user_id, subject_filter
        )
        window_start_at = datetime.combine(window_start, time.min, tzinfo=BEIJING)
        window_end_at = datetime.combine(today + timedelta(days=1), time.min, tzinfo=BEIJING)
        daily_counts = await self._daily_counts(
            user_id, subject_filter, window_start_at, window_end_at
        )
        trend = build_trend(window_start, days, daily_counts)
        window_answered = sum(point.answered for point in trend)
        window_correct = sum(point.correct for point in trend)
        today_answered = daily_counts.get(today, (0, 0))[0]
        active_days = await self._answered_days(user_id, subject_filter)

        wrong_counts = await self._wrong_counts(user_id, subject_filter)
        calibration_counts = await self._calibration_counts(user_id, subject_filter)
        previous_end = window_start - timedelta(days=1)
        previous_start = previous_end - timedelta(days=days - 1)
        previous_start_at = datetime.combine(
            previous_start, time.min, tzinfo=BEIJING
        )
        previous_counts = await self._daily_counts(
            user_id, subject_filter, previous_start_at, window_start_at
        )
        mastery_pairs = await self._mastery_pairs(
            user_id, subject_id, window_start_at
        )
        weak_units = await self._weak_point_units(
            user_id, subject_id, window_start_at, window_end_at
        )
        comparison = PeriodComparison(
            current=build_period_stats(window_start, today, daily_counts),
            previous=build_period_stats(
                previous_start, previous_end, previous_counts
            ),
            mastery_delta=compute_mastery_delta(mastery_pairs),
            weak_points=classify_weak_point_moves(weak_units),
        )
        return LearningReportView(
            scope=LearningReportScope(
                days=days,
                window_start=window_start,
                window_end=today,
                subject=subject,
            ),
            summary=LearningReportSummary(
                practice_days=practice_days,
                total_answered=total_answered,
                overall_correct_rate=ratio(total_correct, total_answered),
                window_answered=window_answered,
                window_correct_rate=ratio(window_correct, window_answered),
                today_answered=today_answered,
                streak_days=compute_streak(active_days, today),
            ),
            trend=tuple(trend),
            wrong_digestion=compute_digestion(wrong_counts),
            difficulty_calibration=compute_calibration(calibration_counts),
            comparison=comparison,
        )

    async def activity(
        self,
        user_id: UUID,
        subject_id: UUID | None,
        today: date,
    ) -> ActivityCalendar:
        await self._subject(subject_id)
        start = today - timedelta(days=ACTIVITY_DAYS - 1)
        start_at = datetime.combine(start, time.min, tzinfo=BEIJING)
        end_at = datetime.combine(today + timedelta(days=1), time.min, tzinfo=BEIJING)
        subject_filter = (
            [QuestionRecord.subject_id == subject_id] if subject_id is not None else []
        )
        daily_counts = await self._daily_counts(
            user_id, subject_filter, start_at, end_at
        )
        return build_activity(start, ACTIVITY_DAYS, daily_counts)

    async def _mastery_pairs(
        self,
        user_id: UUID,
        subject_id: UUID | None,
        window_start_at: datetime,
    ) -> list[tuple[float, float]]:
        """返回窗口开始前有历史基线的同一批 (基线, 当前) 掌握度单元。"""

        params: dict[str, object] = {
            "user_id": user_id,
            "start_at": window_start_at,
        }
        subject_clause = ""
        if subject_id is not None:
            params["subject_id"] = subject_id
            subject_clause = " AND kp.subject_id = :subject_id"
        baseline_rows = (
            await self._session.execute(
                text(
                    "SELECT DISTINCT ON (mh.knowledge_point_id, mh.bloom_level) "
                    "mh.knowledge_point_id, mh.bloom_level, mh.after_value "
                    "FROM mastery_history mh "
                    "JOIN knowledge_points kp ON kp.id = mh.knowledge_point_id "
                    "WHERE mh.user_id = :user_id "
                    "AND mh.created_at < :start_at"
                    + subject_clause
                    + " ORDER BY mh.knowledge_point_id, mh.bloom_level, "
                    "mh.created_at DESC, mh.id DESC"
                ),
                params,
            )
        ).all()
        if not baseline_rows:
            return []
        baselines = {
            (row[0], str(row[1])): float(row[2]) for row in baseline_rows
        }
        current_query = select(
            MasteryRecord.knowledge_point_id,
            MasteryRecord.bloom_level,
            MasteryRecord.value,
        ).where(MasteryRecord.user_id == user_id)
        if subject_id is not None:
            current_query = current_query.join(
                KnowledgePointRecord,
                KnowledgePointRecord.id == MasteryRecord.knowledge_point_id,
            ).where(KnowledgePointRecord.subject_id == subject_id)
        current_rows = (await self._session.execute(current_query)).all()
        pairs: list[tuple[float, float]] = []
        for kp_id, bloom_level, value in current_rows:
            key = (kp_id, str(bloom_level))
            baseline = baselines.get(key)
            if baseline is None:
                continue
            pairs.append((baseline, float(value)))
        return pairs

    async def _weak_point_units(
        self,
        user_id: UUID,
        subject_id: UUID | None,
        window_start_at: datetime,
        window_end_at: datetime,
    ) -> list[WeakPointUnit]:
        """按知识点聚合窗口内掌握度历史：首条 before 与末条 after 的均值。"""

        conditions = [
            MasteryHistoryRecord.user_id == user_id,
            MasteryHistoryRecord.created_at >= window_start_at,
            MasteryHistoryRecord.created_at < window_end_at,
        ]
        if subject_id is not None:
            conditions.append(KnowledgePointRecord.subject_id == subject_id)
        rows = (
            await self._session.execute(
                select(
                    MasteryHistoryRecord.knowledge_point_id,
                    KnowledgePointRecord.code,
                    KnowledgePointRecord.name,
                    MasteryHistoryRecord.bloom_level,
                    MasteryHistoryRecord.before_value,
                    MasteryHistoryRecord.after_value,
                )
                .select_from(MasteryHistoryRecord)
                .join(
                    KnowledgePointRecord,
                    KnowledgePointRecord.id
                    == MasteryHistoryRecord.knowledge_point_id,
                )
                .where(*conditions)
                .order_by(
                    MasteryHistoryRecord.knowledge_point_id,
                    MasteryHistoryRecord.bloom_level,
                    MasteryHistoryRecord.created_at,
                    MasteryHistoryRecord.id,
                )
            )
        ).all()
        units: dict[tuple[UUID, str], list[object]] = {}
        for kp_id, _code, _name, bloom_level, before, after in rows:
            key = (kp_id, str(bloom_level))
            entry = units.get(key)
            if entry is None:
                units[key] = [before, after, _code, _name]
            else:
                entry[1] = after
        by_kp: dict[UUID, list[list[object]]] = {}
        for (kp_id, _bloom), entry in units.items():
            by_kp.setdefault(kp_id, []).append(entry)
        result: list[WeakPointUnit] = []
        for _kp_id, entries in by_kp.items():
            before_mean = sum(float(str(item[0])) for item in entries) / len(entries)
            after_mean = sum(float(str(item[1])) for item in entries) / len(entries)
            first = entries[0]
            result.append(
                WeakPointUnit(
                    kp_code=str(first[2]),
                    kp_name=str(first[3]),
                    before=round(before_mean, 3),
                    after=round(after_mean, 3),
                )
            )
        return result

    async def _subject(self, subject_id: UUID | None) -> LearningReportSubjectView | None:
        if subject_id is None:
            return None
        row = (
            await self._session.execute(
                select(SubjectRecord.id, SubjectRecord.name).where(
                    SubjectRecord.id == subject_id
                )
            )
        ).one_or_none()
        if row is None:
            raise LearningReportSubjectNotFound()
        return LearningReportSubjectView(id=row[0], name=row[1])

    async def _lifetime_counts(
        self,
        user_id: UUID,
        subject_filter: Sequence[ColumnElement[bool]],
    ) -> tuple[int, int, int]:
        day_expr = func.date(func.timezone("Asia/Shanghai", AnswerRecord.created_at))
        row = (
            await self._session.execute(
                select(
                    func.count(func.distinct(day_expr)),
                    func.count(AnswerRecord.id),
                    func.count(AnswerRecord.id).filter(AnswerRecord.is_correct.is_(True)),
                )
                .select_from(AnswerRecord)
                .join(QuestionRecord, QuestionRecord.id == AnswerRecord.question_id)
                .outerjoin(
                    ReferenceGradeRecord,
                    ReferenceGradeRecord.answer_record_id == AnswerRecord.id,
                )
                .where(
                    AnswerRecord.user_id == user_id,
                    *subject_filter,
                    self._scored_answer_filter(),
                )
            )
        ).one()
        return int(row[0]), int(row[1]), int(row[2])

    async def _answered_days(
        self,
        user_id: UUID,
        subject_filter: Sequence[ColumnElement[bool]],
    ) -> set[date]:
        """全历史有有效作答的北京自然日集合，口径与累计统计一致。"""

        day_expr = func.date(func.timezone("Asia/Shanghai", AnswerRecord.created_at))
        rows = await self._session.execute(
            select(day_expr)
            .select_from(AnswerRecord)
            .join(QuestionRecord, QuestionRecord.id == AnswerRecord.question_id)
            .outerjoin(
                ReferenceGradeRecord,
                ReferenceGradeRecord.answer_record_id == AnswerRecord.id,
            )
            .where(
                AnswerRecord.user_id == user_id,
                *subject_filter,
                self._scored_answer_filter(),
            )
            .group_by(day_expr)
        )
        return {_as_date(row[0]) for row in rows}

    async def _daily_counts(
        self,
        user_id: UUID,
        subject_filter: Sequence[ColumnElement[bool]],
        window_start_at: datetime,
        window_end_at: datetime,
    ) -> dict[date, tuple[int, int]]:
        day_expr = func.date(func.timezone("Asia/Shanghai", AnswerRecord.created_at))
        rows = await self._session.execute(
            select(
                day_expr.label("day"),
                func.count(AnswerRecord.id),
                func.count(AnswerRecord.id).filter(AnswerRecord.is_correct.is_(True)),
            )
            .select_from(AnswerRecord)
            .join(QuestionRecord, QuestionRecord.id == AnswerRecord.question_id)
            .outerjoin(
                ReferenceGradeRecord,
                ReferenceGradeRecord.answer_record_id == AnswerRecord.id,
            )
            .where(
                AnswerRecord.user_id == user_id,
                AnswerRecord.created_at >= window_start_at,
                AnswerRecord.created_at < window_end_at,
                *subject_filter,
                self._scored_answer_filter(),
            )
            .group_by(day_expr)
        )
        return {
            _as_date(day): (cast(int, answered), cast(int, correct))
            for day, answered, correct in rows
        }

    async def _wrong_counts(
        self,
        user_id: UUID,
        subject_filter: Sequence[ColumnElement[bool]],
    ) -> dict[str, int]:
        rows = await self._session.execute(
            select(WrongQuestionRecord.status, func.count(WrongQuestionRecord.id))
            .select_from(WrongQuestionRecord)
            .join(QuestionRecord, QuestionRecord.id == WrongQuestionRecord.question_id)
            .where(WrongQuestionRecord.user_id == user_id, *subject_filter)
            .group_by(WrongQuestionRecord.status)
        )
        return {str(status): int(count) for status, count in rows}

    async def _calibration_counts(
        self,
        user_id: UUID,
        subject_filter: Sequence[ColumnElement[bool]],
    ) -> dict[str, tuple[int, int]]:
        tier_values = [difficulty.value for difficulty in DIFFICULTY_ORDER]
        snapshot_tier = ExerciseItemRecord.snapshot.op("->>")("self_assessed_difficulty")
        tier_expr = case(
            (snapshot_tier.in_(tier_values), snapshot_tier),
            else_=AnswerRecord.difficulty,
        )
        rows = await self._session.execute(
            select(
                tier_expr.label("tier"),
                func.count(AnswerRecord.id),
                func.count(AnswerRecord.id).filter(AnswerRecord.is_correct.is_(True)),
            )
            .select_from(AnswerRecord)
            .join(QuestionRecord, QuestionRecord.id == AnswerRecord.question_id)
            .join(
                ExerciseItemRecord,
                ExerciseItemRecord.id == AnswerRecord.exercise_item_id,
            )
            .outerjoin(
                ReferenceGradeRecord,
                ReferenceGradeRecord.answer_record_id == AnswerRecord.id,
            )
            .where(
                AnswerRecord.user_id == user_id,
                *subject_filter,
                self._scored_answer_filter(),
            )
            .group_by(tier_expr)
        )
        return {
            str(tier): (cast(int, answered), cast(int, correct))
            for tier, answered, correct in rows
            if tier in tier_values
        }
