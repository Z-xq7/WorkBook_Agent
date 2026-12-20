"""题目审核队列的 PostgreSQL 查询。"""

from __future__ import annotations

from collections import defaultdict
from uuid import UUID

from sqlalchemy import String, cast, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.application.review_ports import (
    ReviewPointView,
    ReviewQueueCounts,
    ReviewQueueItemView,
    ReviewQueueKind,
    ReviewQueuePage,
    ReviewQueueQuery,
    ReviewSort,
    ReviewSubjectView,
)
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import (
    ChoiceOption,
    QuestionAnswer,
    QuestionStatus,
    QuestionType,
    QuestionVisibility,
)
from app.infrastructure.generation_models import TaskStepRecord
from app.infrastructure.knowledge_models import KnowledgePointRecord, SubjectRecord
from app.infrastructure.question_models import (
    QuestionKnowledgePointRecord,
    QuestionRecord,
)


class SqlAlchemyReviewStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_queue(self, query: ReviewQueueQuery) -> ReviewQueuePage:
        if query.page < 1 or not 1 <= query.size <= 100:
            raise ValueError("审核队列分页参数无效")
        conditions = self._conditions(query)
        total = (
            await self._session.scalar(
                select(func.count())
                .select_from(QuestionRecord)
                .where(*conditions)
            )
            or 0
        )
        order = {
            ReviewSort.QUALITY_DESC: (
                QuestionRecord.quality_score.desc().nulls_last(),
                QuestionRecord.created_at.desc(),
                QuestionRecord.id.desc(),
            ),
            ReviewSort.OLDEST: (
                QuestionRecord.created_at.asc(),
                QuestionRecord.id.asc(),
            ),
            ReviewSort.NEWEST: (
                QuestionRecord.created_at.desc(),
                QuestionRecord.id.desc(),
            ),
        }[query.sort]
        rows = list(
            (
                await self._session.execute(
                    select(QuestionRecord, SubjectRecord)
                    .join(SubjectRecord, SubjectRecord.id == QuestionRecord.subject_id)
                    .where(*conditions)
                    .order_by(*order)
                    .offset((query.page - 1) * query.size)
                    .limit(query.size)
                )
            ).all()
        )
        points = await self._points_for(
            [question.id for question, _subject in rows]
        )
        counts = ReviewQueueCounts(
            pending=await self._count(
                QuestionStatus.AUTO_PASSED,
                QuestionVisibility.PRIVATE,
            ),
            revision=await self._count(QuestionStatus.SUSPENDED, None),
        )
        return ReviewQueuePage(
            items=tuple(
                self._map_item(question, subject, points[question.id])
                for question, subject in rows
            ),
            total=int(total),
            page=query.page,
            size=query.size,
            counts=counts,
        )

    def _conditions(
        self,
        query: ReviewQueueQuery,
    ) -> list[ColumnElement[bool]]:
        conditions: list[ColumnElement[bool]] = [
            QuestionRecord.is_deleted.is_(False)
        ]
        if query.queue is ReviewQueueKind.PENDING:
            conditions.extend(
                [
                    QuestionRecord.status == QuestionStatus.AUTO_PASSED.value,
                    QuestionRecord.visibility == QuestionVisibility.PRIVATE.value,
                ]
            )
        else:
            conditions.append(
                QuestionRecord.status == QuestionStatus.SUSPENDED.value
            )
        filters = query.filters
        if filters.subject_id is not None:
            conditions.append(QuestionRecord.subject_id == filters.subject_id)
        if filters.question_type is not None:
            conditions.append(
                QuestionRecord.type == str(filters.question_type)
            )
        if filters.model:
            conditions.append(QuestionRecord.source_model == filters.model)
        if filters.knowledge_point_id is not None:
            conditions.append(
                exists(
                    select(QuestionKnowledgePointRecord.question_id).where(
                        QuestionKnowledgePointRecord.question_id
                        == QuestionRecord.id,
                        QuestionKnowledgePointRecord.knowledge_point_id
                        == filters.knowledge_point_id,
                    )
                )
            )
        if filters.task_id is not None:
            conditions.append(
                exists(
                    select(TaskStepRecord.id).where(
                        TaskStepRecord.task_id == filters.task_id,
                        TaskStepRecord.stage == "persisting",
                        TaskStepRecord.status == "passed",
                        TaskStepRecord.detail["question_id"].astext
                        == cast(QuestionRecord.id, String),
                    )
                )
            )
        return conditions

    async def _count(
        self,
        status: QuestionStatus,
        visibility: QuestionVisibility | None,
    ) -> int:
        conditions: list[ColumnElement[bool]] = [
            QuestionRecord.is_deleted.is_(False),
            QuestionRecord.status == status.value,
        ]
        if visibility is not None:
            conditions.append(QuestionRecord.visibility == visibility.value)
        return int(
            await self._session.scalar(
                select(func.count())
                .select_from(QuestionRecord)
                .where(*conditions)
            )
            or 0
        )

    async def _points_for(
        self,
        question_ids: list[UUID],
    ) -> dict[UUID, tuple[ReviewPointView, ...]]:
        grouped: dict[UUID, list[ReviewPointView]] = defaultdict(list)
        if not question_ids:
            return {}
        rows = (
            await self._session.execute(
                select(
                    QuestionKnowledgePointRecord,
                    KnowledgePointRecord,
                )
                .join(
                    KnowledgePointRecord,
                    KnowledgePointRecord.id
                    == QuestionKnowledgePointRecord.knowledge_point_id,
                )
                .where(
                    QuestionKnowledgePointRecord.question_id.in_(question_ids)
                )
                .order_by(
                    QuestionKnowledgePointRecord.is_primary.desc(),
                    KnowledgePointRecord.sort_order,
                    KnowledgePointRecord.id,
                )
            )
        ).all()
        for relation, point in rows:
            grouped[relation.question_id].append(
                ReviewPointView(
                    id=point.id,
                    code=point.code,
                    name=point.name,
                    is_primary=relation.is_primary,
                )
            )
        return {key: tuple(value) for key, value in grouped.items()}

    @staticmethod
    def _map_item(
        question: QuestionRecord,
        subject: SubjectRecord,
        points: tuple[ReviewPointView, ...],
    ) -> ReviewQueueItemView:
        return ReviewQueueItemView(
            id=question.id,
            type=QuestionType(question.type),
            stem=question.stem,
            options=tuple(
                ChoiceOption.model_validate(option)
                for option in question.options
            ),
            answer=QuestionAnswer.model_validate(question.answer),
            analysis=question.analysis,
            error_cause_hint=question.error_cause_hint,
            difficulty=Difficulty(question.difficulty),
            bloom_level=BloomLevel(question.bloom_level),
            self_assessed_difficulty=Difficulty(
                question.self_assessed_difficulty
            ),
            subject=ReviewSubjectView(
                id=subject.id,
                code=subject.code,
                name=subject.name,
            ),
            knowledge_points=points,
            status=QuestionStatus(question.status),
            visibility=QuestionVisibility(question.visibility),
            version=question.version,
            owner_id=question.owner_id,
            quality_score=(
                None
                if question.quality_score is None
                else float(question.quality_score)
            ),
            quality_detail=(
                None
                if question.quality_detail is None
                else dict(question.quality_detail)
            ),
            source_model=question.source_model,
            previous_status=question.previous_status,
            previous_visibility=question.previous_visibility,
            created_at=question.created_at,
            updated_at=question.updated_at,
        )
