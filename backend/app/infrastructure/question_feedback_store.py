"""题目反馈的持久化实现。"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased

from app.application.exercise_ports import ExerciseNotFound
from app.application.question_feedback_ports import (
    AdminFeedbackItemView,
    AdminFeedbackSummary,
    AdminQuestionFeedbackView,
    FeedbackCreateCommand,
    FeedbackResolveCommand,
    FeedbackResolveResult,
    FeedbackSubmitView,
    FeedbackTypeSummary,
    KnowledgePointSelection,
    MarkReadResult,
    MyFeedbackItemView,
    MyFeedbackPage,
)
from app.application.review_ports import QuestionNotFound
from app.domain.knowledge import BloomLevel
from app.domain.question_feedback import (
    FEEDBACK_TYPE_LABELS,
    SUSPENDABLE_STATUSES,
    FeedbackAdminAction,
    FeedbackAlreadyResolved,
    FeedbackKnowledgeInvalid,
    FeedbackNotAvailable,
    FeedbackNotFound,
    FeedbackNotResolved,
    FeedbackQuestionNotFound,
    FeedbackResolution,
    FeedbackStatus,
    can_accept_feedback,
    feedback_resolution_label,
    feedback_status_label,
    feedback_type_label,
    normalize_resolution_note,
    should_auto_suspend,
    validate_description,
    validate_knowledge_selection,
)
from app.domain.questions import (
    QuestionStatus,
    QuestionVisibility,
    normalize_question_stem,
)
from app.domain.review import (
    QuestionStateInvalid,
    ReviewConflict,
    ReviewPatchInvalid,
    build_edited_question,
)
from app.infrastructure.db import UserRecord
from app.infrastructure.knowledge_models import (
    AuditLogRecord,
    KnowledgePointRecord,
)
from app.infrastructure.question_feedback_models import QuestionFeedbackRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.review_store import SqlAlchemyReviewStore
from app.infrastructure.wrong_review_store import WrongReviewStore

_PREVIEW_LENGTH = 80
_MAX_KNOWLEDGE_POINTS = 5


class SqlAlchemyQuestionFeedbackStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def submit(
        self, command: FeedbackCreateCommand, *, threshold: int
    ) -> FeedbackSubmitView:
        description = validate_description(
            command.feedback_type, command.description
        )
        now = datetime.now(UTC)
        async with self._sessions() as session, session.begin():
            exercise = await session.scalar(
                select(ExerciseRecord).where(
                    ExerciseRecord.id == command.exercise_id,
                    ExerciseRecord.user_id == command.user_id,
                )
            )
            if exercise is None:
                raise ExerciseNotFound()
            item_id = await session.scalar(
                select(ExerciseItemRecord.id).where(
                    ExerciseItemRecord.exercise_id == command.exercise_id,
                    ExerciseItemRecord.question_id == command.question_id,
                )
            )
            if item_id is None:
                raise FeedbackQuestionNotFound()
            question = await session.scalar(
                select(QuestionRecord)
                .where(
                    QuestionRecord.id == command.question_id,
                    QuestionRecord.is_deleted.is_(False),
                )
                .with_for_update()
            )
            if question is None:
                raise FeedbackQuestionNotFound()
            if not can_accept_feedback(question.status):
                raise FeedbackNotAvailable()
            existing = await session.scalar(
                select(QuestionFeedbackRecord).where(
                    QuestionFeedbackRecord.user_id == command.user_id,
                    QuestionFeedbackRecord.question_id == command.question_id,
                    QuestionFeedbackRecord.feedback_type
                    == command.feedback_type,
                )
            )
            if existing is not None:
                return _submit_view(
                    existing, already_submitted=True, auto_suspended=False
                )
            feedback = QuestionFeedbackRecord(
                id=uuid4(),
                question_id=command.question_id,
                user_id=command.user_id,
                exercise_id=command.exercise_id,
                feedback_type=command.feedback_type,
                description=description,
                status=FeedbackStatus.PENDING.value,
                resolution_kind=None,
                resolution_note=None,
                resolved_by=None,
                resolved_at=None,
                read_at=None,
                created_at=now,
            )
            session.add(feedback)
            await session.flush()
            auto_suspended = False
            if question.status in SUSPENDABLE_STATUSES:
                count = int(
                    await session.scalar(
                        select(func.count())
                        .select_from(QuestionFeedbackRecord)
                        .where(
                            QuestionFeedbackRecord.question_id
                            == command.question_id,
                            QuestionFeedbackRecord.feedback_type
                            == command.feedback_type,
                            QuestionFeedbackRecord.status
                            != FeedbackStatus.REJECTED.value,
                        )
                    )
                    or 0
                )
                if should_auto_suspend(
                    question_status=question.status,
                    feedback_count=count,
                    threshold=threshold,
                ):
                    before = {
                        "status": question.status,
                        "visibility": question.visibility,
                        "version": question.version,
                    }
                    question.previous_status = question.status
                    question.previous_visibility = question.visibility
                    question.status = QuestionStatus.SUSPENDED.value
                    question.visibility = QuestionVisibility.PRIVATE.value
                    question.version += 1
                    question.updated_at = now
                    await WrongReviewStore(session).cancel_for_question(
                        question.id
                    )
                    session.add(
                        AuditLogRecord(
                            id=uuid4(),
                            actor_id=None,
                            action="question.feedback_suspend",
                            target_type="question",
                            target_id=question.id,
                            before=before,
                            after={
                                "status": question.status,
                                "visibility": question.visibility,
                                "version": question.version,
                                "previous_status": question.previous_status,
                                "previous_visibility": (
                                    question.previous_visibility
                                ),
                                "feedback_type": command.feedback_type,
                                "feedback_count": count,
                                "threshold": threshold,
                                "feedback_id": str(feedback.id),
                            },
                        )
                    )
                    auto_suspended = True
            return _submit_view(
                feedback,
                already_submitted=False,
                auto_suspended=auto_suspended,
            )

    async def list_mine(
        self,
        *,
        user_id: UUID,
        unread_only: bool,
        question_id: UUID | None,
        exercise_id: UUID | None,
        page: int,
        size: int,
    ) -> MyFeedbackPage:
        if page < 1 or not 1 <= size <= 100:
            raise ValueError("反馈分页参数无效")
        conditions = [QuestionFeedbackRecord.user_id == user_id]
        if question_id is not None:
            conditions.append(QuestionFeedbackRecord.question_id == question_id)
        if exercise_id is not None:
            conditions.append(QuestionFeedbackRecord.exercise_id == exercise_id)
        if unread_only:
            conditions.extend(
                [
                    QuestionFeedbackRecord.status
                    != FeedbackStatus.PENDING.value,
                    QuestionFeedbackRecord.read_at.is_(None),
                ]
            )
        async with self._sessions() as session:
            unread_count = int(
                await session.scalar(
                    select(func.count())
                    .select_from(QuestionFeedbackRecord)
                    .where(
                        QuestionFeedbackRecord.user_id == user_id,
                        QuestionFeedbackRecord.status
                        != FeedbackStatus.PENDING.value,
                        QuestionFeedbackRecord.read_at.is_(None),
                    )
                )
                or 0
            )
            total = int(
                await session.scalar(
                    select(func.count())
                    .select_from(QuestionFeedbackRecord)
                    .where(*conditions)
                )
                or 0
            )
            rows = (
                await session.execute(
                    select(QuestionFeedbackRecord, QuestionRecord.stem)
                    .join(
                        QuestionRecord,
                        QuestionRecord.id
                        == QuestionFeedbackRecord.question_id,
                    )
                    .where(*conditions)
                    .order_by(
                        QuestionFeedbackRecord.created_at.desc(),
                        QuestionFeedbackRecord.id.desc(),
                    )
                    .offset((page - 1) * size)
                    .limit(size)
                )
            ).all()
        return MyFeedbackPage(
            items=tuple(
                _my_item_view(record, stem) for record, stem in rows
            ),
            total=total,
            page=page,
            size=size,
            unread_count=unread_count,
        )

    async def mark_read(
        self, *, user_id: UUID, feedback_id: UUID
    ) -> MarkReadResult:
        now = datetime.now(UTC)
        async with self._sessions() as session, session.begin():
            record = await session.scalar(
                select(QuestionFeedbackRecord)
                .where(
                    QuestionFeedbackRecord.id == feedback_id,
                    QuestionFeedbackRecord.user_id == user_id,
                )
                .with_for_update()
            )
            if record is None:
                raise FeedbackNotFound()
            if record.status == FeedbackStatus.PENDING.value:
                raise FeedbackNotResolved()
            if record.read_at is None:
                record.read_at = now
            return MarkReadResult(
                id=record.id, read_at=record.read_at or now
            )

    async def mark_all_read(self, *, user_id: UUID) -> int:
        now = datetime.now(UTC)
        async with self._sessions() as session, session.begin():
            ids = list(
                await session.scalars(
                    select(QuestionFeedbackRecord.id)
                    .where(
                        QuestionFeedbackRecord.user_id == user_id,
                        QuestionFeedbackRecord.status
                        != FeedbackStatus.PENDING.value,
                        QuestionFeedbackRecord.read_at.is_(None),
                    )
                    .with_for_update()
                )
            )
            if not ids:
                return 0
            await session.execute(
                update(QuestionFeedbackRecord)
                .where(QuestionFeedbackRecord.id.in_(ids))
                .values(read_at=now)
            )
            return len(ids)

    async def list_for_question(
        self, *, question_id: UUID
    ) -> AdminQuestionFeedbackView:
        student = aliased(UserRecord)
        resolver = aliased(UserRecord)
        async with self._sessions() as session:
            exists = await session.scalar(
                select(QuestionRecord.id).where(
                    QuestionRecord.id == question_id,
                    QuestionRecord.is_deleted.is_(False),
                )
            )
            if exists is None:
                raise QuestionNotFound("题目不存在")
            rows = (
                await session.execute(
                    select(
                        QuestionFeedbackRecord,
                        student.login,
                        resolver.login,
                    )
                    .join(
                        student,
                        student.id == QuestionFeedbackRecord.user_id,
                    )
                    .outerjoin(
                        resolver,
                        resolver.id == QuestionFeedbackRecord.resolved_by,
                    )
                    .where(QuestionFeedbackRecord.question_id == question_id)
                    .order_by(
                        QuestionFeedbackRecord.created_at.desc(),
                        QuestionFeedbackRecord.id.desc(),
                    )
                )
            ).all()
        items = tuple(
            AdminFeedbackItemView(
                id=record.id,
                feedback_type=record.feedback_type,
                feedback_type_label=feedback_type_label(record.feedback_type),
                description=record.description,
                status=record.status,
                status_label=feedback_status_label(record.status),
                resolution_kind=record.resolution_kind,
                resolution_label=feedback_resolution_label(
                    record.resolution_kind
                ),
                resolution_note=record.resolution_note,
                student_id=record.user_id,
                student_login=student_login,
                resolved_by_login=resolver_login,
                created_at=record.created_at,
                resolved_at=record.resolved_at,
                read_at=record.read_at,
            )
            for record, student_login, resolver_login in rows
        )
        return AdminQuestionFeedbackView(
            question_id=question_id,
            items=items,
            summary=_summary(rows),
        )

    async def resolve(
        self, command: FeedbackResolveCommand
    ) -> FeedbackResolveResult:
        note = normalize_resolution_note(command.note)
        now = datetime.now(UTC)
        async with self._sessions() as session, session.begin():
            question_id = await session.scalar(
                select(QuestionFeedbackRecord.question_id).where(
                    QuestionFeedbackRecord.id == command.feedback_id
                )
            )
            if question_id is None:
                raise FeedbackNotFound()
            question = await session.scalar(
                select(QuestionRecord)
                .where(
                    QuestionRecord.id == question_id,
                    QuestionRecord.is_deleted.is_(False),
                )
                .with_for_update()
            )
            if question is None:
                raise QuestionNotFound("题目不存在")
            feedback = await session.scalar(
                select(QuestionFeedbackRecord)
                .where(QuestionFeedbackRecord.id == command.feedback_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if feedback is None:
                raise FeedbackNotFound()
            if feedback.status != FeedbackStatus.PENDING.value:
                raise FeedbackAlreadyResolved()
            feedback_before = _feedback_audit(feedback)
            if command.action is FeedbackAdminAction.REJECT:
                feedback.status = FeedbackStatus.REJECTED.value
                feedback.resolution_kind = None
                feedback.resolution_note = note
                feedback.resolved_by = command.actor_id
                feedback.resolved_at = now
                session.add(
                    AuditLogRecord(
                        id=uuid4(),
                        actor_id=command.actor_id,
                        action="feedback.reject",
                        target_type="question_feedback",
                        target_id=feedback.id,
                        before=feedback_before,
                        after=_feedback_audit(feedback),
                    )
                )
            else:
                if command.version is None:
                    raise ValueError("缺少题目版本")
                if question.version != command.version:
                    raise ReviewConflict(current_version=question.version)
                if question.status in {
                    QuestionStatus.GENERATING.value,
                    QuestionStatus.DISCARDED.value,
                }:
                    raise QuestionStateInvalid("当前题目状态不能修改")
                if command.action is FeedbackAdminAction.ADOPT_EDIT:
                    if command.patch is None:
                        raise ReviewPatchInvalid(
                            "采纳改题必须提供完整题目补丁"
                        )
                    state = await SqlAlchemyReviewStore(session).state_for(
                        question
                    )
                    generated = build_edited_question(state, command.patch)
                    question_before = _question_audit(question)
                    question.type = generated.type.value
                    question.stem = generated.stem
                    question.normalized_stem_hash = hashlib.sha256(
                        normalize_question_stem(generated.stem).encode(
                            "utf-8"
                        )
                    ).hexdigest()
                    question.options = [
                        option.model_dump(mode="json")
                        for option in generated.options
                    ]
                    question.answer = generated.answer.model_dump(mode="json")
                    question.analysis = generated.analysis
                    question.error_cause_hint = generated.error_cause_hint
                    question.difficulty = generated.difficulty.value
                    question.bloom_level = generated.bloom_level.value
                    question.self_assessed_difficulty = (
                        generated.self_assessed_difficulty.value
                    )
                    question.embedding = None
                    question.embedding_model = None
                    question.embedding_dimension = None
                    question.version += 1
                    question.updated_at = now
                    session.add(
                        AuditLogRecord(
                            id=uuid4(),
                            actor_id=command.actor_id,
                            action="question.feedback_edit",
                            target_type="question",
                            target_id=question.id,
                            before=question_before,
                            after={
                                **_question_audit(question),
                                "feedback_id": str(feedback.id),
                            },
                        )
                    )
                    feedback.status = FeedbackStatus.ADOPTED.value
                    feedback.resolution_kind = (
                        FeedbackResolution.QUESTION_EDIT.value
                    )
                    feedback.resolution_note = note
                    feedback.resolved_by = command.actor_id
                    feedback.resolved_at = now
                    action_name = "feedback.adopt_question"
                else:
                    await self._apply_knowledge_patch(
                        session,
                        question=question,
                        selection=command.knowledge_patch,
                        actor_id=command.actor_id,
                        now=now,
                        feedback_id=feedback.id,
                    )
                    feedback.status = FeedbackStatus.ADOPTED.value
                    feedback.resolution_kind = (
                        FeedbackResolution.KNOWLEDGE_EDIT.value
                    )
                    feedback.resolution_note = note
                    feedback.resolved_by = command.actor_id
                    feedback.resolved_at = now
                    action_name = "feedback.adopt_knowledge"
                session.add(
                    AuditLogRecord(
                        id=uuid4(),
                        actor_id=command.actor_id,
                        action=action_name,
                        target_type="question_feedback",
                        target_id=feedback.id,
                        before=feedback_before,
                        after=_feedback_audit(feedback),
                    )
                )
            await session.flush()
            pending_count = int(
                await session.scalar(
                    select(func.count())
                    .select_from(QuestionFeedbackRecord)
                    .where(
                        QuestionFeedbackRecord.question_id == question.id,
                        QuestionFeedbackRecord.status
                        == FeedbackStatus.PENDING.value,
                    )
                )
                or 0
            )
            return FeedbackResolveResult(
                id=feedback.id,
                question_id=question.id,
                status=feedback.status,
                status_label=feedback_status_label(feedback.status),
                resolution_kind=feedback.resolution_kind,
                resolution_label=feedback_resolution_label(
                    feedback.resolution_kind
                ),
                resolution_note=feedback.resolution_note,
                resolved_at=feedback.resolved_at or now,
                question_version=question.version,
                question_status=question.status,
                question_visibility=question.visibility,
                pending_count=pending_count,
            )

    async def _apply_knowledge_patch(
        self,
        session: AsyncSession,
        *,
        question: QuestionRecord,
        selection: KnowledgePointSelection | None,
        actor_id: UUID,
        now: datetime,
        feedback_id: UUID,
    ) -> None:
        if selection is None:
            raise FeedbackKnowledgeInvalid(
                "采纳改知识体系必须提供考点选择"
            )
        primary_id, point_ids = validate_knowledge_selection(
            primary_id=selection.primary_knowledge_point_id,
            knowledge_point_ids=selection.knowledge_point_ids,
        )
        if len(point_ids) > _MAX_KNOWLEDGE_POINTS:
            raise FeedbackKnowledgeInvalid(
                f"关联考点不能超过 {_MAX_KNOWLEDGE_POINTS} 个"
            )
        points = list(
            await session.scalars(
                select(KnowledgePointRecord).where(
                    KnowledgePointRecord.id.in_(point_ids)
                )
            )
        )
        by_id = {point.id: point for point in points}
        if len(by_id) != len(point_ids):
            raise FeedbackKnowledgeInvalid("所选考点不存在")
        if any(
            point.subject_id != question.subject_id
            for point in by_id.values()
        ):
            raise FeedbackKnowledgeInvalid("所选考点不属于当前课程")
        if any(not point.is_active for point in by_id.values()):
            raise FeedbackKnowledgeInvalid("所选考点已停用")
        primary = by_id[primary_id]
        if BloomLevel(question.bloom_level).value not in primary.bloom_levels:
            raise FeedbackKnowledgeInvalid("主考点不支持题目当前认知层次")
        existing_rows = (
            await session.execute(
                select(QuestionKnowledgePointRecord, KnowledgePointRecord)
                .join(
                    KnowledgePointRecord,
                    KnowledgePointRecord.id
                    == QuestionKnowledgePointRecord.knowledge_point_id,
                )
                .where(
                    QuestionKnowledgePointRecord.question_id == question.id
                )
                .order_by(
                    QuestionKnowledgePointRecord.is_primary.desc(),
                    KnowledgePointRecord.code,
                )
            )
        ).all()
        before = {
            "version": question.version,
            "knowledge_points": [
                {
                    "id": str(relation.knowledge_point_id),
                    "code": point.code,
                    "name": point.name,
                    "is_primary": relation.is_primary,
                }
                for relation, point in existing_rows
            ],
        }
        await session.execute(
            delete(QuestionKnowledgePointRecord).where(
                QuestionKnowledgePointRecord.question_id == question.id
            )
        )
        for point_id in point_ids:
            session.add(
                QuestionKnowledgePointRecord(
                    question_id=question.id,
                    knowledge_point_id=point_id,
                    subject_id=question.subject_id,
                    is_primary=point_id == primary_id,
                )
            )
        question.version += 1
        question.updated_at = now
        after = {
            "version": question.version,
            "knowledge_points": [
                {
                    "id": str(point_id),
                    "code": by_id[point_id].code,
                    "name": by_id[point_id].name,
                    "is_primary": point_id == primary_id,
                }
                for point_id in point_ids
            ],
        }
        session.add(
            AuditLogRecord(
                id=uuid4(),
                actor_id=actor_id,
                action="question.knowledge_edit",
                target_type="question",
                target_id=question.id,
                before=before,
                after={**after, "feedback_id": str(feedback_id)},
            )
        )


def _submit_view(
    record: QuestionFeedbackRecord, *, already_submitted: bool, auto_suspended: bool
) -> FeedbackSubmitView:
    return FeedbackSubmitView(
        id=record.id,
        question_id=record.question_id,
        exercise_id=record.exercise_id,
        feedback_type=record.feedback_type,
        feedback_type_label=feedback_type_label(record.feedback_type),
        description=record.description,
        status=record.status,
        status_label=feedback_status_label(record.status),
        already_submitted=already_submitted,
        auto_suspended=auto_suspended,
        created_at=record.created_at,
    )


def _preview(stem: str) -> str:
    if len(stem) <= _PREVIEW_LENGTH:
        return stem
    return stem[:_PREVIEW_LENGTH] + "…"


def _my_item_view(
    record: QuestionFeedbackRecord, stem: str
) -> MyFeedbackItemView:
    return MyFeedbackItemView(
        id=record.id,
        question_id=record.question_id,
        question_stem_preview=_preview(stem),
        exercise_id=record.exercise_id,
        feedback_type=record.feedback_type,
        feedback_type_label=feedback_type_label(record.feedback_type),
        description=record.description,
        status=record.status,
        status_label=feedback_status_label(record.status),
        resolution_kind=record.resolution_kind,
        resolution_label=feedback_resolution_label(record.resolution_kind),
        resolution_note=record.resolution_note,
        created_at=record.created_at,
        resolved_at=record.resolved_at,
        read_at=record.read_at,
        unread=(
            record.status != FeedbackStatus.PENDING.value
            and record.read_at is None
        ),
    )


def _summary(
    rows: Iterable[Any],
) -> AdminFeedbackSummary:
    pending = adopted = rejected = 0
    counts: dict[str, dict[str, int]] = {
        value: {"pending": 0, "adopted": 0, "rejected": 0}
        for value in FEEDBACK_TYPE_LABELS
    }
    for record, _student_login, _resolver_login in rows:
        bucket = counts.get(record.feedback_type)
        if bucket is None:
            continue
        if record.status == FeedbackStatus.ADOPTED.value:
            adopted += 1
            bucket["adopted"] += 1
        elif record.status == FeedbackStatus.REJECTED.value:
            rejected += 1
            bucket["rejected"] += 1
        else:
            pending += 1
            bucket["pending"] += 1
    return AdminFeedbackSummary(
        pending=pending,
        adopted=adopted,
        rejected=rejected,
        by_type=tuple(
            FeedbackTypeSummary(
                feedback_type=feedback_type,
                feedback_type_label=feedback_type_label(feedback_type),
                pending=bucket["pending"],
                adopted=bucket["adopted"],
                rejected=bucket["rejected"],
            )
            for feedback_type, bucket in counts.items()
        ),
    )


def _feedback_audit(
    record: QuestionFeedbackRecord,
) -> dict[str, object]:
    return {
        "id": str(record.id),
        "question_id": str(record.question_id),
        "feedback_type": record.feedback_type,
        "status": record.status,
        "resolution_kind": record.resolution_kind,
        "resolution_note": record.resolution_note,
        "resolved_by": (
            None if record.resolved_by is None else str(record.resolved_by)
        ),
        "resolved_at": (
            None
            if record.resolved_at is None
            else record.resolved_at.isoformat()
        ),
    }


def _question_audit(record: QuestionRecord) -> dict[str, object]:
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
