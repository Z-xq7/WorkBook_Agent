"""题目审核队列的 PostgreSQL 查询。"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import String, and_, cast, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.application.review_ports import (
    BatchReviewIssue,
    BatchReviewItemCommand,
    BatchReviewReceipt,
    QuestionNotFound,
    ReviewCommand,
    ReviewPointView,
    ReviewQueueCounts,
    ReviewQueueItemView,
    ReviewQueueKind,
    ReviewQueuePage,
    ReviewQueueQuery,
    ReviewResult,
    ReviewSort,
    ReviewSubjectView,
    SuspendCommand,
)
from app.core.beijing_time import beijing_today
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.question_feedback import (
    FeedbackResolution,
    FeedbackStatus,
)
from app.domain.questions import (
    ChoiceOption,
    QuestionAnswer,
    QuestionStatus,
    QuestionType,
    QuestionVisibility,
    normalize_question_stem,
)
from app.domain.review import (
    QuestionStateInvalid,
    ReviewAction,
    ReviewConflict,
    ReviewContent,
    ReviewQuestionState,
    apply_review_action,
)
from app.infrastructure.generation_models import TaskStepRecord
from app.infrastructure.knowledge_models import AuditLogRecord, KnowledgePointRecord, SubjectRecord
from app.infrastructure.question_feedback_models import QuestionFeedbackRecord
from app.infrastructure.question_models import (
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.wrong_review_store import WrongReviewStore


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
        question_ids = [question.id for question, _subject in rows]
        feedback_counts: dict[UUID, int] = {}
        if question_ids:
            feedback_counts = {
                question_id: int(count)
                for question_id, count in (
                    await self._session.execute(
                        select(
                            QuestionFeedbackRecord.question_id,
                            func.count(),
                        )
                        .where(
                            QuestionFeedbackRecord.question_id.in_(
                                question_ids
                            ),
                            QuestionFeedbackRecord.status
                            == FeedbackStatus.PENDING.value,
                        )
                        .group_by(QuestionFeedbackRecord.question_id)
                    )
                ).all()
            }
        counts = ReviewQueueCounts(
            pending=await self._count(
                QuestionStatus.AUTO_PASSED,
                QuestionVisibility.PRIVATE,
            ),
            revision=await self._count_revision(),
        )
        return ReviewQueuePage(
            items=tuple(
                self._map_item(
                    question,
                    subject,
                    points[question.id],
                    feedback_count=feedback_counts.get(question.id, 0),
                )
                for question, subject in rows
            ),
            total=int(total),
            page=query.page,
            size=query.size,
            counts=counts,
        )

    async def resolve(self, command: ReviewCommand) -> ReviewResult:
        token = uuid4()
        async with self._session.begin():
            record = await self._session.scalar(
                select(QuestionRecord)
                .where(
                    QuestionRecord.id == command.question_id,
                    QuestionRecord.is_deleted.is_(False),
                )
                .with_for_update()
            )
            if record is None:
                raise QuestionNotFound("审核题目不存在")
            state = await self._state_for(record)
            before = _audit_fields(record)
            mutation = apply_review_action(
                state,
                action=command.action,
                expected_version=command.expected_version,
                patch=command.patch,
            )
            now = datetime.now(UTC)
            record.status = mutation.status.value
            record.visibility = mutation.visibility.value
            record.version = mutation.version
            record.previous_status = mutation.previous_status
            record.previous_visibility = mutation.previous_visibility
            record.updated_at = now
            if mutation.question is not None:
                question = mutation.question
                record.type = question.type.value
                record.stem = question.stem
                record.normalized_stem_hash = hashlib.sha256(
                    normalize_question_stem(question.stem).encode("utf-8")
                ).hexdigest()
                record.options = [
                    option.model_dump(mode="json") for option in question.options
                ]
                record.answer = question.answer.model_dump(mode="json")
                record.analysis = question.analysis
                record.error_cause_hint = question.error_cause_hint
                record.difficulty = question.difficulty.value
                record.bloom_level = question.bloom_level.value
                record.self_assessed_difficulty = (
                    question.self_assessed_difficulty.value
                )
                record.embedding = None
                record.embedding_model = None
                record.embedding_dimension = None
            if command.action in {
                ReviewAction.SUSPEND,
                ReviewAction.DISCARD,
            }:
                await WrongReviewStore(self._session).cancel_for_question(record.id)
            elif command.action in {
                ReviewAction.RESTORE,
                ReviewAction.EDIT_RESTORE,
            }:
                await WrongReviewStore(self._session).restore_for_question(
                    record.id,
                    beijing_today(),
                )
            if command.action in {
                ReviewAction.RESTORE,
                ReviewAction.EDIT_RESTORE,
                ReviewAction.DISCARD,
                ReviewAction.REJECT,
            }:
                await self._resolve_pending_feedbacks(
                    question_id=record.id,
                    actor_id=command.actor_id,
                    now=now,
                    rejected=command.action
                    in {
                        ReviewAction.RESTORE,
                        ReviewAction.EDIT_RESTORE,
                    },
                    note=(
                        "管理员恢复题目"
                        if command.action
                        in {
                            ReviewAction.RESTORE,
                            ReviewAction.EDIT_RESTORE,
                        }
                        else "管理员废弃题目"
                    ),
                )
            after = {
                **_audit_fields(record),
                **({"reason": command.reason} if command.reason else {}),
            }
            self._session.add(
                AuditLogRecord(
                    id=token,
                    actor_id=command.actor_id,
                    action=f"question.{command.action.value}",
                    target_type="question",
                    target_id=record.id,
                    before=before,
                    after=after,
                )
            )
            return ReviewResult(
                id=record.id,
                status=mutation.status,
                visibility=mutation.visibility,
                version=mutation.version,
                updated_at=now,
            )

    async def suspend(self, command: SuspendCommand) -> ReviewResult:
        return await self.resolve(
            ReviewCommand(
                question_id=command.question_id,
                actor_id=command.actor_id,
                expected_version=command.expected_version,
                action=ReviewAction.SUSPEND,
                patch=None,
                reason=command.reason,
            )
        )

    async def resolve_batch(
        self,
        *,
        action: ReviewAction,
        items: tuple[BatchReviewItemCommand, ...],
        actor_id: UUID,
        reason: str | None,
    ) -> BatchReviewReceipt:
        resolved: list[ReviewResult] = []
        conflicts: list[BatchReviewIssue] = []
        unavailable: list[BatchReviewIssue] = []
        for item in items:
            try:
                result = await self.resolve(
                    ReviewCommand(
                        question_id=item.id,
                        actor_id=actor_id,
                        expected_version=item.version,
                        action=action,
                        patch=None,
                        reason=reason,
                    )
                )
            except ReviewConflict as error:
                conflicts.append(
                    BatchReviewIssue(
                        id=item.id,
                        code=error.code,
                        current_version=error.current_version,
                    )
                )
            except (QuestionNotFound, QuestionStateInvalid) as error:
                unavailable.append(
                    BatchReviewIssue(id=item.id, code=error.code)
                )
            else:
                resolved.append(result)
        return BatchReviewReceipt(
            resolved=tuple(resolved),
            conflicts=tuple(conflicts),
            unavailable=tuple(unavailable),
        )

    def _conditions(
        self,
        query: ReviewQueueQuery,
    ) -> list[ColumnElement[bool]]:
        conditions: list[ColumnElement[bool]] = [
            QuestionRecord.is_deleted.is_(False)
        ]
        if query.filters.question_id is not None:
            conditions.append(QuestionRecord.id == query.filters.question_id)
            return conditions
        if query.queue is ReviewQueueKind.PENDING:
            conditions.extend(
                [
                    QuestionRecord.status == QuestionStatus.AUTO_PASSED.value,
                    QuestionRecord.visibility == QuestionVisibility.PRIVATE.value,
                ]
            )
        else:
            conditions.append(self._revision_condition())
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

    @staticmethod
    def _revision_condition() -> ColumnElement[bool]:
        return or_(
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

    async def _count_revision(self) -> int:
        return int(
            await self._session.scalar(
                select(func.count())
                .select_from(QuestionRecord)
                .where(
                    QuestionRecord.is_deleted.is_(False),
                    self._revision_condition(),
                )
            )
            or 0
        )

    async def _resolve_pending_feedbacks(
        self,
        *,
        question_id: UUID,
        actor_id: UUID,
        now: datetime,
        rejected: bool,
        note: str,
    ) -> None:
        rows = list(
            await self._session.scalars(
                select(QuestionFeedbackRecord)
                .where(
                    QuestionFeedbackRecord.question_id == question_id,
                    QuestionFeedbackRecord.status
                    == FeedbackStatus.PENDING.value,
                )
                .with_for_update()
            )
        )
        for feedback in rows:
            before = {
                "status": feedback.status,
                "resolution_kind": feedback.resolution_kind,
                "resolution_note": feedback.resolution_note,
            }
            if rejected:
                feedback.status = FeedbackStatus.REJECTED.value
                feedback.resolution_kind = None
            else:
                feedback.status = FeedbackStatus.ADOPTED.value
                feedback.resolution_kind = (
                    FeedbackResolution.QUESTION_DISCARDED.value
                )
            feedback.resolution_note = note
            feedback.resolved_by = actor_id
            feedback.resolved_at = now
            self._session.add(
                AuditLogRecord(
                    id=uuid4(),
                    actor_id=actor_id,
                    action=(
                        "feedback.rejected_by_restore"
                        if rejected
                        else "feedback.question_discarded"
                    ),
                    target_type="question_feedback",
                    target_id=feedback.id,
                    before=before,
                    after={
                        "status": feedback.status,
                        "resolution_kind": feedback.resolution_kind,
                        "resolution_note": feedback.resolution_note,
                    },
                )
            )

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
        *,
        feedback_count: int = 0,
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
            feedback_count=feedback_count,
            created_at=question.created_at,
            updated_at=question.updated_at,
        )

    async def state_for(self, record: QuestionRecord) -> ReviewQuestionState:
        return await self._state_for(record)

    async def _state_for(
        self,
        record: QuestionRecord,
    ) -> ReviewQuestionState:
        subject = await self._session.get(SubjectRecord, record.subject_id)
        rows = list(
            (
                await self._session.execute(
                    select(QuestionKnowledgePointRecord, KnowledgePointRecord)
                    .join(
                        KnowledgePointRecord,
                        KnowledgePointRecord.id
                        == QuestionKnowledgePointRecord.knowledge_point_id,
                    )
                    .where(
                        QuestionKnowledgePointRecord.question_id == record.id
                    )
                    .order_by(
                        QuestionKnowledgePointRecord.is_primary.desc(),
                        KnowledgePointRecord.sort_order,
                        KnowledgePointRecord.id,
                    )
                )
            ).all()
        )
        primary = next(
            (point for relation, point in rows if relation.is_primary),
            None,
        )
        if subject is None or primary is None:
            raise QuestionStateInvalid("题目缺少合法课程或主考点")
        return ReviewQuestionState(
            id=record.id,
            type=QuestionType(record.type),
            subject_code=subject.code,
            knowledge_point_codes=tuple(point.code for _relation, point in rows),
            primary_knowledge_point_code=primary.code,
            allowed_bloom_levels=tuple(
                BloomLevel(level) for level in primary.bloom_levels
            ),
            content=ReviewContent(
                stem=record.stem,
                options=tuple(
                    ChoiceOption.model_validate(option)
                    for option in record.options
                ),
                answer=QuestionAnswer.model_validate(record.answer),
                analysis=record.analysis,
                error_cause_hint=record.error_cause_hint,
                difficulty=Difficulty(record.difficulty),
                bloom_level=BloomLevel(record.bloom_level),
                self_assessed_difficulty=Difficulty(
                    record.self_assessed_difficulty
                ),
            ),
            status=QuestionStatus(record.status),
            visibility=QuestionVisibility(record.visibility),
            version=record.version,
            previous_status=record.previous_status,
            previous_visibility=record.previous_visibility,
            updated_at=record.updated_at,
        )


def _audit_fields(record: QuestionRecord) -> dict[str, object]:
    return {
        "status": record.status,
        "visibility": record.visibility,
        "version": record.version,
        "stem": record.stem,
        "options": list(record.options),
        "answer": dict(record.answer),
        "analysis": record.analysis,
        "error_cause_hint": record.error_cause_hint,
        "difficulty": record.difficulty,
        "bloom_level": record.bloom_level,
        "self_assessed_difficulty": record.self_assessed_difficulty,
    }
