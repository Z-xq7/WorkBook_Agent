"""到期注销账号的清理与匿名化持久化。"""

from __future__ import annotations

import logging
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import delete, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.assistant_models import (
    AssistantConversationRecord,
    ToolCallRecord,
)
from app.infrastructure.attempt_models import (
    AnswerDraftRecord,
    AnswerRecord,
    ReferenceGradeRecord,
)
from app.infrastructure.db import (
    LoginFailureRecord,
    RefreshSessionRecord,
    SecurityEventRecord,
    UserRecord,
)
from app.infrastructure.document_storage import LocalDocumentStorage
from app.infrastructure.generation_models import (
    GenerationTaskRecord,
    IdempotencyRecord,
    ModelUsageRecord,
)
from app.infrastructure.mastery_models import MasteryHistoryRecord, MasteryRecord
from app.infrastructure.model_settings_models import (
    UserModelAssignmentRecord,
    UserModelRecord,
)
from app.infrastructure.preset_models import PresetPaperAttemptRecord
from app.infrastructure.question_feedback_models import QuestionFeedbackRecord
from app.infrastructure.question_models import ExerciseRecord
from app.infrastructure.tutor_models import QuestionTutorTurnRecord
from app.infrastructure.user_settings_models import UserSettingsRecord
from app.infrastructure.workbook_export_models import WorkbookFileRecord, WorkbookRecord
from app.infrastructure.wrong_review_models import ReviewPlanRecord, WrongQuestionRecord

logger = logging.getLogger(__name__)


