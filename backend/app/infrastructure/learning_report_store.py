"""学情看板的只读聚合查询。"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from typing import cast
from uuid import UUID

from sqlalchemy import ColumnElement, case, func, select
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
    DIFFICULTY_ORDER,
    build_trend,
    compute_calibration,
    compute_digestion,
    compute_streak,
    ratio,
)
from app.infrastructure.attempt_models import AnswerRecord, ReferenceGradeRecord
from app.infrastructure.knowledge_models import SubjectRecord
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
        )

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
