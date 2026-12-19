"""从练习不可变快照读取学生可见字段。"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.exercise_ports import (
    ExerciseDetailView,
    ExerciseItemView,
    ExerciseNotFound,
    ExerciseSubjectView,
)
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import ChoiceOption, QuestionType
from app.infrastructure.knowledge_models import SubjectRecord
from app.infrastructure.question_models import ExerciseItemRecord, ExerciseRecord


class SqlAlchemyExerciseStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_for_user(
        self,
        exercise_id: UUID,
        user_id: UUID,
    ) -> ExerciseDetailView:
        exercise = await self._session.scalar(
            select(ExerciseRecord).where(
                ExerciseRecord.id == exercise_id,
                ExerciseRecord.user_id == user_id,
            )
        )
        if exercise is None:
            raise ExerciseNotFound
        subject = await self._session.get(SubjectRecord, exercise.subject_id)
        if subject is None:
            raise ExerciseNotFound
        records = list(
            await self._session.scalars(
                select(ExerciseItemRecord)
                .where(ExerciseItemRecord.exercise_id == exercise.id)
                .order_by(ExerciseItemRecord.seq)
            )
        )
        return ExerciseDetailView(
            id=exercise.id,
            subject=ExerciseSubjectView(
                id=subject.id,
                code=subject.code,
                name=subject.name,
            ),
            source=exercise.source,
            status=exercise.status,
            total_count=exercise.total_count,
            started_at=exercise.started_at,
            submitted_at=exercise.submitted_at,
            items=tuple(_map_item(record) for record in records),
        )


def _map_item(record: ExerciseItemRecord) -> ExerciseItemView:
    snapshot = record.snapshot
    raw_options = snapshot.get("options")
    if not isinstance(raw_options, list):
        raise ValueError("练习题目选项数据无效")
    raw_codes = snapshot.get("knowledge_point_codes")
    if not isinstance(raw_codes, list) or not all(
        isinstance(code, str) for code in raw_codes
    ):
        raise ValueError("练习题目考点数据无效")
    disclaimer = snapshot.get("disclaimer")
    return ExerciseItemView(
        id=record.id,
        seq=record.seq,
        question_id=record.question_id,
        type=QuestionType(str(snapshot["type"])),
        stem=str(snapshot["stem"]),
        options=tuple(
            ChoiceOption.model_validate(option) for option in raw_options
        ),
        difficulty=Difficulty(str(snapshot["difficulty"])),
        bloom_level=BloomLevel(str(snapshot["bloom_level"])),
        knowledge_point_codes=tuple(raw_codes),
        primary_knowledge_point_code=str(
            snapshot["primary_knowledge_point_code"]
        ),
        disclaimer=(
            disclaimer
            if isinstance(disclaimer, str) and disclaimer
            else "AI 生成，仅供练习参考"
        ),
    )
