"""AI 学习助手的持久化与查询。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import cast
from uuid import UUID, uuid4

from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.preset_paper_ports import PresetShelfFilters
from app.domain.assistant import (
    AssistantAttachmentNotFound,
    AssistantConversationEnded,
    AssistantConversationNotFound,
    AssistantDailyLimitReached,
    AssistantRegenerateUnsupported,
    ToolCallDraft,
)
from app.domain.questions import QuestionType
from app.domain.recommendation import RECOMMENDATION_PATH_LABELS, recommend
from app.infrastructure.assistant_models import (
    AiResponseCacheRecord,
    AssistantAttachmentRecord,
    AssistantConversationRecord,
    AssistantMessageRecord,
    ToolCallRecord,
)
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.generation_models import ModelUsageRecord
from app.infrastructure.knowledge_base_models import EmbeddingUsageRecord
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.learning_report_store import SqlAlchemyLearningReportStore
from app.infrastructure.mastery_store import SqlAlchemyMasteryStore
from app.infrastructure.preset_paper_store import SqlAlchemyPresetPaperStore
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.recommendation_store import load_recommendation_points
from app.infrastructure.user_settings_store import load_user_preferences
from app.infrastructure.wrong_review_models import WrongQuestionRecord
from app.infrastructure.wrong_review_store import WrongReviewStore

_OBJECTIVE_VALUES = [value.value for value in QuestionType]

_WRONG_TYPE_LABELS = {
    "concept": "概念理解",
    "review": "复习遗忘",
    "calculation": "计算失误",
    "method": "方法选择",
}


@dataclass(frozen=True, slots=True)
class TurnSaved:
    conversation_id: UUID
    user_message_id: UUID
    assistant_message_id: UUID
    turn: int
    max_turns: int
    status: str
    ended_at: datetime | None
    tokens_in: int
    tokens_out: int
    cost_yuan: float


class AssistantRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    # ------------------------------------------------------------------
    # 会话与消息
    # ------------------------------------------------------------------

    async def create_conversation(
        self,
        *,
        user_id: UUID,
        now: datetime,
        daily_limit: int,
        max_turns: int,
    ) -> dict[str, object]:
        beijing = now.astimezone(UTC) + timedelta(hours=8)
        start_beijing = beijing.replace(hour=0, minute=0, second=0, microsecond=0)
        day_start = start_beijing - timedelta(hours=8)
        async with self._sessions() as session, session.begin():
            count = int(
                await session.scalar(
                    select(func.count())
                    .select_from(AssistantConversationRecord)
                    .where(
                        AssistantConversationRecord.user_id == user_id,
                        AssistantConversationRecord.created_at >= day_start,
                    )
                )
                or 0
            )
            if count >= daily_limit:
                raise AssistantDailyLimitReached()
            record = AssistantConversationRecord(
                id=uuid4(),
                user_id=user_id,
                title="新会话",
                status="active",
                turn_count=0,
                tokens_in=0,
                tokens_out=0,
                cost_yuan=Decimal("0"),
                created_at=now,
                updated_at=now,
                ended_at=None,
                deleted_at=None,
            )
            session.add(record)
            await session.flush()
            return _conversation_view(record, max_turns=max_turns)

    async def list_conversations(
        self,
        *,
        user_id: UUID,
        page: int,
        size: int,
        max_turns: int,
    ) -> dict[str, object]:
        async with self._sessions() as session:
            condition = [
                AssistantConversationRecord.user_id == user_id,
                AssistantConversationRecord.deleted_at.is_(None),
            ]
            total = int(
                await session.scalar(
                    select(func.count())
                    .select_from(AssistantConversationRecord)
                    .where(*condition)
                )
                or 0
            )
            rows = list(
                await session.scalars(
                    select(AssistantConversationRecord)
                    .where(*condition)
                    .order_by(
                        AssistantConversationRecord.updated_at.desc(),
                        AssistantConversationRecord.id.desc(),
                    )
                    .offset((page - 1) * size)
                    .limit(size)
                )
            )
            return {
                "items": [
                    _conversation_view(row, max_turns=max_turns) for row in rows
                ],
                "total": total,
                "page": page,
                "size": size,
            }

    async def get_conversation(
        self,
        *,
        user_id: UUID,
        conversation_id: UUID,
        max_turns: int,
        with_messages: bool = False,
    ) -> dict[str, object] | None:
        async with self._sessions() as session:
            conversation = await session.scalar(
                select(AssistantConversationRecord).where(
                    AssistantConversationRecord.id == conversation_id,
                    AssistantConversationRecord.user_id == user_id,
                    AssistantConversationRecord.deleted_at.is_(None),
                )
            )
            if conversation is None:
                return None
            payload = _conversation_view(conversation, max_turns=max_turns)
            if not with_messages:
                return payload
            messages = list(
                await session.scalars(
                    select(AssistantMessageRecord)
                    .where(
                        AssistantMessageRecord.conversation_id == conversation.id
                    )
                    .order_by(AssistantMessageRecord.seq)
                )
            )
            tool_calls = list(
                await session.scalars(
                    select(ToolCallRecord)
                    .where(ToolCallRecord.conversation_id == conversation.id)
                    .order_by(ToolCallRecord.seq)
                )
            )
            attachments = list(
                await session.scalars(
                    select(AssistantAttachmentRecord)
                    .join(
                        AssistantMessageRecord,
                        AssistantAttachmentRecord.message_id
                        == AssistantMessageRecord.id,
                    )
                    .where(
                        AssistantMessageRecord.conversation_id == conversation.id
                    )
                    .order_by(
                        AssistantAttachmentRecord.created_at,
                        AssistantAttachmentRecord.id,
                    )
                )
            )
            by_message: dict[UUID, list[dict[str, object]]] = {}
            for call in tool_calls:
                by_message.setdefault(call.message_id, []).append(
                    _tool_call_view(call)
                )
            files_by_message: dict[UUID, list[dict[str, object]]] = {}
            for attachment in attachments:
                if attachment.message_id is None:
                    continue
                files_by_message.setdefault(attachment.message_id, []).append(
                    _attachment_view(attachment)
                )
            payload["messages"] = [
                {
                    "id": str(message.id),
                    "seq": message.seq,
                    "role": message.role,
                    "content": message.content,
                    "status": message.status,
                    "model": message.model,
                    "created_at": message.created_at.isoformat(),
                    "attachments": files_by_message.get(message.id, []),
                    "tool_calls": by_message.get(message.id, []),
                }
                for message in messages
            ]
            return payload

    async def delete_conversation(
        self, *, user_id: UUID, conversation_id: UUID, now: datetime
    ) -> bool:
        async with self._sessions() as session, session.begin():
            conversation = await session.scalar(
                select(AssistantConversationRecord)
                .where(
                    AssistantConversationRecord.id == conversation_id,
                    AssistantConversationRecord.user_id == user_id,
                    AssistantConversationRecord.deleted_at.is_(None),
                )
                .with_for_update()
            )
            if conversation is None:
                return False
            conversation.deleted_at = now
            conversation.updated_at = now
            return True

    async def load_turn_context(
        self,
        *,
        user_id: UUID,
        conversation_id: UUID,
        max_turns: int,
        recent_limit: int = 16,
        exclude_message_id: UUID | None = None,
        allow_ended: bool = False,
    ) -> dict[str, object] | None:
        async with self._sessions() as session:
            conversation = await session.scalar(
                select(AssistantConversationRecord).where(
                    AssistantConversationRecord.id == conversation_id,
                    AssistantConversationRecord.user_id == user_id,
                    AssistantConversationRecord.deleted_at.is_(None),
                )
            )
            if conversation is None:
                return None
            if not allow_ended and (
                conversation.status != "active"
                or conversation.turn_count >= max_turns
            ):
                raise AssistantConversationEnded()
            conditions = [
                AssistantMessageRecord.conversation_id == conversation.id
            ]
            if exclude_message_id is not None:
                conditions.append(AssistantMessageRecord.id != exclude_message_id)
            rows = list(
                await session.scalars(
                    select(AssistantMessageRecord)
                    .where(*conditions)
                    .order_by(AssistantMessageRecord.seq.desc())
                    .limit(recent_limit)
                )
            )
            rows.reverse()
            files_by_message: dict[UUID, list[dict[str, object]]] = {}
            if rows:
                history_attachments = list(
                    await session.scalars(
                        select(AssistantAttachmentRecord)
                        .where(
                            AssistantAttachmentRecord.message_id.in_(
                                [row.id for row in rows]
                            )
                        )
                        .order_by(
                            AssistantAttachmentRecord.created_at,
                            AssistantAttachmentRecord.id,
                        )
                    )
                )
                for attachment in history_attachments:
                    if attachment.message_id is None:
                        continue
                    files_by_message.setdefault(
                        attachment.message_id, []
                    ).append(
                        {
                            "filename": attachment.filename,
                            "content_text": attachment.content_text,
                        }
                    )
            summary_messages: list[dict[str, object]] = []
            if rows:
                window_first_seq = rows[0].seq
                if window_first_seq > 1:
                    older_rows = list(
                        await session.scalars(
                            select(AssistantMessageRecord)
                            .where(
                                AssistantMessageRecord.conversation_id
                                == conversation.id,
                                AssistantMessageRecord.seq < window_first_seq,
                                AssistantMessageRecord.seq
                                > conversation.context_summary_through_seq,
                            )
                            .order_by(AssistantMessageRecord.seq)
                        )
                    )
                    summary_messages = [
                        {
                            "seq": row.seq,
                            "role": row.role,
                            "content": row.content,
                        }
                        for row in older_rows
                    ]
            return {
                "id": conversation.id,
                "title": conversation.title,
                "turn_count": conversation.turn_count,
                "status": conversation.status,
                "tokens_in": conversation.tokens_in,
                "tokens_out": conversation.tokens_out,
                "cost_yuan": conversation.cost_yuan,
                "context_summary": conversation.context_summary or "",
                "context_summary_through_seq": conversation.context_summary_through_seq,
                "summary_messages": summary_messages,
                "messages": [
                    {
                        "role": row.role,
                        "content": row.content,
                        "attachments": files_by_message.get(row.id, []),
                    }
                    for row in rows
                ],
            }

    async def save_context_summary(
        self,
        *,
        user_id: UUID,
        conversation_id: UUID,
        summary: str,
        through_seq: int,
    ) -> bool:
        """写入会话内早期摘要；仅允许覆盖序号向前推进，不改变会话活跃时间。"""

        async with self._sessions() as session, session.begin():
            conversation = await session.scalar(
                select(AssistantConversationRecord)
                .where(
                    AssistantConversationRecord.id == conversation_id,
                    AssistantConversationRecord.user_id == user_id,
                    AssistantConversationRecord.deleted_at.is_(None),
                )
                .with_for_update()
            )
            if conversation is None:
                return False
            if through_seq <= conversation.context_summary_through_seq:
                return False
            conversation.context_summary = summary
            conversation.context_summary_through_seq = through_seq
            return True

    # ------------------------------------------------------------------
    # 消息附件
    # ------------------------------------------------------------------

    async def create_attachment(
        self,
        *,
        user_id: UUID,
        filename: str,
        media_type: str,
        file_size: int,
        content_text: str,
        now: datetime,
    ) -> dict[str, object]:
        record = AssistantAttachmentRecord(
            id=uuid4(),
            user_id=user_id,
            message_id=None,
            filename=filename,
            media_type=media_type,
            file_size=max(0, file_size),
            char_count=len(content_text),
            content_text=content_text,
            created_at=now,
        )
        async with self._sessions() as session, session.begin():
            session.add(record)
            await session.flush()
            view = _attachment_view(record)
        preview = " ".join(content_text.split())[:120]
        return {**view, "preview": preview}

    async def delete_pending_attachment(
        self, *, user_id: UUID, attachment_id: UUID
    ) -> bool:
        async with self._sessions() as session, session.begin():
            record = await session.scalar(
                select(AssistantAttachmentRecord)
                .where(
                    AssistantAttachmentRecord.id == attachment_id,
                    AssistantAttachmentRecord.user_id == user_id,
                    AssistantAttachmentRecord.message_id.is_(None),
                )
                .with_for_update()
            )
            if record is None:
                return False
            await session.delete(record)
            return True

    async def prepare_attachments(
        self, *, user_id: UUID, attachment_ids: Sequence[UUID]
    ) -> list[dict[str, object]]:
        if not attachment_ids:
            return []
        async with self._sessions() as session:
            records = list(
                await session.scalars(
                    select(AssistantAttachmentRecord).where(
                        AssistantAttachmentRecord.id.in_(list(attachment_ids)),
                        AssistantAttachmentRecord.user_id == user_id,
                    )
                )
            )
        by_id = {record.id: record for record in records}
        prepared: list[dict[str, object]] = []
        for attachment_id in attachment_ids:
            record = by_id.get(attachment_id)
            if record is None or record.message_id is not None:
                raise AssistantAttachmentNotFound()
            prepared.append(
                {
                    "id": record.id,
                    "filename": record.filename,
                    "media_type": record.media_type,
                    "file_size": record.file_size,
                    "char_count": record.char_count,
                    "content_text": record.content_text,
                }
            )
        return prepared

    async def save_turn(
        self,
        *,
        user_id: UUID,
        conversation_id: UUID,
        user_content: str | None,
        assistant_content: str,
        tool_calls: Sequence[ToolCallDraft],
        attachments: Sequence[dict[str, object]] = (),
        tokens_in: int,
        tokens_out: int,
        cost_yuan: float,
        max_turns: int,
        now: datetime,
        user_message_id: UUID | None = None,
        assistant_message_id: UUID | None = None,
        message_status: str = "complete",
        replace_assistant_message_id: UUID | None = None,
        assistant_model: str | None = None,
    ) -> TurnSaved:
        """保存一轮对话；replace_assistant_message_id 存在时替换最后一条助手消息（重新生成）。"""

        async with self._sessions() as session, session.begin():
            conversation = await session.scalar(
                select(AssistantConversationRecord)
                .where(
                    AssistantConversationRecord.id == conversation_id,
                    AssistantConversationRecord.user_id == user_id,
                    AssistantConversationRecord.deleted_at.is_(None),
                )
                .with_for_update()
            )
            if conversation is None:
                raise AssistantConversationNotFound()
            replacing = replace_assistant_message_id is not None
            if not replacing and conversation.status != "active":
                raise AssistantConversationEnded()
            max_message_seq = int(
                await session.scalar(
                    select(
                        func.coalesce(func.max(AssistantMessageRecord.seq), 0)
                    ).where(
                        AssistantMessageRecord.conversation_id == conversation.id
                    )
                )
                or 0
            )
            max_tool_seq = int(
                await session.scalar(
                    select(func.coalesce(func.max(ToolCallRecord.seq), 0)).where(
                        ToolCallRecord.conversation_id == conversation.id
                    )
                )
                or 0
            )
            resolved_user_id = user_message_id
            if replacing:
                assert replace_assistant_message_id is not None
                target = await session.scalar(
                    select(AssistantMessageRecord)
                    .where(
                        AssistantMessageRecord.id == replace_assistant_message_id,
                        AssistantMessageRecord.conversation_id == conversation.id,
                        AssistantMessageRecord.role == "assistant",
                    )
                    .with_for_update()
                )
                latest_assistant_seq = int(
                    await session.scalar(
                        select(
                            func.coalesce(
                                func.max(AssistantMessageRecord.seq), 0
                            )
                        ).where(
                            AssistantMessageRecord.conversation_id
                            == conversation.id,
                            AssistantMessageRecord.role == "assistant",
                        )
                    )
                    or 0
                )
                if target is None or target.seq != latest_assistant_seq:
                    raise AssistantRegenerateUnsupported()
                await session.execute(
                    delete(ToolCallRecord).where(
                        ToolCallRecord.message_id == target.id
                    )
                )
                assistant_seq = target.seq
                await session.delete(target)
                await session.flush()
                last_user_id = await session.scalar(
                    select(AssistantMessageRecord.id)
                    .where(
                        AssistantMessageRecord.conversation_id
                        == conversation.id,
                        AssistantMessageRecord.role == "user",
                    )
                    .order_by(AssistantMessageRecord.seq.desc())
                    .limit(1)
                )
                if last_user_id is None:
                    raise AssistantRegenerateUnsupported()
                resolved_user_id = last_user_id
                assistant_message = AssistantMessageRecord(
                    id=assistant_message_id or uuid4(),
                    conversation_id=conversation.id,
                    seq=assistant_seq,
                    role="assistant",
                    content=assistant_content,
                    status=message_status,
                    model=assistant_model,
                    created_at=now,
                )
                session.add(assistant_message)
                await session.flush()
            else:
                user_message = AssistantMessageRecord(
                    id=user_message_id or uuid4(),
                    conversation_id=conversation.id,
                    seq=max_message_seq + 1,
                    role="user",
                    content=user_content or "",
                    status="complete",
                    created_at=now,
                )
                assistant_message = AssistantMessageRecord(
                    id=assistant_message_id or uuid4(),
                    conversation_id=conversation.id,
                    seq=max_message_seq + 2,
                    role="assistant",
                    content=assistant_content,
                    status=message_status,
                    model=assistant_model,
                    created_at=now,
                )
                session.add(user_message)
                session.add(assistant_message)
                await session.flush()
                resolved_user_id = user_message.id
                if attachments:
                    attachment_ids = [
                        attachment["id"] for attachment in attachments
                    ]
                    rows = list(
                        await session.scalars(
                            select(AssistantAttachmentRecord)
                            .where(
                                AssistantAttachmentRecord.id.in_(attachment_ids),
                                AssistantAttachmentRecord.user_id == user_id,
                                AssistantAttachmentRecord.message_id.is_(None),
                            )
                            .with_for_update()
                        )
                    )
                    if len(rows) != len(attachment_ids):
                        raise AssistantAttachmentNotFound()
                    for row in rows:
                        row.message_id = user_message.id
            for index, draft in enumerate(tool_calls, start=1):
                session.add(
                    ToolCallRecord(
                        id=draft.id,
                        conversation_id=conversation.id,
                        message_id=assistant_message.id,
                        user_id=user_id,
                        seq=max_tool_seq + index,
                        tool_name=draft.tool_name,
                        args=draft.args,
                        status=draft.status.value,
                        refusal_reason=draft.refusal_reason,
                        card=draft.card,
                        result_summary=draft.result_summary,
                        error_message=draft.error_message,
                        hit=None,
                        latency_ms=draft.latency_ms,
                        cost_yuan=draft.cost_yuan,
                        created_at=now,
                        updated_at=now,
                        confirmed_at=draft.confirmed_at,
                    )
                )
            if not replacing:
                if conversation.turn_count == 0:
                    from app.domain.assistant import conversation_title

                    conversation.title = conversation_title(user_content or "")
                conversation.turn_count += 1
            conversation.tokens_in += max(0, tokens_in)
            conversation.tokens_out += max(0, tokens_out)
            conversation.cost_yuan = conversation.cost_yuan + Decimal(
                str(max(0.0, cost_yuan))
            )
            conversation.updated_at = now
            status = "active"
            if not replacing and conversation.turn_count >= max_turns:
                status = "ended"
                conversation.status = "ended"
                conversation.ended_at = now
            elif conversation.status == "ended":
                status = "ended"
            await session.flush()
            return TurnSaved(
                conversation_id=conversation.id,
                user_message_id=resolved_user_id,
                assistant_message_id=assistant_message.id,
                turn=conversation.turn_count,
                max_turns=max_turns,
                status=status,
                ended_at=conversation.ended_at,
                tokens_in=conversation.tokens_in,
                tokens_out=conversation.tokens_out,
                cost_yuan=float(conversation.cost_yuan),
            )

    # ------------------------------------------------------------------
    # 工具调用
    # ------------------------------------------------------------------

    async def get_tool_call(
        self, *, user_id: UUID, tool_call_id: UUID
    ) -> dict[str, object] | None:
        async with self._sessions() as session:
            row = (
                await session.execute(
                    select(ToolCallRecord)
                    .join(
                        AssistantConversationRecord,
                        AssistantConversationRecord.id
                        == ToolCallRecord.conversation_id,
                    )
                    .where(
                        ToolCallRecord.id == tool_call_id,
                        ToolCallRecord.user_id == user_id,
                        AssistantConversationRecord.deleted_at.is_(None),
                    )
                )
            ).scalar_one_or_none()
            return _tool_call_view(row) if row is not None else None

    async def update_tool_call(
        self,
        *,
        user_id: UUID,
        tool_call_id: UUID,
        status: str,
        card: dict[str, object] | None,
        result_summary: str | None,
        error_message: str | None,
        latency_ms: int | None,
        cost_yuan: Decimal,
        confirmed_at: datetime | None,
        now: datetime,
    ) -> dict[str, object] | None:
        async with self._sessions() as session, session.begin():
            record = await session.scalar(
                select(ToolCallRecord)
                .join(
                    AssistantConversationRecord,
                    AssistantConversationRecord.id
                    == ToolCallRecord.conversation_id,
                )
                .where(
                    ToolCallRecord.id == tool_call_id,
                    ToolCallRecord.user_id == user_id,
                    AssistantConversationRecord.deleted_at.is_(None),
                )
                .with_for_update()
            )
            if record is None:
                return None
            record.status = status
            record.card = card
            record.result_summary = result_summary
            record.error_message = error_message
            record.latency_ms = latency_ms
            record.cost_yuan = cost_yuan
            record.confirmed_at = confirmed_at
            record.updated_at = now
            await session.flush()
            return _tool_call_view(record)

    # ------------------------------------------------------------------
    # 课程目录与知识点解析
    # ------------------------------------------------------------------

    async def catalog(self) -> list[dict[str, object]]:
        async with self._sessions() as session:
            subjects = list(
                await session.scalars(
                    select(SubjectRecord)
                    .where(SubjectRecord.is_active.is_(True))
                    .order_by(SubjectRecord.sort_order, SubjectRecord.code)
                )
            )
            chapters = list(
                await session.scalars(
                    select(ChapterRecord)
                    .where(ChapterRecord.is_active.is_(True))
                    .order_by(ChapterRecord.sort_order, ChapterRecord.code)
                )
            )
            points = list(
                await session.scalars(
                    select(KnowledgePointRecord)
                    .where(KnowledgePointRecord.is_active.is_(True))
                    .order_by(KnowledgePointRecord.sort_order, KnowledgePointRecord.code)
                )
            )
        result: list[dict[str, object]] = []
        for subject in subjects:
            subject_chapters = [
                chapter for chapter in chapters if chapter.subject_id == subject.id
            ]
            chapter_ids = {chapter.id for chapter in subject_chapters}
            subject_points = [
                point for point in points if point.chapter_id in chapter_ids
            ]
            result.append(
                {
                    "id": subject.id,
                    "code": subject.code,
                    "name": subject.name,
                    "chapters": [
                        {
                            "id": chapter.id,
                            "code": chapter.code,
                            "name": chapter.name,
                            "points": [
                                _point_dict(point)
                                for point in subject_points
                                if point.chapter_id == chapter.id
                            ],
                        }
                        for chapter in subject_chapters
                    ],
                }
            )
        return result

    async def subject_by_code(self, subject_code: str) -> dict[str, object] | None:
        catalog = await self.catalog()
        for subject in catalog:
            if subject["code"] == subject_code:
                return subject
        return None

    async def resolve_point_records(
        self, subject_id: UUID, codes: Sequence[str]
    ) -> dict[str, dict[str, object]]:
        if not codes:
            return {}
        async with self._sessions() as session:
            chapter_ids = list(
                await session.scalars(
                    select(ChapterRecord.id).where(
                        ChapterRecord.subject_id == subject_id,
                        ChapterRecord.is_active.is_(True),
                    )
                )
            )
            if not chapter_ids:
                return {}
            rows = list(
                await session.scalars(
                    select(KnowledgePointRecord).where(
                        KnowledgePointRecord.subject_id == subject_id,
                        KnowledgePointRecord.chapter_id.in_(chapter_ids),
                        KnowledgePointRecord.is_active.is_(True),
                        KnowledgePointRecord.code.in_(list(codes)),
                    )
                )
            )
        return {row.code: _point_dict(row) for row in rows}

    async def resolve_chapter_records(
        self, subject_id: UUID, codes: Sequence[str]
    ) -> dict[str, dict[str, object]]:
        if not codes:
            return {}
        async with self._sessions() as session:
            rows = list(
                await session.scalars(
                    select(ChapterRecord).where(
                        ChapterRecord.subject_id == subject_id,
                        ChapterRecord.is_active.is_(True),
                        ChapterRecord.code.in_(list(codes)),
                    )
                )
            )
        return {
            row.code: {
                "id": row.id,
                "code": row.code,
                "name": row.name,
                "subject_id": row.subject_id,
            }
            for row in rows
        }

    async def slug_point_records(self, subject_id: UUID) -> list[dict[str, object]]:
        async with self._sessions() as session:
            chapter_ids = list(
                await session.scalars(
                    select(ChapterRecord.id).where(
                        ChapterRecord.subject_id == subject_id,
                        ChapterRecord.is_active.is_(True),
                    )
                )
            )
            if not chapter_ids:
                return []
            rows = list(
                await session.scalars(
                    select(KnowledgePointRecord)
                    .where(
                        KnowledgePointRecord.subject_id == subject_id,
                        KnowledgePointRecord.chapter_id.in_(chapter_ids),
                        KnowledgePointRecord.is_active.is_(True),
                    )
                    .order_by(KnowledgePointRecord.sort_order, KnowledgePointRecord.code)
                )
            )
        return [_point_dict(row) for row in rows]

    # ------------------------------------------------------------------
    # 学情、错题与统计
    # ------------------------------------------------------------------

    async def mastery_overview(self, user_id: UUID) -> dict[str, object]:
        async with self._sessions() as session:
            return await SqlAlchemyMasteryStore(session).overview(user_id)

    async def weak_point_codes(
        self, user_id: UUID, subject_id: UUID, limit: int = 3
    ) -> list[str]:
        overview = await self.mastery_overview(user_id)
        subjects = overview.get("subjects")
        if not isinstance(subjects, list):
            return []
        target: list[dict[str, object]] = []
        for subject in subjects:
            if isinstance(subject, dict) and str(subject.get("id")) == str(subject_id):
                points = subject.get("knowledge_points")
                if isinstance(points, list):
                    target = [point for point in points if isinstance(point, dict)]
                break
        candidates = [
            point
            for point in target
            if int(str(point.get("answered_count", 0))) > 0
        ]
        candidates.sort(key=lambda point: float(str(point.get("overall", 0.0))))
        return [str(point["code"]) for point in candidates[:limit]]

    async def wrong_recent(
        self, user_id: UUID, limit: int = 5
    ) -> list[dict[str, object]]:
        async with self._sessions() as session:
            rows = (
                await session.execute(
                    select(WrongQuestionRecord, ExerciseItemRecord, QuestionRecord)
                    .join(
                        ExerciseItemRecord,
                        ExerciseItemRecord.id == WrongQuestionRecord.last_exercise_item_id,
                    )
                    .join(QuestionRecord, QuestionRecord.id == WrongQuestionRecord.question_id)
                    .where(
                        WrongQuestionRecord.user_id == user_id,
                        WrongQuestionRecord.status == "active",
                    )
                    .order_by(
                        WrongQuestionRecord.last_wrong_at.desc(),
                        WrongQuestionRecord.id.desc(),
                    )
                    .limit(limit)
                )
            ).all()
        items: list[dict[str, object]] = []
        for wrong, item, question in rows:
            snapshot = item.snapshot
            items.append(
                {
                    "wrong_id": str(wrong.id),
                    "question_id": str(question.id),
                    "stem_preview": _preview(str(snapshot.get("stem") or question.stem)),
                    "type": str(snapshot.get("type") or question.type),
                    "difficulty": str(snapshot.get("difficulty") or question.difficulty),
                    "error_cause": wrong.error_cause,
                    "error_cause_label": _WRONG_TYPE_LABELS.get(
                        wrong.error_cause or "", "未标注"
                    ),
                    "wrong_count": wrong.wrong_count,
                    "last_wrong_at": wrong.last_wrong_at.isoformat(),
                }
            )
        return items

    async def today_review(
        self, user_id: UUID, today: date, limit: int = 5
    ) -> dict[str, object]:
        async with self._sessions() as session:
            raw = await WrongReviewStore(session).today(user_id, today)
        raw_items = raw.get("items")
        items = raw_items if isinstance(raw_items, list) else []
        result_items: list[dict[str, object]] = []
        for item in items[:limit]:
            if not isinstance(item, dict):
                continue
            result_items.append(
                {
                    "plan_id": str(item.get("plan_id", "")),
                    "round": item.get("round"),
                    "due_date": str(item.get("due_date", "")),
                    "wrong_id": str(item.get("wrong_id", "")),
                    "question_id": str(item.get("question_id", "")),
                    "stem_preview": _preview(str(item.get("stem") or "")),
                    "type": str(item.get("type") or ""),
                }
            )
        return {"due_count": len(items), "items": result_items}

    async def statistics(self, user_id: UUID, now: datetime) -> dict[str, object]:
        since = now - timedelta(days=30)
        async with self._sessions() as session:
            submitted = int(
                await session.scalar(
                    select(func.count())
                    .select_from(ExerciseRecord)
                    .where(
                        ExerciseRecord.user_id == user_id,
                        ExerciseRecord.status == "submitted",
                    )
                )
                or 0
            )
            answer_total = int(
                await session.scalar(
                    select(func.count())
                    .select_from(AnswerRecord)
                    .where(AnswerRecord.user_id == user_id)
                )
                or 0
            )
            answer_correct = int(
                await session.scalar(
                    select(func.count())
                    .select_from(AnswerRecord)
                    .where(
                        AnswerRecord.user_id == user_id,
                        AnswerRecord.is_correct.is_(True),
                    )
                )
                or 0
            )
            active_wrong = int(
                await session.scalar(
                    select(func.count())
                    .select_from(WrongQuestionRecord)
                    .where(
                        WrongQuestionRecord.user_id == user_id,
                        WrongQuestionRecord.status == "active",
                    )
                )
                or 0
            )
            recent_answers = int(
                await session.scalar(
                    select(func.count())
                    .select_from(AnswerRecord)
                    .where(
                        AnswerRecord.user_id == user_id,
                        AnswerRecord.created_at >= since,
                    )
                )
                or 0
            )
        rate = round(answer_correct / answer_total, 3) if answer_total else 0.0
        return {
            "submitted_exercise_count": submitted,
            "answered_count": answer_total,
            "correct_rate": rate,
            "active_wrong_count": active_wrong,
            "recent_30d_answer_count": recent_answers,
        }

    async def recommendations(
        self, user_id: UUID, subject_id: UUID | None, now: datetime
    ) -> list[dict[str, object]]:
        async with self._sessions() as session:
            points = await load_recommendation_points(
                session, user_id=user_id, subject_id=subject_id, now=now
            )
        items = recommend(points, now=now, subject_id=subject_id)
        return [
            {
                "kp_code": item.kp_code,
                "kp_name": item.kp_name,
                "subject_name": item.subject_name,
                "chapter_name": item.chapter_name,
                "mastery": float(item.mastery),
                "overall": float(item.overall),
                "recommended_path": item.recommended_path.value,
                "path_label": RECOMMENDATION_PATH_LABELS.get(
                    item.recommended_path, item.recommended_path.value
                ),
                "reason": item.reason,
            }
            for item in items
        ]

    async def daily_goal(self, user_id: UUID) -> int:
        async with self._sessions() as session:
            preferences = await load_user_preferences(session, user_id)
        return int(preferences.daily_goal)

    async def learning_report(
        self,
        user_id: UUID,
        today: date,
        *,
        days: int = 7,
        subject_id: UUID | None = None,
    ) -> dict[str, object]:
        async with self._sessions() as session:
            view = await SqlAlchemyLearningReportStore(session).report(
                user_id, subject_id, days, today
            )
        summary = view.summary
        digestion = view.wrong_digestion
        return {
            "days": days,
            "today_answered": summary.today_answered,
            "streak_days": summary.streak_days,
            "practice_days": summary.practice_days,
            "total_answered": summary.total_answered,
            "overall_correct_rate": summary.overall_correct_rate,
            "window_answered": summary.window_answered,
            "window_correct_rate": summary.window_correct_rate,
            "wrong_digestion": {
                "active": digestion.active,
                "mastered": digestion.mastered,
                "removed": digestion.removed,
                "total": digestion.total,
                "rate": digestion.rate,
            },
        }

    async def list_published_presets(
        self,
        user_id: UUID,
        subject_id: UUID | None,
        limit: int,
        now: datetime,
    ) -> list[dict[str, object]]:
        async with self._sessions() as session:
            page = await SqlAlchemyPresetPaperStore(session).list_shelf(
                user_id=user_id,
                filters=PresetShelfFilters(subject_id=subject_id),
                page=1,
                size=limit,
                now=now,
            )
        items: list[dict[str, object]] = []
        for item in page.items:
            items.append(
                {
                    "preset_paper_id": str(item.id),
                    "title": item.title,
                    "subject_name": item.subject.name,
                    "target_count": item.target_count,
                    "difficulty_label": _difficulty_label(item.dominant_difficulty.value),
                    "attempt_count": item.attempt_count,
                    "completed": item.completed,
                    "latest_correct_rate": (
                        round(item.latest_score.correct_rate, 3)
                        if item.latest_score is not None
                        else None
                    ),
                }
            )
        return items

    async def search_wrong_questions(
        self,
        user_id: UUID,
        *,
        subject_id: UUID | None,
        knowledge_point_code: str | None,
        error_cause: str | None,
        status: str,
        query: str | None,
        limit: int,
    ) -> list[dict[str, object]]:
        conditions = [
            WrongQuestionRecord.user_id == user_id,
            WrongQuestionRecord.status == status,
        ]
        if subject_id is not None:
            conditions.append(QuestionRecord.subject_id == subject_id)
        if error_cause is not None:
            conditions.append(WrongQuestionRecord.error_cause == error_cause)
        if knowledge_point_code:
            point_conditions = [KnowledgePointRecord.code == knowledge_point_code]
            if subject_id is not None:
                point_conditions.append(KnowledgePointRecord.subject_id == subject_id)
            conditions.append(
                QuestionRecord.id.in_(
                    select(QuestionKnowledgePointRecord.question_id)
                    .join(
                        KnowledgePointRecord,
                        KnowledgePointRecord.id
                        == QuestionKnowledgePointRecord.knowledge_point_id,
                    )
                    .where(*point_conditions)
                )
            )
        needle = (query or "").strip()
        if needle:
            conditions.append(
                ExerciseItemRecord.snapshot["stem"].astext.ilike(f"%{needle}%")
            )
        async with self._sessions() as session:
            rows = (
                await session.execute(
                    select(WrongQuestionRecord, QuestionRecord, ExerciseItemRecord)
                    .join(
                        ExerciseItemRecord,
                        ExerciseItemRecord.id
                        == WrongQuestionRecord.last_exercise_item_id,
                    )
                    .join(
                        QuestionRecord,
                        QuestionRecord.id == WrongQuestionRecord.question_id,
                    )
                    .where(*conditions)
                    .order_by(
                        WrongQuestionRecord.last_wrong_at.desc(),
                        WrongQuestionRecord.id.desc(),
                    )
                    .limit(limit)
                )
            ).all()
        items: list[dict[str, object]] = []
        for wrong, question, item in rows:
            snapshot = item.snapshot
            question_type = str(snapshot.get("type") or question.type)
            items.append(
                {
                    "wrong_id": str(wrong.id),
                    "question_id": str(question.id),
                    "stem_preview": _preview(str(snapshot.get("stem") or question.stem)),
                    "type_label": _TYPE_LABELS.get(question_type, question_type),
                    "error_cause_label": _WRONG_TYPE_LABELS.get(
                        wrong.error_cause or "", "未标注"
                    ),
                    "wrong_count": wrong.wrong_count,
                    "last_wrong_at": wrong.last_wrong_at.isoformat(),
                }
            )
        return items

    # ------------------------------------------------------------------
    # 题目检索与讲解数据
    # ------------------------------------------------------------------

    async def search_questions(
        self,
        *,
        user_id: UUID,
        query_vector: Sequence[float],
        embedding_model: str,
        embedding_dimension: int,
        limit: int,
        difficulty: str | None,
        question_type: str | None,
    ) -> list[dict[str, object]]:
        async with self._sessions() as session:
            statement = (
                select(QuestionRecord, SubjectRecord.name)
                .join(SubjectRecord, SubjectRecord.id == QuestionRecord.subject_id)
                .where(
                    QuestionRecord.is_deleted.is_(False),
                    QuestionRecord.status == "active",
                    QuestionRecord.type.in_(_OBJECTIVE_VALUES),
                    SubjectRecord.is_active.is_(True),
                    QuestionRecord.embedding.is_not(None),
                    QuestionRecord.embedding_model == embedding_model,
                    QuestionRecord.embedding_dimension == embedding_dimension,
                    or_(
                        QuestionRecord.visibility == "public",
                        QuestionRecord.owner_id == user_id,
                    ),
                )
            )
            if difficulty is not None:
                statement = statement.where(QuestionRecord.difficulty == difficulty)
            if question_type is not None:
                statement = statement.where(QuestionRecord.type == question_type)
            rows = (
                await session.execute(
                    statement.order_by(
                        QuestionRecord.embedding.cosine_distance(list(query_vector))
                    ).limit(limit)
                )
            ).all()
            question_ids = [question.id for question, _ in rows]
            points_by_question = await self._points_for_questions(session, question_ids)
        results: list[dict[str, object]] = []
        for question, subject_name in rows:
            point_info = points_by_question.get(question.id, {"codes": [], "primary": None})
            primary = point_info["primary"]
            primary_code = primary["code"] if isinstance(primary, dict) else ""
            primary_name = primary["name"] if isinstance(primary, dict) else ""
            results.append(
                {
                    "question_id": str(question.id),
                    "stem_preview": _preview(question.stem),
                    "type": question.type,
                    "type_label": _TYPE_LABELS.get(question.type, question.type),
                    "difficulty": question.difficulty,
                    "difficulty_label": _difficulty_label(question.difficulty),
                    "bloom_level": question.bloom_level,
                    "bloom_level_label": _bloom_label(question.bloom_level),
                    "primary_knowledge_point_code": primary_code,
                    "primary_knowledge_point_name": primary_name,
                    "knowledge_point_codes": point_info["codes"],
                    "subject_name": subject_name or "",
                }
            )
        return results

    async def load_question_detail(
        self, *, user_id: UUID, question_id: UUID
    ) -> dict[str, object] | None:
        async with self._sessions() as session:
            question = await session.get(QuestionRecord, question_id)
            if question is None or question.is_deleted:
                return None
            subject = await session.get(SubjectRecord, question.subject_id)
            answer_record = await session.scalar(
                select(AnswerRecord)
                .where(
                    AnswerRecord.user_id == user_id,
                    AnswerRecord.question_id == question_id,
                )
                .order_by(AnswerRecord.created_at.desc(), AnswerRecord.id.desc())
                .limit(1)
            )
            has_wrong = await session.scalar(
                select(WrongQuestionRecord.id)
                .where(
                    WrongQuestionRecord.user_id == user_id,
                    WrongQuestionRecord.question_id == question_id,
                )
                .limit(1)
            )
            answered = answer_record is not None or has_wrong is not None
            active_subject = subject is not None and subject.is_active
            visible_current = bool(
                active_subject
                and question.status == "active"
                and (
                    question.visibility == "public"
                    or (
                        question.owner_id == user_id
                        and question.visibility == "private"
                    )
                )
            )
            own_generated = bool(
                active_subject
                and question.owner_id == user_id
                and question.visibility == "private"
                and question.status in {"auto_passed", "active"}
            )
            if not answered and not (visible_current or own_generated):
                return None
            snapshot: dict[str, object] | None = None
            version = 0 if answer_record is not None else question.version
            if answer_record is not None:
                item = await session.get(
                    ExerciseItemRecord, answer_record.exercise_item_id
                )
                if item is not None:
                    snapshot = dict(item.snapshot)
                    raw_version = snapshot.get("question_version", snapshot.get("version"))
                    if isinstance(raw_version, int) and not isinstance(raw_version, bool):
                        version = max(0, raw_version)
            if snapshot is not None:
                content = {
                    "type": str(snapshot.get("type") or question.type),
                    "stem": str(snapshot.get("stem") or question.stem),
                    "options": _options_payload(snapshot.get("options") or question.options),
                    "answer": snapshot.get("answer") or question.answer,
                    "analysis": str(snapshot.get("analysis") or question.analysis),
                    "difficulty": str(snapshot.get("difficulty") or question.difficulty),
                    "bloom_level": str(
                        snapshot.get("bloom_level") or question.bloom_level
                    ),
                    "knowledge_point_codes": [
                        str(code)
                        for code in cast(
                            list[object], snapshot.get("knowledge_point_codes") or []
                        )
                    ],
                    "primary_knowledge_point_code": str(
                        snapshot.get("primary_knowledge_point_code") or ""
                    ),
                }
            else:
                point_info = await self._points_for_questions(session, [question.id])
                info = point_info.get(question.id, {"codes": [], "primary": None})
                primary = info["primary"]
                content = {
                    "type": question.type,
                    "stem": question.stem,
                    "options": _options_payload(question.options),
                    "answer": question.answer,
                    "analysis": question.analysis,
                    "difficulty": question.difficulty,
                    "bloom_level": question.bloom_level,
                    "knowledge_point_codes": list(
                        cast(list[object], info["codes"])
                    ),
                    "primary_knowledge_point_code": (
                        primary["code"] if isinstance(primary, dict) else ""
                    ),
                }
            codes = [str(code) for code in cast(list[object], content["knowledge_point_codes"])]
            primary_code = str(content["primary_knowledge_point_code"] or "")
            if not primary_code and codes:
                primary_code = codes[0]
            point_rows = {
                row.code: row
                for row in await session.scalars(
                    select(KnowledgePointRecord).where(
                        KnowledgePointRecord.subject_id == question.subject_id,
                        KnowledgePointRecord.code.in_(codes or [primary_code or "__none__"]),
                    )
                )
            }
            primary_row = point_rows.get(primary_code)
            return {
                "question_id": question.id,
                "subject_id": question.subject_id,
                "subject_name": subject.name if subject is not None else "",
                "version": version,
                "answered": answered,
                **content,
                "knowledge_point_codes": codes,
                "primary_knowledge_point_code": primary_code,
                "primary_knowledge_point_name": (
                    primary_row.name if primary_row is not None else primary_code
                ),
                "primary_knowledge_point_id": (
                    primary_row.id if primary_row is not None else None
                ),
                "knowledge_point_names": {
                    code: (point_rows[code].name if code in point_rows else code)
                    for code in codes
                },
            }

    async def wrong_preview(
        self, *, user_id: UUID, wrong_id: UUID
    ) -> dict[str, object] | None:
        async with self._sessions() as session:
            wrong = await session.scalar(
                select(WrongQuestionRecord).where(
                    WrongQuestionRecord.id == wrong_id,
                    WrongQuestionRecord.user_id == user_id,
                )
            )
            if wrong is None:
                return None
            question = await session.get(QuestionRecord, wrong.question_id)
            item = await session.get(ExerciseItemRecord, wrong.last_exercise_item_id)
            snapshot = item.snapshot if item is not None else {}
        question_available = bool(
            question is not None
            and not question.is_deleted
            and question.status in {"auto_passed", "active"}
        )
        return {
            "wrong_id": wrong.id,
            "question_id": wrong.question_id,
            "question_available": question_available,
            "question_type": question.type if question is not None else "",
            "snapshot_type": str(snapshot.get("type") or ""),
            "difficulty": str(
                snapshot.get("difficulty")
                or (question.difficulty if question is not None else "")
            ),
            "bloom_level": str(
                snapshot.get("bloom_level")
                or (question.bloom_level if question is not None else "")
            ),
            "stem": str(
                snapshot.get("stem")
                or (question.stem if question is not None else "")
            ),
            "error_cause": wrong.error_cause,
            "error_cause_hint": str(snapshot.get("error_cause_hint") or ""),
        }

    async def get_cache(
        self,
        *,
        question_id: UUID,
        question_version: int,
        kind: str,
        level: int,
        context_hash: str,
    ) -> dict[str, object] | None:
        async with self._sessions() as session:
            row = await session.scalar(
                select(AiResponseCacheRecord).where(
                    AiResponseCacheRecord.question_id == question_id,
                    AiResponseCacheRecord.question_version == question_version,
                    AiResponseCacheRecord.kind == kind,
                    AiResponseCacheRecord.level == level,
                    AiResponseCacheRecord.context_hash == context_hash,
                )
            )
            if row is None:
                return None
            return {"content": row.content, "model": row.model, "tokens": row.tokens}

    async def save_cache(
        self,
        *,
        question_id: UUID,
        question_version: int,
        kind: str,
        level: int,
        context_hash: str,
        content: str,
        model: str,
        tokens: int,
        now: datetime,
    ) -> str:
        async with self._sessions() as session:
            async with session.begin():
                statement = (
                    pg_insert(AiResponseCacheRecord)
                    .values(
                        id=uuid4(),
                        question_id=question_id,
                        question_version=question_version,
                        context_hash=context_hash,
                        kind=kind,
                        level=level,
                        content=content,
                        model=model,
                        tokens=max(0, tokens),
                        created_at=now,
                    )
                    .on_conflict_do_nothing(constraint="uq_ai_response_cache_key")
                )
                await session.execute(statement)
            existing = await session.scalar(
                select(AiResponseCacheRecord.content).where(
                    AiResponseCacheRecord.question_id == question_id,
                    AiResponseCacheRecord.question_version == question_version,
                    AiResponseCacheRecord.kind == kind,
                    AiResponseCacheRecord.level == level,
                    AiResponseCacheRecord.context_hash == context_hash,
                )
            )
            return str(existing or content)

    # ------------------------------------------------------------------
    # 模型用量与平台默认模型保护
    # ------------------------------------------------------------------

    async def record_model_usage(
        self,
        *,
        user_id: UUID,
        feature: str,
        model: str,
        model_source: str,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int,
        estimated: bool,
        cost_yuan: float,
        latency_ms: int,
        status: str,
        error_code: str | None,
        now: datetime,
    ) -> None:
        async with self._sessions() as session, session.begin():
            session.add(
                ModelUsageRecord(
                    id=uuid4(),
                    user_id=user_id,
                    task_id=None,
                    feature=feature,
                    model=model,
                    model_source=model_source,
                    input_tokens=max(0, input_tokens),
                    output_tokens=max(0, output_tokens),
                    cached_input_tokens=max(0, cached_input_tokens),
                    estimated=estimated,
                    cost_yuan=Decimal(str(max(0.0, cost_yuan))),
                    latency_ms=max(0, latency_ms),
                    status=status,
                    error_code=error_code,
                    created_at=now,
                )
            )

    async def record_embedding_usage(
        self,
        *,
        model: str,
        dimension: int,
        prompt_tokens: int,
        cost_yuan: float,
        latency_ms: int,
        success: bool,
        error_code: str | None,
        feature: str = "assistant",
    ) -> None:
        async with self._sessions() as session, session.begin():
            session.add(
                EmbeddingUsageRecord(
                    id=uuid4(),
                    feature=feature,
                    model=model,
                    dimension=dimension,
                    prompt_tokens=max(0, prompt_tokens),
                    cost_yuan=Decimal(str(max(0.0, cost_yuan))),
                    latency_ms=max(0, latency_ms),
                    success=success,
                    error_code=error_code,
                    document_id=None,
                    job_id=None,
                )
            )

    async def monthly_official_assistant_cost(
        self, *, month_start: datetime
    ) -> float:
        async with self._sessions() as session:
            total = await session.scalar(
                select(func.coalesce(func.sum(ModelUsageRecord.cost_yuan), 0)).where(
                    ModelUsageRecord.feature.in_(("assistant", "tutor")),
                    ModelUsageRecord.model_source == "official",
                    ModelUsageRecord.created_at >= month_start,
                )
            )
            return float(total or 0)

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------

    async def _points_for_questions(
        self, session: AsyncSession, question_ids: Sequence[UUID]
    ) -> dict[UUID, dict[str, object]]:
        if not question_ids:
            return {}
        rows = (
            await session.execute(
                select(
                    QuestionKnowledgePointRecord.question_id,
                    KnowledgePointRecord.code,
                    KnowledgePointRecord.name,
                    QuestionKnowledgePointRecord.is_primary,
                )
                .join(
                    KnowledgePointRecord,
                    KnowledgePointRecord.id
                    == QuestionKnowledgePointRecord.knowledge_point_id,
                )
                .where(QuestionKnowledgePointRecord.question_id.in_(list(question_ids)))
                .order_by(
                    QuestionKnowledgePointRecord.is_primary.desc(),
                    KnowledgePointRecord.sort_order,
                    KnowledgePointRecord.code,
                )
            )
        ).all()
        grouped: dict[UUID, dict[str, object]] = {}
        for question_id, code, name, is_primary in rows:
            entry = grouped.setdefault(question_id, {"codes": [], "primary": None})
            codes = entry["codes"]
            assert isinstance(codes, list)
            codes.append(code)
            if is_primary and entry["primary"] is None:
                entry["primary"] = {"code": code, "name": name}
        return grouped


_TYPE_LABELS = {
    "single_choice": "单选题",
    "multiple_choice": "多选题",
    "judge": "判断题",
    "fill_blank": "填空题",
    "code_fill": "代码填空",
    "short_answer": "简答题",
    "coding": "代码编写题",
}
_DIFFICULTY_LABELS = {"basic": "基础", "intermediate": "提高", "advanced": "综合"}
_BLOOM_LABELS = {
    "remember": "记忆",
    "understand": "理解",
    "apply": "应用",
    "analyze": "分析",
}


def _difficulty_label(value: str) -> str:
    return _DIFFICULTY_LABELS.get(value, value)


def _bloom_label(value: str) -> str:
    return _BLOOM_LABELS.get(value, value)


def _preview(text: str, limit: int = 160) -> str:
    clean = " ".join(text.split())
    return clean if len(clean) <= limit else clean[: limit - 1] + "…"


def _point_dict(point: KnowledgePointRecord) -> dict[str, object]:
    return {
        "id": point.id,
        "code": point.code,
        "name": point.name,
        "chapter_id": point.chapter_id,
        "subject_id": point.subject_id,
        "reference_difficulty": point.reference_difficulty,
        "bloom_levels": list(point.bloom_levels),
    }


def _options_payload(raw: object) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    result: list[dict[str, str]] = []
    for entry in raw:
        if isinstance(entry, dict):
            result.append(
                {
                    "key": str(entry.get("key", "")),
                    "text": str(entry.get("text", "")),
                }
            )
    return result


def _conversation_view(
    record: AssistantConversationRecord, *, max_turns: int
) -> dict[str, object]:
    return {
        "id": str(record.id),
        "title": record.title,
        "status": record.status,
        "turn_count": record.turn_count,
        "max_turns": max_turns,
        "tokens_in": record.tokens_in,
        "tokens_out": record.tokens_out,
        "cost_yuan": float(record.cost_yuan),
        "created_at": record.created_at.isoformat(),
        "updated_at": record.updated_at.isoformat(),
        "ended_at": record.ended_at.isoformat() if record.ended_at is not None else None,
    }


def _attachment_view(record: AssistantAttachmentRecord) -> dict[str, object]:
    return {
        "id": str(record.id),
        "filename": record.filename,
        "media_type": record.media_type,
        "file_size": record.file_size,
        "char_count": record.char_count,
    }


def _tool_call_view(record: ToolCallRecord) -> dict[str, object]:
    return {
        "id": str(record.id),
        "tool_call_id": str(record.id),
        "seq": record.seq,
        "tool": record.tool_name,
        "tool_name": record.tool_name,
        "args": record.args,
        "status": record.status,
        "refusal_reason": record.refusal_reason,
        "card": record.card,
        "result_summary": record.result_summary,
        "error_message": record.error_message,
        "latency_ms": record.latency_ms,
        "cost_yuan": float(record.cost_yuan),
        "created_at": record.created_at.isoformat(),
        "confirmed_at": (
            record.confirmed_at.isoformat() if record.confirmed_at is not None else None
        ),
    }


