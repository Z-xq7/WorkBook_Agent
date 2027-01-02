"""个人学习数据导出聚合。"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TypeVar
from uuid import UUID

from sqlalchemy import ColumnElement, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase

from app.infrastructure.assistant_models import (
    AssistantConversationRecord,
    AssistantMessageRecord,
    ToolCallRecord,
)
from app.infrastructure.attempt_models import (
    AnswerDraftRecord,
    AnswerRecord,
    ReferenceGradeRecord,
)
from app.infrastructure.mastery_models import MasteryHistoryRecord, MasteryRecord
from app.infrastructure.model_settings_models import (
    UserModelAssignmentRecord,
    UserModelRecord,
)
from app.infrastructure.preset_models import PresetPaperAttemptRecord
from app.infrastructure.question_feedback_models import QuestionFeedbackRecord
from app.infrastructure.question_models import ExerciseItemRecord, ExerciseRecord
from app.infrastructure.tutor_models import QuestionTutorTurnRecord
from app.infrastructure.workbook_export_models import WorkbookFileRecord, WorkbookRecord
from app.infrastructure.wrong_review_models import ReviewPlanRecord, WrongQuestionRecord

ModelT = TypeVar("ModelT", bound=DeclarativeBase)


def _jsonable(value: object) -> object:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def dump_record(record: object) -> dict[str, object]:
    mapper = inspect(record).mapper
    return {
        attribute.key: _jsonable(getattr(record, attribute.key))
        for attribute in mapper.column_attrs
    }


class SqlAlchemyUserDataExportStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _list(
        self, model: type[ModelT], *criteria: ColumnElement[bool]
    ) -> list[ModelT]:
        statement = select(model).where(*criteria).order_by(*inspect(model).primary_key)
        return list(await self._session.scalars(statement))

    async def collect(self, user_id: UUID, now: datetime) -> dict[str, object]:
        del now
        exercises = await self._list(ExerciseRecord, ExerciseRecord.user_id == user_id)
        exercise_ids = [item.id for item in exercises]
        exercise_items: list[dict[str, object]] = []
        if exercise_ids:
            rows = await self._session.scalars(
                select(ExerciseItemRecord)
                .where(ExerciseItemRecord.exercise_id.in_(exercise_ids))
                .order_by(ExerciseItemRecord.exercise_id, ExerciseItemRecord.seq)
            )
            exercise_items = [dump_record(row) for row in rows]
        items_by_exercise: dict[str, list[dict[str, object]]] = {}
        for item in exercise_items:
            items_by_exercise.setdefault(str(item["exercise_id"]), []).append(item)
        exercise_payload = []
        for exercise in exercises:
            payload = dump_record(exercise)
            payload["items"] = items_by_exercise.get(str(exercise.id), [])
            exercise_payload.append(payload)

        conversations = await self._list(
            AssistantConversationRecord,
            AssistantConversationRecord.user_id == user_id,
        )
        conversation_ids = [item.id for item in conversations]
        messages: list[dict[str, object]] = []
        if conversation_ids:
            rows = await self._session.scalars(
                select(AssistantMessageRecord)
                .where(AssistantMessageRecord.conversation_id.in_(conversation_ids))
                .order_by(AssistantMessageRecord.conversation_id, AssistantMessageRecord.seq)
            )
            messages = [dump_record(row) for row in rows]
        tool_calls = await self._session.scalars(
            select(ToolCallRecord)
            .where(ToolCallRecord.user_id == user_id)
            .order_by(ToolCallRecord.conversation_id, ToolCallRecord.seq)
        )
        tool_call_payload = [dump_record(row) for row in tool_calls]
        messages_by_conversation: dict[str, list[dict[str, object]]] = {}
        for message in messages:
            messages_by_conversation.setdefault(str(message["conversation_id"]), []).append(message)
        calls_by_conversation: dict[str, list[dict[str, object]]] = {}
        for call in tool_call_payload:
            calls_by_conversation.setdefault(str(call["conversation_id"]), []).append(call)
        conversation_payload = []
        for conversation in conversations:
            payload = dump_record(conversation)
            key = str(conversation.id)
            payload["messages"] = messages_by_conversation.get(key, [])
            payload["tool_calls"] = calls_by_conversation.get(key, [])
            conversation_payload.append(payload)

        workbooks = await self._list(WorkbookRecord, WorkbookRecord.user_id == user_id)
        workbook_ids = [item.id for item in workbooks]
        files: list[WorkbookFileRecord] = []
        if workbook_ids:
            files = list(
                await self._session.scalars(
                    select(WorkbookFileRecord)
                    .where(WorkbookFileRecord.workbook_id.in_(workbook_ids))
                    .order_by(WorkbookFileRecord.workbook_id, WorkbookFileRecord.kind)
                )
            )
        files_by_workbook: dict[str, list[dict[str, object]]] = {}
        for file_record in files:
            files_by_workbook.setdefault(str(file_record.workbook_id), []).append(
                {
                    "id": str(file_record.id),
                    "kind": file_record.kind,
                    "format": file_record.format,
                    "size_bytes": file_record.size_bytes,
                    "expires_at": _jsonable(file_record.expires_at),
                    "created_at": _jsonable(file_record.created_at),
                }
            )
        workbook_payload = []
        for workbook in workbooks:
            workbook_payload.append(
                {
                    "id": str(workbook.id),
                    "subject_id": str(workbook.subject_id),
                    "subject_name": workbook.subject_name,
                    "source": workbook.source,
                    "source_id": str(workbook.source_id),
                    "title": workbook.title,
                    "formats": list(workbook.formats),
                    "item_count": workbook.item_count,
                    "replaced_count": workbook.replaced_count,
                    "created_at": _jsonable(workbook.created_at),
                    "files": files_by_workbook.get(str(workbook.id), []),
                }
            )

        model_records = list(
            await self._session.scalars(
                select(UserModelRecord)
                .where(UserModelRecord.user_id == user_id)
                .order_by(UserModelRecord.created_at, UserModelRecord.id)
            )
        )
        model_setting_payload = [
            {
                "id": str(record.id),
                "name": record.name,
                "api_base": record.api_base,
                "model": record.model,
                "last_tested_at": _jsonable(record.last_tested_at),
                "created_at": _jsonable(record.created_at),
                "updated_at": _jsonable(record.updated_at),
            }
            for record in model_records
        ]
        assignment = await self._session.get(UserModelAssignmentRecord, user_id)
        model_assignment_payload = {
            "generation": (
                str(assignment.generation_model_id)
                if assignment is not None and assignment.generation_model_id is not None
                else None
            ),
            "assistant": (
                str(assignment.assistant_model_id)
                if assignment is not None and assignment.assistant_model_id is not None
                else None
            ),
        }

        wrong_rows = await self._list(
            WrongQuestionRecord, WrongQuestionRecord.user_id == user_id
        )
        review_rows = await self._list(
            ReviewPlanRecord, ReviewPlanRecord.user_id == user_id
        )
        mastery_rows = await self._list(MasteryRecord, MasteryRecord.user_id == user_id)
        history_rows = await self._list(
            MasteryHistoryRecord, MasteryHistoryRecord.user_id == user_id
        )
        feedback_rows = await self._list(
            QuestionFeedbackRecord, QuestionFeedbackRecord.user_id == user_id
        )
        tutor_rows = await self._list(
            QuestionTutorTurnRecord, QuestionTutorTurnRecord.user_id == user_id
        )
        attempt_rows = await self._list(
            PresetPaperAttemptRecord, PresetPaperAttemptRecord.user_id == user_id
        )
        draft_rows = await self._list(
            AnswerDraftRecord, AnswerDraftRecord.user_id == user_id
        )
        answer_rows = await self._list(AnswerRecord, AnswerRecord.user_id == user_id)
        reference_grade_rows = await self._list(
            ReferenceGradeRecord, ReferenceGradeRecord.user_id == user_id
        )
        return {
            "exercises": exercise_payload,
            "answer_drafts": [dump_record(row) for row in draft_rows],
            "answer_records": [dump_record(row) for row in answer_rows],
            "reference_grades": [dump_record(row) for row in reference_grade_rows],
            "wrong_questions": [dump_record(row) for row in wrong_rows],
            "review_plans": [dump_record(row) for row in review_rows],
            "masteries": [dump_record(row) for row in mastery_rows],
            "mastery_history": [dump_record(row) for row in history_rows],
            "question_feedbacks": [dump_record(row) for row in feedback_rows],
            "assistant_conversations": conversation_payload,
            "tutor_turns": [dump_record(row) for row in tutor_rows],
            "workbook_exports": workbook_payload,
            "model_settings": model_setting_payload,
            "model_assignments": model_assignment_payload,
            "preset_paper_attempts": [dump_record(row) for row in attempt_rows],
        }
