"""今日学习计划的 SQLAlchemy 快照查询。"""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.today_plan_ports import TodayPlanSnapshot
from app.domain.today_plan import OngoingExercise, WeakPointRef
from app.infrastructure.assistant_store import AssistantRepository
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.knowledge_models import SubjectRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
)
from app.infrastructure.wrong_review_models import (
    ReviewPlanRecord,
    WrongQuestionRecord,
)


class SqlAlchemyTodayPlanStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._repo = AssistantRepository(sessions)

    async def snapshot(self, user_id: UUID, today: date) -> TodayPlanSnapshot:
        report = await self._repo.learning_report(user_id, today, days=7)
        daily_goal = await self._repo.daily_goal(user_id)
        due = await self._repo.today_review(user_id, today)
        async with self._sessions() as session:
            ongoing = await self._ongoing(session, user_id)
            flags = await self._onboarding_flags(session, user_id)
        weak_point = await self._weak_point(user_id)
        return TodayPlanSnapshot(
            today_answered=int(str(report["today_answered"])),
            streak_days=int(str(report["streak_days"])),
            daily_goal=daily_goal,
            due_review_count=int(str(due.get("due_count", 0))),
            ongoing=ongoing,
            weak_point=weak_point,
            has_exercise=flags["has_exercise"],
            practiced_in_practice_mode=flags["practiced_in_practice_mode"],
            has_wrong_question=flags["has_wrong_question"],
            completed_review=flags["completed_review"],
        )

    async def _ongoing(
        self, session: AsyncSession, user_id: UUID
    ) -> OngoingExercise | None:
        exercise = await session.scalar(
            select(ExerciseRecord)
            .where(
                ExerciseRecord.user_id == user_id,
                ExerciseRecord.status == "ongoing",
            )
            .order_by(
                ExerciseRecord.started_at.desc(), ExerciseRecord.id.desc()
            )
            .limit(1)
        )
        if exercise is None:
            return None
        subject_name = await session.scalar(
            select(SubjectRecord.name).where(
                SubjectRecord.id == exercise.subject_id
            )
        )
        answered = int(
            await session.scalar(
                select(func.count(func.distinct(AnswerRecord.exercise_item_id)))
                .select_from(AnswerRecord)
                .join(
                    ExerciseItemRecord,
                    ExerciseItemRecord.id == AnswerRecord.exercise_item_id,
                )
                .where(ExerciseItemRecord.exercise_id == exercise.id)
            )
            or 0
        )
        total = int(exercise.total_count)
        return OngoingExercise(
            exercise_id=str(exercise.id),
            subject_name=str(subject_name),
            source=str(exercise.source),
            total=total,
            answered=min(answered, total) if total > 0 else answered,
            remaining=max(0, total - answered),
        )

    async def _onboarding_flags(
        self, session: AsyncSession, user_id: UUID
    ) -> dict[str, bool]:
        has_exercise = bool(
            await session.scalar(
                select(
                    exists().where(ExerciseRecord.user_id == user_id)
                )
            )
        )
        practiced_answer = await session.scalar(
            select(AnswerRecord.id)
            .join(
                ExerciseItemRecord,
                ExerciseItemRecord.id == AnswerRecord.exercise_item_id,
            )
            .join(
                ExerciseRecord,
                ExerciseRecord.id == ExerciseItemRecord.exercise_id,
            )
            .where(
                AnswerRecord.user_id == user_id,
                ExerciseRecord.mode == "practice",
            )
            .limit(1)
        )
        practiced = practiced_answer is not None
        has_wrong = bool(
            await session.scalar(
                select(
                    exists().where(WrongQuestionRecord.user_id == user_id)
                )
            )
        )
        completed_review = bool(
            await session.scalar(
                select(
                    exists().where(
                        ReviewPlanRecord.user_id == user_id,
                        ReviewPlanRecord.status == "completed",
                    )
                )
            )
        )
        return {
            "has_exercise": has_exercise,
            "practiced_in_practice_mode": practiced,
            "has_wrong_question": has_wrong,
            "completed_review": completed_review,
        }

    async def _weak_point(self, user_id: UUID) -> WeakPointRef | None:
        now = datetime.now(UTC)
        recommendations = await self._repo.recommendations(
            user_id, None, now
        )
        if recommendations:
            first = recommendations[0]
            return WeakPointRef(
                kp_code=str(first.get("kp_code", "")),
                kp_name=str(first.get("kp_name", "")),
                path_label=str(first.get("path_label", "")),
            )
        overview = await self._repo.mastery_overview(user_id)
        subjects = overview.get("subjects")
        if not isinstance(subjects, list):
            return None
        candidates: list[dict[str, object]] = []
        for subject in subjects:
            if not isinstance(subject, dict):
                continue
            raw_points = subject.get("knowledge_points")
            if not isinstance(raw_points, list):
                continue
            for point in raw_points:
                if not isinstance(point, dict):
                    continue
                if int(str(point.get("answered_count", 0))) <= 0:
                    continue
                candidates.append(point)
        if not candidates:
            return None
        candidates.sort(
            key=lambda point: float(str(point.get("overall", 0.0)))
        )
        top = candidates[0]
        return WeakPointRef(
            kp_code=str(top.get("code", "")),
            kp_name=str(top.get("name", "")),
            path_label="",
        )