class SqlAlchemyUserPurgeStore:
    def __init__(self, session: AsyncSession, storage: LocalDocumentStorage) -> None:
        self._session = session
        self._storage = storage

    async def _end_read_transaction(self) -> None:
        if self._session.in_transaction():
            await self._session.rollback()

    async def list_due_user_ids(self, now: datetime, limit: int) -> list[UUID]:
        return list(
            await self._session.scalars(
                select(UserSettingsRecord.user_id)
                .where(
                    UserSettingsRecord.deletion_requested_at.is_not(None),
                    UserSettingsRecord.deletion_scheduled_at.is_not(None),
                    UserSettingsRecord.deletion_scheduled_at <= now,
                )
                .order_by(UserSettingsRecord.deletion_scheduled_at, UserSettingsRecord.user_id)
                .limit(limit)
            )
        )

    async def purge_user(self, user_id: UUID, now: datetime) -> bool:
        await self._end_read_transaction()
        storage_keys: list[str] = []
        async with self._session.begin():
            # 与保存/撤销保持同一锁顺序：先锁用户行，再锁设置行。
            user = await self._session.scalar(
                select(UserRecord).where(UserRecord.id == user_id).with_for_update()
            )
            due = await self._session.scalar(
                select(UserSettingsRecord)
                .where(
                    UserSettingsRecord.user_id == user_id,
                    UserSettingsRecord.deletion_requested_at.is_not(None),
                    UserSettingsRecord.deletion_scheduled_at.is_not(None),
                    UserSettingsRecord.deletion_scheduled_at <= now,
                )
                .with_for_update(skip_locked=True)
            )
            if due is None:
                return False
            due_at = due.deletion_scheduled_at
            if user is None:
                await self._session.delete(due)
                return False
            original_login = user.login
            storage_keys = list(
                await self._session.scalars(
                    select(WorkbookFileRecord.storage_key)
                    .join(WorkbookRecord, WorkbookRecord.id == WorkbookFileRecord.workbook_id)
                    .where(WorkbookRecord.user_id == user_id)
                )
            )

            await self._session.execute(
                delete(ReviewPlanRecord).where(ReviewPlanRecord.user_id == user_id)
            )
            await self._session.execute(
                delete(MasteryHistoryRecord).where(MasteryHistoryRecord.user_id == user_id)
            )
            await self._session.execute(
                delete(MasteryRecord).where(MasteryRecord.user_id == user_id)
            )
            await self._session.execute(
                delete(WrongQuestionRecord).where(WrongQuestionRecord.user_id == user_id)
            )
            await self._session.execute(
                delete(QuestionTutorTurnRecord).where(
                    QuestionTutorTurnRecord.user_id == user_id
                )
            )
            await self._session.execute(
                delete(QuestionFeedbackRecord).where(QuestionFeedbackRecord.user_id == user_id)
            )
            await self._session.execute(
                delete(PresetPaperAttemptRecord).where(
                    PresetPaperAttemptRecord.user_id == user_id
                )
            )
            await self._session.execute(
                delete(AnswerDraftRecord).where(AnswerDraftRecord.user_id == user_id)
            )
            await self._session.execute(
                delete(ReferenceGradeRecord).where(
                    ReferenceGradeRecord.user_id == user_id
                )
            )
            await self._session.execute(
                delete(AnswerRecord).where(AnswerRecord.user_id == user_id)
            )
            await self._session.execute(
                delete(WorkbookRecord).where(WorkbookRecord.user_id == user_id)
            )
            await self._session.execute(
                delete(ExerciseRecord).where(ExerciseRecord.user_id == user_id)
            )
            await self._session.execute(
                delete(ToolCallRecord).where(ToolCallRecord.user_id == user_id)
            )
            await self._session.execute(
                delete(AssistantConversationRecord).where(
                    AssistantConversationRecord.user_id == user_id
                )
            )
            await self._session.execute(
                delete(IdempotencyRecord).where(IdempotencyRecord.user_id == user_id)
            )
            await self._session.execute(
                delete(ModelUsageRecord).where(ModelUsageRecord.user_id == user_id)
            )
            await self._session.execute(
                delete(GenerationTaskRecord).where(GenerationTaskRecord.user_id == user_id)
            )
            await self._session.execute(
                delete(UserModelAssignmentRecord).where(
                    UserModelAssignmentRecord.user_id == user_id
                )
            )
            await self._session.execute(
                delete(UserModelRecord).where(UserModelRecord.user_id == user_id)
            )
            # 仅删除无他人引用（含子题引用）的私有题目；已公开题与仍被引用题保留。
            await self._session.execute(
                text(
                    "DELETE FROM questions q "
                    "WHERE q.owner_id = :uid AND q.visibility = 'private' "
                    "AND NOT EXISTS (SELECT 1 FROM exercise_items ei "
                    "WHERE ei.question_id = q.id) "
                    "AND NOT EXISTS (SELECT 1 FROM answer_records ar "
                    "WHERE ar.question_id = q.id) "
                    "AND NOT EXISTS (SELECT 1 FROM question_feedbacks qf "
                    "WHERE qf.question_id = q.id) "
                    "AND NOT EXISTS (SELECT 1 FROM wrong_questions wq "
                    "WHERE wq.question_id = q.id) "
                    "AND NOT EXISTS (SELECT 1 FROM question_tutor_turns qt "
                    "WHERE qt.question_id = q.id) "
                    "AND NOT EXISTS (SELECT 1 FROM preset_paper_items ppi "
                    "WHERE ppi.question_id = q.id) "
                    "AND NOT EXISTS (SELECT 1 FROM questions child "
                    "WHERE child.parent_question_id = q.id)"
                ),
                {"uid": user_id},
            )
            await self._session.execute(
                delete(RefreshSessionRecord).where(RefreshSessionRecord.user_id == user_id)
            )
            await self._session.execute(
                delete(LoginFailureRecord).where(LoginFailureRecord.login_name == original_login)
            )
            await self._session.execute(
                update(SecurityEventRecord)
                .where(
                    or_(
                        SecurityEventRecord.user_id == user_id,
                        SecurityEventRecord.login_name == original_login,
                    )
                )
                .values(login_name=None)
            )
            await self._session.delete(due)

            user.login = f"deleted-{user.id.hex}"
            user.password_hash = "!disabled"
            user.status = "disabled"
            user.updated_at = now
            await self._session.flush()
            self._session.add(
                SecurityEventRecord(
                    id=uuid4(),
                    user_id=user_id,
                    login_name=None,
                    event_type="account_purged",
                    trace_id=f"purge-{uuid4().hex[:16]}",
                    detail={"scheduled_at": due_at.isoformat() if due_at else None},
                    created_at=now,
                )
            )
            await self._session.flush()

        for key in storage_keys:
            try:
                await self._storage.delete(key)
            except Exception:
                logger.warning("user_purge_file_cleanup_failed user_id=%s", user_id)
        return True
