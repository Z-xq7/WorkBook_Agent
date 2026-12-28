"""参考评分任务的领取、完成副作用、失败与重试持久化。"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.attribution_service import (
    AttributionService,
    insufficient_attribution,
)
from app.application.reference_grade_ports import ReferenceGradeJob
from app.domain.knowledge import Difficulty
from app.domain.preset import attempt_correct_rate
from app.domain.questions import QuestionType
from app.domain.reference_grade import ReferenceGradeOutcome
from app.domain.user_settings import UserPreferences
from app.infrastructure.attempt_models import AnswerRecord, ReferenceGradeRecord
from app.infrastructure.attribution_store import SqlAlchemyAttributionStore
from app.infrastructure.mastery_store import SqlAlchemyMasteryStore
from app.infrastructure.preset_models import PresetPaperAttemptRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
)
from app.infrastructure.user_settings_store import load_user_preferences
from app.infrastructure.wrong_review_store import WrongReviewStore

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 2
FAILURE_MESSAGE = "AI 参考评分暂时不可用，请稍后重试"


def _job_student_text(answer: dict[str, object]) -> str:
    value = answer.get("text")
    return value if isinstance(value, str) else ""


class SqlAlchemyReferenceGradeStore:
    def __init__(
        self,
        session: AsyncSession,
        *,
        reference_mastery_default: bool = True,
    ) -> None:
        self._session = session
        self._default_preferences = UserPreferences(
            reference_mastery_enabled=reference_mastery_default
        )

    async def expire_stale(
        self,
        *,
        now: datetime,
        stale_seconds: float,
    ) -> int:
        cutoff = now - timedelta(seconds=stale_seconds)
        async with self._session.begin():
            rows = list(
                await self._session.scalars(
                    select(ReferenceGradeRecord)
                    .where(
                        ReferenceGradeRecord.status == "running",
                        ReferenceGradeRecord.claimed_at.is_not(None),
                        ReferenceGradeRecord.claimed_at < cutoff,
                    )
                    .with_for_update(skip_locked=True)
                )
            )
            for row in rows:
                if row.attempts < MAX_ATTEMPTS:
                    row.status = "pending"
                    row.worker_id = None
                    row.claimed_at = None
                else:
                    row.status = "failed"
                    row.error_message = FAILURE_MESSAGE
                    row.completed_at = now
                row.updated_at = now
            return len(rows)

    async def claim_pending(
        self,
        *,
        worker_id: str,
        limit: int,
        now: datetime,
    ) -> list[ReferenceGradeJob]:
        async with self._session.begin():
            rows = list(
                await self._session.scalars(
                    select(ReferenceGradeRecord)
                    .where(ReferenceGradeRecord.status == "pending")
                    .order_by(
                        ReferenceGradeRecord.created_at,
                        ReferenceGradeRecord.id,
                    )
                    .with_for_update(skip_locked=True)
                    .limit(limit)
                )
            )
            jobs: list[ReferenceGradeJob] = []
            for row in rows:
                row.status = "running"
                row.attempts += 1
                row.worker_id = worker_id
                row.claimed_at = now
                row.updated_at = now
                answer = await self._session.get(
                    AnswerRecord, row.answer_record_id
                )
                if answer is None:
                    row.status = "failed"
                    row.error_message = FAILURE_MESSAGE
                    row.completed_at = now
                    continue
                item = await self._session.get(
                    ExerciseItemRecord, answer.exercise_item_id
                )
                if item is None:
                    row.status = "failed"
                    row.error_message = FAILURE_MESSAGE
                    row.completed_at = now
                    continue
                jobs.append(
                    ReferenceGradeJob(
                        grade_id=row.id,
                        answer_record_id=row.answer_record_id,
                        exercise_id=row.exercise_id,
                        user_id=row.user_id,
                        snapshot=dict(item.snapshot),
                        student_text=_job_student_text(dict(answer.answer)),
                    )
                )
            return jobs

    async def complete(
        self,
        job: ReferenceGradeJob,
        outcome: ReferenceGradeOutcome,
        *,
        mastery_weight: float,
        today: date | None = None,
    ) -> bool:
        now = datetime.now(UTC)
        async with self._session.begin():
            grade = await self._session.scalar(
                select(ReferenceGradeRecord)
                .where(ReferenceGradeRecord.id == job.grade_id)
                .with_for_update()
            )
            if grade is None or grade.status != "running":
                return False
            answer = await self._session.scalar(
                select(AnswerRecord)
                .where(AnswerRecord.id == grade.answer_record_id)
                .with_for_update()
            )
            if answer is None:
                return False
            item = await self._session.get(
                ExerciseItemRecord, answer.exercise_item_id
            )
            if item is None:
                return False
            preferences = await load_user_preferences(
                self._session,
                answer.user_id,
                defaults=self._default_preferences,
            )
            snapshot = dict(item.snapshot)
            grade.status = "completed"
            grade.score = outcome.score
            grade.points = [
                {
                    "text": point.text,
                    "hit": point.hit,
                    "similarity": point.similarity,
                }
                for point in outcome.points
            ]
            grade.reason = outcome.reason
            grade.model = outcome.model
            grade.prompt_version = outcome.prompt_version
            grade.error_message = None
            grade.completed_at = now
            grade.updated_at = now
            answer.is_correct = outcome.passed
            answer.score = Decimal(str(outcome.ratio))
            item.is_correct = outcome.passed
            primary_point_id = await self._session.scalar(
                select(QuestionKnowledgePointRecord.knowledge_point_id).where(
                    QuestionKnowledgePointRecord.question_id == answer.question_id,
                    QuestionKnowledgePointRecord.is_primary.is_(True),
                )
            )
            if primary_point_id is None:
                answer.attribution = insufficient_attribution(
                    current_kp_id=UUID(int=0),
                    bloom_level=answer.bloom_level,
                    computed_at=now,
                )
            else:
                answer.attribution = await AttributionService(
                    store=SqlAlchemyAttributionStore(self._session)
                ).diagnose(
                    user_id=answer.user_id,
                    current_kp_id=primary_point_id,
                    bloom_level=answer.bloom_level,
                )
            if outcome.passed:
                exercise = await self._session.scalar(
                    select(ExerciseRecord)
                    .where(ExerciseRecord.id == grade.exercise_id)
                    .with_for_update()
                )
                if exercise is not None:
                    exercise.correct_count = (exercise.correct_count or 0) + 1
                    exercise.updated_at = now
                    attempt = await self._session.scalar(
                        select(PresetPaperAttemptRecord)
                        .where(
                            PresetPaperAttemptRecord.exercise_id == exercise.id
                        )
                        .with_for_update()
                    )
                    if attempt is not None:
                        attempt.correct_count = (attempt.correct_count or 0) + 1
                        attempt.correct_rate = attempt_correct_rate(
                            attempt.correct_count, exercise.total_count
                        )
            else:
                from app.core.beijing_time import beijing_today

                await WrongReviewStore(self._session).record_wrong_answer(
                    answer,
                    item,
                    today or beijing_today(),
                )
            if preferences.reference_mastery_enabled and mastery_weight > 0:
                point_ids = list(
                    await self._session.scalars(
                        select(
                            QuestionKnowledgePointRecord.knowledge_point_id
                        )
                        .where(
                            QuestionKnowledgePointRecord.question_id
                            == answer.question_id
                        )
                        .order_by(
                            QuestionKnowledgePointRecord.knowledge_point_id
                        )
                    )
                )
                mastery_store = SqlAlchemyMasteryStore(self._session)
                question_type = QuestionType(str(snapshot["type"]))
                difficulty = Difficulty(str(snapshot["difficulty"]))
                for point_id in point_ids:
                    await mastery_store.apply_answer(
                        answer,
                        point_id,
                        question_type,
                        difficulty,
                        weight=mastery_weight,
                    )
            await self._session.flush()
            return True

    async def fail(self, grade_id: UUID, message: str) -> bool:
        now = datetime.now(UTC)
        async with self._session.begin():
            grade = await self._session.scalar(
                select(ReferenceGradeRecord)
                .where(ReferenceGradeRecord.id == grade_id)
                .with_for_update()
            )
            if grade is None or grade.status != "running":
                return False
            grade.status = "failed"
            grade.error_message = (message or FAILURE_MESSAGE)[:200]
            grade.completed_at = now
            grade.updated_at = now
            return True
