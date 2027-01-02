"""AI 学习助手会话编排、工具执行与确认用例。"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import time
from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import cast
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.assistant_prompts import (
    ASSISTANT_RECENT_WINDOW_MESSAGES,
    MAX_CONTEXT_SUMMARY_CHARS,
    SUMMARY_UPDATE_MIN_MESSAGES,
    build_assistant_messages,
    build_attachment_prompt,
    build_context_summary_prompt,
    build_explain_messages,
    build_knowledge_point_messages,
    build_system_prompt,
    explain_context_hash,
    preview_text,
)
from app.application.auth_ports import Clock
from app.application.export_ports import ExportActiveExists
from app.application.export_service import WorkbookExportService
from app.application.generation_ports import (
    CreateGenerationTaskCommand,
    GenerationActiveScopeExists,
    GenerationCountNotSupported,
    GenerationScopeInvalid,
    GenerationTaskCreated,
    GenerationTypeNotSupported,
    IdempotencyKeyConflict,
)
from app.application.generation_task_service import GenerationTaskService
from app.application.knowledge_base_ports import EmbeddingServiceError, ValidatedUpload
from app.application.llm_ports import (
    LlmMessage,
    LlmResult,
    LlmServiceError,
    stream_provider,
)
from app.application.model_gateway import ResolvedLlm, resolve_assistant_llm
from app.application.model_settings_service import ModelSettingsService
from app.application.today_plan_service import TodayPlanService
from app.application.variant_ports import (
    CreateVariantTaskCommand,
    VariantCauseRequired,
    VariantSourceTypeUnsupported,
    VariantSourceUnavailable,
)
from app.application.variant_task_service import VariantTaskService
from app.application.workbook_ports import (
    PaperPreviewView,
    PaperRequest,
    PaperScopeInvalid,
    SubjectNotFound,
    WorkbookCreatedView,
)
from app.application.workbook_service import WorkbookService
from app.core.config import Settings
from app.domain.assistant import (
    ASSISTANT_INTERRUPTED_SUFFIX,
    FALLBACK_MESSAGE,
    INVALID_ARGS_MESSAGE,
    KNOWLEDGE_POINT_NOT_FOUND_MESSAGE,
    MAX_ATTACHMENT_BYTES,
    MAX_ATTACHMENT_COUNT,
    MAX_ATTACHMENT_PAGES,
    MAX_ATTACHMENT_PARSED_CHARS,
    MAX_ATTACHMENT_STORED_CHARS,
    MODEL_UNAVAILABLE_MESSAGE,
    PRESET_PAPER_EMPTY_MESSAGE,
    PROTECTION_MESSAGE,
    QUESTION_NOT_FOUND_MESSAGE,
    SCOPE_INVALID_MESSAGE,
    STAGE_LABELS,
    SUBJECT_NOT_FOUND_MESSAGE,
    TOOL_DEFINITIONS,
    UNKNOWN_TOOL_MESSAGE,
    WRONG_NOT_FOUND_MESSAGE,
    AssistantAttachmentLimitReached,
    AssistantAttachmentNotFound,
    AssistantAttachmentTooLarge,
    AssistantConversationBusy,
    AssistantConversationNotFound,
    AssistantMessageStatus,
    AssistantRegenerateUnsupported,
    AssistantToolCallBusy,
    AssistantToolCallNotFound,
    AssistantToolCallStateInvalid,
    AssistantToolPrepareError,
    BuildWorkbookArgs,
    EventName,
    ExplainKnowledgePointArgs,
    ExplainQuestionArgs,
    GenerateExerciseArgs,
    GenerateVariantsArgs,
    ListPresetPapersArgs,
    PlanLearningArgs,
    QueryLearningStateArgs,
    RefusalReason,
    SearchQuestionsArgs,
    SearchWrongQuestionsArgs,
    StageName,
    ToolArgsInvalid,
    ToolCallDraft,
    ToolName,
    ToolStatus,
    exercise_question_counts,
    parse_tool_args,
    refusal_check,
    tool_definitions,
    validate_tool_args,
)
from app.domain.export import ExportSource, normalize_formats
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.knowledge_base import validate_embedding_vector
from app.domain.learning_plan import (
    build_learning_plan,
    build_plan_points,
    learning_plan_summary,
    plan_day_payload,
)
from app.domain.model_settings import (
    CustomModelUnavailable,
    ModelScope,
    ModelSettingsInvalid,
    ModelSource,
)
from app.domain.paper import PaperSelectionInvalid
from app.domain.questions import QUESTION_TYPE_LABELS, QuestionType
from app.domain.variant import (
    VariantCause,
    build_variant_plan,
    is_variant_type_supported,
)
from app.infrastructure.assistant_store import AssistantRepository, TurnSaved
from app.infrastructure.document_parsers import parse_document, validate_upload
from app.infrastructure.document_storage import LocalDocumentStorage
from app.infrastructure.embedding_providers import create_embedding_provider
from app.infrastructure.generation_store import SqlAlchemyGenerationTaskStore
from app.infrastructure.knowledge_base_store import SqlAlchemyDocumentStore
from app.infrastructure.model_settings_store import SqlAlchemyUserModelStore
from app.infrastructure.preset_paper_store import SqlAlchemyPresetPaperStore
from app.infrastructure.today_plan_store import SqlAlchemyTodayPlanStore
from app.infrastructure.workbook_export_store import SqlAlchemyWorkbookExportStore
from app.infrastructure.workbook_store import SqlAlchemyWorkbookStore

logger = logging.getLogger(__name__)

_TYPE_LABELS = {
    **QUESTION_TYPE_LABELS,
    "code_fill": "代码填空",
}
_DIFFICULTY_LABELS = {"basic": "基础", "intermediate": "提高", "advanced": "综合"}
_BLOOM_LABELS = {
    "remember": "记忆",
    "understand": "理解",
    "apply": "应用",
    "analyze": "分析",
}
_CAUSE_LABELS = {
    "concept": "概念理解",
    "review": "复习遗忘",
    "calculation": "计算失误",
    "method": "方法选择",
}
_STRATEGY_LABELS = {
    "mastery_driven": "学情驱动",
    "difficulty_gradient": "难度梯度",
    "random": "随机组卷",
}
_FORMAT_LABELS = {
    "docx": "Word（.docx）",
    "pdf": "PDF",
    "markdown": "Markdown（.md）",
}
_ALTERNATIVES: list[dict[str, str]] = [
    {"label": "智能出题", "path": "/generate"},
    {"label": "薄弱点推荐", "path": "/recommendations"},
    {"label": "错题复习", "path": "/wrong"},
    {"label": "预置练习册", "path": "/preset-papers"},
]
_PROTECTION_ALTERNATIVES: list[dict[str, str]] = [
    {"label": "前往模型设置", "path": "/settings/model"},
    *_ALTERNATIVES,
]


class _SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class ToolOutput:
    card: dict[str, object]
    summary: str
    cost_yuan: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0


@dataclass(frozen=True, slots=True)
class ToolExecutionFailure(Exception):
    message: str
    extra_card: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class WritePreparation:
    title: str
    detail: list[str]
    estimate: dict[str, object]


@dataclass(frozen=True, slots=True)
class WriteExecutionResult:
    status: str
    card: dict[str, object]
    result_summary: str
    error_message: str | None
    latency_ms: int


MAX_ASSISTANT_CONTENT = 4000


@dataclass(frozen=True, slots=True)
class _TurnRequest:
    user_id: UUID
    conversation_id: UUID
    content: str
    history: list[dict[str, object]]
    attachments: list[dict[str, object]]
    model_source: ModelSource | None
    now: datetime
    context_summary: str = ""
    summary_through_seq: int = 0
    summary_messages: tuple[dict[str, object], ...] = ()
    replace_message_id: UUID | None = None
    assistant_message_id: UUID | None = None


SUMMARY_TIMEOUT_SECONDS = 10.0


@dataclass(slots=True)
class _TurnState:
    assistant_message_id: UUID
    drafts: list[ToolCallDraft] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    cost_yuan: float = 0.0
    fallback: bool = False
    degraded: bool = False
    assistant_content: str = ""
    message_status: str = AssistantMessageStatus.COMPLETE.value
    model_source: str = ModelSource.OFFICIAL.value
    model: str = ""


def _stage_event(stage: StageName) -> dict[str, object]:
    return {
        "event": EventName.STAGE.value,
        "data": {"stage": stage.value, "label": STAGE_LABELS[stage.value]},
    }


def _delta_event(
    conversation_id: UUID, message_id: UUID, delta: str
) -> dict[str, object]:
    return {
        "event": EventName.MESSAGE_DELTA.value,
        "data": {
            "conversation_id": str(conversation_id),
            "message_id": str(message_id),
            "delta": delta,
        },
    }


def _append_assistant_text(state: _TurnState, delta: str) -> str:
    remaining = MAX_ASSISTANT_CONTENT - len(state.assistant_content)
    if remaining <= 0:
        return ""
    piece = delta[:remaining]
    state.assistant_content += piece
    return piece


def _draft_event(draft: ToolCallDraft) -> dict[str, object]:
    card = draft.card or {}
    if draft.status is ToolStatus.AWAITING_CONFIRM:
        return {
            "event": EventName.CONFIRM_CARD.value,
            "data": {
                "tool_call_id": str(draft.id),
                "tool": draft.tool_name,
                "status": "awaiting_confirm",
                "title": card.get("title", ""),
                "detail": card.get("detail", []),
                "estimate": card.get("estimate", {}),
                "card": card,
            },
        }
    return {
        "event": EventName.TOOL_CALL.value,
        "data": {
            "tool_call_id": str(draft.id),
            "tool": draft.tool_name,
            "status": draft.status.value,
            "args": draft.args,
            "card": draft.card,
            "error_message": draft.error_message,
        },
    }


def _no_tool_fallback_events(
    conversation_id: UUID, state: _TurnState
) -> tuple[dict[str, object], ...]:
    events: list[dict[str, object]] = []
    if not state.drafts:
        draft = _result_draft(
            tool_name="none",
            status=ToolStatus.REFUSED,
            refusal_reason=RefusalReason.NO_TOOL.value,
            message=FALLBACK_MESSAGE,
            alternatives=_ALTERNATIVES,
        )
        state.drafts.append(draft)
        events.append(_draft_event(draft))
    state.assistant_content = FALLBACK_MESSAGE
    state.fallback = True
    events.append(
        _delta_event(
            conversation_id, state.assistant_message_id, FALLBACK_MESSAGE
        )
    )
    return tuple(events)


async def _release_lock(session: AsyncSession, lock_value: int) -> None:
    try:
        await session.execute(
            text("SELECT pg_advisory_unlock(:lock_key)"),
            {"lock_key": lock_value},
        )
        await session.rollback()
    except Exception:
        logger.warning("释放助手会话锁失败", exc_info=True)
    finally:
        try:
            await session.close()
        except Exception:
            logger.warning("关闭助手会话锁连接失败", exc_info=True)


def _lock_key(value: str) -> int:
    return int.from_bytes(
        hashlib.sha256(value.encode("utf-8")).digest()[:8], "big", signed=True
    )


def _beijing_today(now: datetime) -> date:
    return (now.astimezone(UTC) + timedelta(hours=8)).date()


def _month_start_beijing(now: datetime) -> datetime:
    beijing = now.astimezone(UTC) + timedelta(hours=8)
    start = beijing.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return start - timedelta(hours=8)


def _extract_attachment(
    filename: str, media_type: str, content: bytes
) -> tuple[ValidatedUpload, str]:
    """同步校验并解析附件文本；由调用方放进工作线程执行，避免阻塞事件循环。"""

    validated = validate_upload(filename, media_type, content)
    pages = parse_document(
        validated.media,
        content,
        max_pages=MAX_ATTACHMENT_PAGES,
        max_chars=MAX_ATTACHMENT_PARSED_CHARS,
    )
    return validated, "\n".join(page.text for page in pages).strip()


class AssistantService:
    def __init__(
        self,
        *,
        settings: Settings,
        sessions: async_sessionmaker[AsyncSession],
        clock: Clock | None = None,
    ) -> None:
        self._settings = settings
        self._sessions = sessions
        self._clock: Clock = clock or _SystemClock()
        self._repo = AssistantRepository(sessions)

    async def _now(self) -> datetime:
        return self._clock.now()

    # ------------------------------------------------------------------
    # 会话
    # ------------------------------------------------------------------

    async def create_conversation(self, user_id: UUID) -> dict[str, object]:
        now = await self._now()
        return await self._repo.create_conversation(
            user_id=user_id,
            now=now,
            daily_limit=self._settings.assistant_daily_session_limit,
            max_turns=self._settings.assistant_max_turns,
        )

    async def list_conversations(
        self, user_id: UUID, *, page: int, size: int
    ) -> dict[str, object]:
        return await self._repo.list_conversations(
            user_id=user_id,
            page=page,
            size=size,
            max_turns=self._settings.assistant_max_turns,
        )

    async def get_conversation(
        self, user_id: UUID, conversation_id: UUID
    ) -> dict[str, object]:
        detail = await self._repo.get_conversation(
            user_id=user_id,
            conversation_id=conversation_id,
            max_turns=self._settings.assistant_max_turns,
            with_messages=True,
        )
        if detail is None:
            raise AssistantConversationNotFound()
        return detail

    async def delete_conversation(
        self, user_id: UUID, conversation_id: UUID
    ) -> None:
        now = await self._now()
        deleted = await self._repo.delete_conversation(
            user_id=user_id, conversation_id=conversation_id, now=now
        )
        if not deleted:
            raise AssistantConversationNotFound()

    # ------------------------------------------------------------------
    # 消息附件
    # ------------------------------------------------------------------

    async def upload_attachment(
        self,
        *,
        user_id: UUID,
        filename: str,
        media_type: str,
        content: bytes,
    ) -> dict[str, object]:
        clean_name = (
            filename.replace("\\", "/").split("/")[-1].strip()[:255] or "未命名文件"
        )
        if len(content) > MAX_ATTACHMENT_BYTES:
            raise AssistantAttachmentTooLarge()
        validated, extracted = await asyncio.to_thread(
            _extract_attachment, clean_name, media_type, content
        )
        stored = extracted[:MAX_ATTACHMENT_STORED_CHARS]
        now = await self._now()
        return await self._repo.create_attachment(
            user_id=user_id,
            filename=clean_name,
            media_type=validated.media.value,
            file_size=validated.file_size,
            content_text=stored,
            now=now,
        )

    async def delete_pending_attachment(
        self, *, user_id: UUID, attachment_id: UUID
    ) -> None:
        deleted = await self._repo.delete_pending_attachment(
            user_id=user_id, attachment_id=attachment_id
        )
        if not deleted:
            raise AssistantAttachmentNotFound()

    # ------------------------------------------------------------------
    # 消息发送（真流式：SSE 事件在生成过程中逐条产出）
    # ------------------------------------------------------------------

    async def send_message(
        self,
        *,
        user_id: UUID,
        conversation_id: UUID,
        content: str,
        attachment_ids: Sequence[UUID] = (),
        model_source: ModelSource | None = None,
    ) -> AsyncIterator[dict[str, object]]:
        now = await self._now()
        if len(attachment_ids) > MAX_ATTACHMENT_COUNT:
            raise AssistantAttachmentLimitReached()
        unique_attachment_ids = list(dict.fromkeys(attachment_ids))
        lock_value = _lock_key(f"assistant.conversation:{conversation_id}")
        lock_session = self._sessions()
        acquired = await lock_session.scalar(
            text("SELECT pg_try_advisory_lock(:lock_key)"),
            {"lock_key": lock_value},
        )
        if not acquired:
            await lock_session.close()
            raise AssistantConversationBusy()
        try:
            attachments = await self._repo.prepare_attachments(
                user_id=user_id, attachment_ids=unique_attachment_ids
            )
            context = await self._repo.load_turn_context(
                user_id=user_id,
                conversation_id=conversation_id,
                max_turns=self._settings.assistant_max_turns,
                recent_limit=ASSISTANT_RECENT_WINDOW_MESSAGES,
            )
            if context is None:
                raise AssistantConversationNotFound()
        except BaseException:
            await _release_lock(lock_session, lock_value)
            raise
        request = _TurnRequest(
            user_id=user_id,
            conversation_id=conversation_id,
            content=content,
            history=cast(list[dict[str, object]], context["messages"]),
            attachments=attachments,
            model_source=model_source,
            now=now,
            context_summary=str(context.get("context_summary") or ""),
            summary_through_seq=int(
                cast(int, context.get("context_summary_through_seq") or 0)
            ),
            summary_messages=tuple(
                cast(list[dict[str, object]], context.get("summary_messages", []))
            ),
        )
        return self._stream_turn_with_lock(request, lock_session, lock_value)

    async def regenerate(
        self,
        *,
        user_id: UUID,
        conversation_id: UUID,
        message_id: UUID,
        model_source: ModelSource | None = None,
    ) -> AsyncIterator[dict[str, object]]:
        """重新生成最后一条助手回复：不新增用户消息、不多占轮次。"""

        detail = await self._repo.get_conversation(
            user_id=user_id,
            conversation_id=conversation_id,
            max_turns=self._settings.assistant_max_turns,
            with_messages=True,
        )
        if detail is None:
            raise AssistantConversationNotFound()
        messages = cast(list[dict[str, object]], detail["messages"])
        assistant_ids = [
            str(item.get("id"))
            for item in messages
            if item.get("role") == "assistant"
        ]
        if not assistant_ids or assistant_ids[-1] != str(message_id):
            raise AssistantRegenerateUnsupported()
        last_user_content = ""
        for item in messages:
            if item.get("role") == "user":
                last_user_content = str(item.get("content") or "")
        now = await self._now()
        lock_value = _lock_key(f"assistant.conversation:{conversation_id}")
        lock_session = self._sessions()
        acquired = await lock_session.scalar(
            text("SELECT pg_try_advisory_lock(:lock_key)"),
            {"lock_key": lock_value},
        )
        if not acquired:
            await lock_session.close()
            raise AssistantConversationBusy()
        try:
            context = await self._repo.load_turn_context(
                user_id=user_id,
                conversation_id=conversation_id,
                max_turns=self._settings.assistant_max_turns,
                recent_limit=ASSISTANT_RECENT_WINDOW_MESSAGES,
                exclude_message_id=message_id,
                allow_ended=True,
            )
            if context is None:
                raise AssistantConversationNotFound()
        except BaseException:
            await _release_lock(lock_session, lock_value)
            raise
        history = cast(list[dict[str, object]], context["messages"])
        if not history or history[-1].get("role") != "user":
            await _release_lock(lock_session, lock_value)
            raise AssistantRegenerateUnsupported()
        request = _TurnRequest(
            user_id=user_id,
            conversation_id=conversation_id,
            content=last_user_content,
            history=history,
            attachments=[],
            model_source=model_source,
            now=now,
            context_summary=str(context.get("context_summary") or ""),
            summary_through_seq=int(
                cast(int, context.get("context_summary_through_seq") or 0)
            ),
            summary_messages=tuple(
                cast(list[dict[str, object]], context.get("summary_messages", []))
            ),
            replace_message_id=message_id,
            assistant_message_id=message_id,
        )
        return self._stream_turn_with_lock(request, lock_session, lock_value)

    async def _stream_turn_with_lock(
        self,
        request: _TurnRequest,
        lock_session: AsyncSession,
        lock_value: int,
    ) -> AsyncIterator[dict[str, object]]:
        state = _TurnState(
            assistant_message_id=request.assistant_message_id or uuid4()
        )
        saved: TurnSaved | None = None
        producer = self._produce_events(request, state)
        try:
            try:
                async for event in producer:
                    yield event
                saved = await self._save_turn(request, state)
            except (asyncio.CancelledError, GeneratorExit):
                if saved is None:
                    with contextlib.suppress(asyncio.CancelledError, RuntimeError):
                        await producer.aclose()
                    await self._persist_interrupted(request, state)
                raise
            yield self._done_event(request, state, saved)
        finally:
            release_task = asyncio.ensure_future(
                _release_lock(lock_session, lock_value)
            )
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.shield(release_task)

    async def _produce_events(
        self, request: _TurnRequest, state: _TurnState
    ) -> AsyncGenerator[dict[str, object], None]:
        refusal = refusal_check(request.content)
        if refusal is not None:
            message = _refusal_message(refusal)
            draft = _result_draft(
                tool_name="none",
                status=ToolStatus.REFUSED,
                refusal_reason=refusal.value,
                message=message,
                alternatives=_ALTERNATIVES,
            )
            state.drafts.append(draft)
            state.assistant_content = message
            state.fallback = True
            state.degraded = True
            yield _draft_event(draft)
            yield _delta_event(
                request.conversation_id, state.assistant_message_id, message
            )
            return
        try:
            resolved = await resolve_assistant_llm(
                settings=self._settings,
                sessions=self._sessions,
                user_id=request.user_id,
                prefer_source=request.model_source,
            )
        except (CustomModelUnavailable, ModelSettingsInvalid):
            resolved = None
        if resolved is None:
            message = MODEL_UNAVAILABLE_MESSAGE
            draft = _result_draft(
                tool_name="none",
                status=ToolStatus.REFUSED,
                refusal_reason=RefusalReason.MODEL_UNAVAILABLE.value,
                message=message,
                alternatives=_ALTERNATIVES,
            )
            state.drafts.append(draft)
            state.assistant_content = f"{message} {FALLBACK_MESSAGE}"
            state.fallback = True
            state.degraded = True
            yield _draft_event(draft)
            yield _delta_event(
                request.conversation_id,
                state.assistant_message_id,
                state.assistant_content,
            )
            return
        state.model_source = resolved.source.value
        state.model = resolved.model
        try:
            protected = await self._protection_triggered(
                user_id=request.user_id, resolved=resolved, now=request.now
            )
            if protected:
                draft = _result_draft(
                    tool_name="none",
                    status=ToolStatus.REFUSED,
                    refusal_reason=RefusalReason.PROTECTION.value,
                    message=PROTECTION_MESSAGE,
                    alternatives=_PROTECTION_ALTERNATIVES,
                )
                state.drafts.append(draft)
                state.assistant_content = PROTECTION_MESSAGE
                state.fallback = True
                state.degraded = True
                yield _draft_event(draft)
                yield _delta_event(
                    request.conversation_id,
                    state.assistant_message_id,
                    PROTECTION_MESSAGE,
                )
                return
            yield _stage_event(StageName.UNDERSTANDING)
            context_summary = await self._ensure_context_summary(
                request=request, resolved=resolved
            )
            summary_inputs = await self._prompt_inputs(request.user_id)
            system_prompt = build_system_prompt(
                catalog=cast(
                    list[dict[str, object]],
                    summary_inputs["catalog"],
                ),
                weak_points=cast(
                    list[dict[str, object]],
                    summary_inputs["weak_points"],
                ),
                recent_wrongs=cast(
                    list[dict[str, object]],
                    summary_inputs["recent_wrongs"],
                ),
                context_summary=context_summary,
            )
            history_messages: list[dict[str, object]] = []
            for item in request.history:
                item_content = str(item.get("content", ""))
                item_attachments = item.get("attachments")
                if isinstance(item_attachments, list) and item_attachments:
                    item_content = build_attachment_prompt(
                        item_content,
                        cast(list[dict[str, object]], item_attachments),
                    )
                history_messages.append(
                    {"role": item.get("role", ""), "content": item_content}
                )
            base_messages = build_assistant_messages(
                system_prompt=system_prompt,
                history=history_messages,
                user_content=build_attachment_prompt(
                    request.content, request.attachments
                ),
            )
            async for event in self._run_model_turn(
                user_id=request.user_id,
                resolved=resolved,
                base_messages=base_messages,
                now=request.now,
                state=state,
                conversation_id=request.conversation_id,
            ):
                yield event
        finally:
            await resolved.close()

    async def _ensure_context_summary(
        self, *, request: _TurnRequest, resolved: ResolvedLlm
    ) -> str:
        """在窗口外有未摘要的早期消息时增量更新会话纪要；失败时沿用旧摘要不阻塞回答。"""

        pending = list(request.summary_messages)
        if not pending:
            return request.context_summary
        if (
            request.summary_through_seq > 0
            and len(pending) < SUMMARY_UPDATE_MIN_MESSAGES
        ):
            return request.context_summary
        summary = await self._summarize_context(
            user_id=request.user_id,
            resolved=resolved,
            previous_summary=request.context_summary,
            messages=pending,
            now=request.now,
        )
        if not summary:
            return request.context_summary
        last_seq = int(cast(int, pending[-1].get("seq", 0)))
        if last_seq <= request.summary_through_seq:
            return request.context_summary
        try:
            saved = await self._repo.save_context_summary(
                user_id=request.user_id,
                conversation_id=request.conversation_id,
                summary=summary,
                through_seq=last_seq,
            )
        except Exception:
            logger.exception("保存助手会话摘要失败")
            return request.context_summary
        return summary if saved else request.context_summary

    async def _summarize_context(
        self,
        *,
        user_id: UUID,
        resolved: ResolvedLlm,
        previous_summary: str,
        messages: list[dict[str, object]],
        now: datetime,
    ) -> str:
        prompt = build_context_summary_prompt(
            previous_summary=previous_summary, messages=messages
        )
        started = time.perf_counter()
        timeout = min(SUMMARY_TIMEOUT_SECONDS, resolved.timeout_seconds)
        try:
            result = await asyncio.wait_for(
                resolved.provider.chat(
                    feature="assistant_summary",
                    messages=prompt,
                    temperature=0.2,
                    response_format=None,
                    timeout_seconds=timeout,
                    tools=None,
                    tool_choice=None,
                    max_tokens=self._settings.assistant_max_output_tokens,
                ),
                timeout=timeout,
            )
        except TimeoutError:
            latency_ms = max(0, round((time.perf_counter() - started) * 1000))
            logger.warning("助手会话摘要生成超时")
            await self._record_summary_usage(
                user_id=user_id,
                resolved=resolved,
                input_tokens=0,
                output_tokens=0,
                cached_input_tokens=0,
                estimated=True,
                latency_ms=latency_ms,
                status="failed",
                error_code="ASSISTANT_SUMMARY_TIMEOUT",
                now=now,
            )
            return ""
        except LlmServiceError as error:
            latency_ms = max(0, round((time.perf_counter() - started) * 1000))
            logger.warning("助手会话摘要生成失败: %s", error.code)
            await self._record_summary_usage(
                user_id=user_id,
                resolved=resolved,
                input_tokens=error.input_tokens,
                output_tokens=error.output_tokens,
                cached_input_tokens=error.cached_input_tokens,
                estimated=True,
                latency_ms=latency_ms,
                status="failed",
                error_code=error.code,
                now=now,
            )
            return ""
        latency_ms = max(0, round((time.perf_counter() - started) * 1000))
        usage = result.usage
        await self._record_summary_usage(
            user_id=user_id,
            resolved=resolved,
            input_tokens=(
                usage.input_tokens
                if usage is not None
                else max(1, sum(len(item.content) for item in prompt) // 4)
            ),
            output_tokens=(
                usage.output_tokens
                if usage is not None
                else max(1, len(result.text) // 4)
            ),
            cached_input_tokens=usage.cached_input_tokens if usage is not None else 0,
            estimated=usage is None,
            latency_ms=latency_ms,
            status="success",
            error_code=None,
            now=now,
        )
        text = result.text.strip()
        if text.startswith("```"):
            text = text.strip("`").strip()
        return text[:MAX_CONTEXT_SUMMARY_CHARS]

    async def _record_summary_usage(
        self,
        *,
        user_id: UUID,
        resolved: ResolvedLlm,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int,
        estimated: bool,
        latency_ms: int,
        status: str,
        error_code: str | None,
        now: datetime,
    ) -> None:
        cost = 0.0
        if resolved.source is ModelSource.OFFICIAL:
            cost = (
                input_tokens
                / 1_000_000
                * resolved.input_price_yuan_per_million
                + output_tokens
                / 1_000_000
                * resolved.output_price_yuan_per_million
            )
        await self._repo.record_model_usage(
            user_id=user_id,
            feature="assistant",
            model=resolved.model,
            model_source=resolved.source.value,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
            estimated=estimated,
            cost_yuan=cost,
            latency_ms=latency_ms,
            status=status,
            error_code=error_code,
            now=now,
        )

    async def _save_turn(
        self, request: _TurnRequest, state: _TurnState
    ) -> TurnSaved:
        replacing = request.replace_message_id is not None
        return await self._repo.save_turn(
            user_id=request.user_id,
            conversation_id=request.conversation_id,
            user_content=None if replacing else request.content,
            assistant_content=state.assistant_content,
            tool_calls=state.drafts,
            attachments=() if replacing else request.attachments,
            tokens_in=state.tokens_in,
            tokens_out=state.tokens_out,
            cost_yuan=state.cost_yuan,
            max_turns=self._settings.assistant_max_turns,
            now=request.now,
            assistant_message_id=state.assistant_message_id,
            message_status=state.message_status,
            replace_assistant_message_id=request.replace_message_id,
            assistant_model=state.model or None,
        )

    async def _persist_interrupted(
        self, request: _TurnRequest, state: _TurnState
    ) -> None:
        if not state.assistant_content.strip():
            return
        state.message_status = AssistantMessageStatus.STOPPED.value
        task = asyncio.ensure_future(self._save_turn_quietly(request, state))
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.shield(task)

    async def _save_turn_quietly(
        self, request: _TurnRequest, state: _TurnState
    ) -> None:
        try:
            await self._save_turn(request, state)
        except Exception:
            logger.exception("保存被停止的助手回复失败")

    def _done_event(
        self, request: _TurnRequest, state: _TurnState, saved: TurnSaved
    ) -> dict[str, object]:
        return {
            "event": EventName.DONE.value,
            "data": {
                "conversation_id": str(saved.conversation_id),
                "message_id": str(saved.assistant_message_id),
                "turn": saved.turn,
                "max_turns": saved.max_turns,
                "status": saved.status,
                "tokens_in": saved.tokens_in,
                "tokens_out": saved.tokens_out,
                "cost_yuan": saved.cost_yuan,
                "model_source": state.model_source,
                "model": state.model,
                "degraded": state.degraded,
                "fallback": state.fallback,
                "message_status": state.message_status,
            },
        }

    async def _protection_triggered(
        self, *, user_id: UUID, resolved: ResolvedLlm, now: datetime
    ) -> bool:
        threshold = self._settings.assistant_monthly_protection_yuan
        if resolved.source is not ModelSource.OFFICIAL or threshold <= 0:
            return False
        spent = await self._repo.monthly_official_assistant_cost(
            month_start=_month_start_beijing(now)
        )
        return spent >= threshold

    # ------------------------------------------------------------------
    # 模型循环与只读工具
    # ------------------------------------------------------------------

    async def _run_model_turn(
        self,
        *,
        user_id: UUID,
        resolved: ResolvedLlm,
        base_messages: tuple[LlmMessage, ...],
        now: datetime,
        state: _TurnState,
        conversation_id: UUID,
    ) -> AsyncIterator[dict[str, object]]:
        messages = list(base_messages)
        model_calls = 0
        read_tool_count = 0
        arg_retry_used = False
        stream_fn = stream_provider(resolved.provider)
        while model_calls < 4:
            model_calls += 1
            if model_calls > 1:
                yield _stage_event(StageName.COMPOSING)
            started = time.perf_counter()
            result: LlmResult | None = None
            try:
                if stream_fn is not None:
                    async for chunk in stream_fn.chat_stream(
                        feature="assistant",
                        messages=tuple(messages),
                        temperature=0.2,
                        response_format=None,
                        timeout_seconds=resolved.timeout_seconds,
                        tools=tool_definitions(),
                        tool_choice="auto",
                        max_tokens=self._settings.assistant_max_output_tokens,
                    ):
                        if chunk.delta:
                            piece = _append_assistant_text(
                                state, chunk.delta
                            )
                            if piece:
                                yield _delta_event(
                                    conversation_id,
                                    state.assistant_message_id,
                                    piece,
                                )
                        if chunk.result is not None:
                            result = chunk.result
                    if result is None:
                        raise LlmServiceError("LLM 流式响应缺少终止块")
                else:
                    result = await resolved.provider.chat(
                        feature="assistant",
                        messages=tuple(messages),
                        temperature=0.2,
                        response_format=None,
                        timeout_seconds=resolved.timeout_seconds,
                        tools=tool_definitions(),
                        tool_choice="auto",
                        max_tokens=self._settings.assistant_max_output_tokens,
                    )
            except LlmServiceError as error:
                latency_ms = max(0, round((time.perf_counter() - started) * 1000))
                await self._record_llm_usage(
                    user_id=user_id,
                    resolved=resolved,
                    input_tokens=error.input_tokens,
                    output_tokens=error.output_tokens,
                    cached_input_tokens=error.cached_input_tokens,
                    estimated=True,
                    latency_ms=latency_ms,
                    status="failed",
                    error_code=error.code,
                    now=now,
                )
                if state.assistant_content.strip():
                    # 已推送给用户的文本保留下来，并标注回答中断。
                    state.assistant_content = (
                        state.assistant_content + ASSISTANT_INTERRUPTED_SUFFIX
                    )[:MAX_ASSISTANT_CONTENT]
                    state.message_status = (
                        AssistantMessageStatus.INTERRUPTED.value
                    )
                    state.degraded = True
                    return
                message = (
                    MODEL_UNAVAILABLE_MESSAGE
                    if resolved.source is ModelSource.CUSTOM
                    else "模型服务暂时不可用，请稍后重试。"
                )
                draft = _result_draft(
                    tool_name="none",
                    status=ToolStatus.FAILED,
                    refusal_reason=(
                        RefusalReason.MODEL_UNAVAILABLE.value
                        if resolved.source is ModelSource.CUSTOM
                        else None
                    ),
                    message=message,
                    alternatives=_ALTERNATIVES,
                )
                state.drafts.append(draft)
                state.assistant_content = f"{message} {FALLBACK_MESSAGE}"
                state.fallback = True
                state.degraded = True
                yield _draft_event(draft)
                yield _delta_event(
                    conversation_id,
                    state.assistant_message_id,
                    state.assistant_content,
                )
                return
            latency_ms = max(0, round((time.perf_counter() - started) * 1000))
            usage = result.usage
            call_in = (
                usage.input_tokens
                if usage is not None
                else max(1, sum(len(item.content) for item in messages) // 4)
            )
            call_out = (
                usage.output_tokens
                if usage is not None
                else max(1, len(result.text) // 4)
            )
            cached_in = usage.cached_input_tokens if usage is not None else 0
            call_cost = await self._record_llm_usage(
                user_id=user_id,
                resolved=resolved,
                input_tokens=call_in,
                output_tokens=call_out,
                cached_input_tokens=cached_in,
                estimated=usage is None,
                latency_ms=latency_ms,
                status="success",
                error_code=None,
                now=now,
            )
            state.tokens_in += call_in
            state.tokens_out += call_out
            state.cost_yuan += call_cost
            tool_calls = result.tool_calls
            if not tool_calls:
                if stream_fn is not None:
                    if not state.assistant_content.strip():
                        state.assistant_content = ""
                        for event in _no_tool_fallback_events(
                            conversation_id, state
                        ):
                            yield event
                    break
                text = result.text.strip()
                if text:
                    state.assistant_content = text[:MAX_ASSISTANT_CONTENT]
                    yield _delta_event(
                        conversation_id,
                        state.assistant_message_id,
                        state.assistant_content,
                    )
                else:
                    for event in _no_tool_fallback_events(
                        conversation_id, state
                    ):
                        yield event
                break
            if len(tool_calls) != 1:
                draft = _result_draft(
                    tool_name="none",
                    status=ToolStatus.REFUSED,
                    refusal_reason=RefusalReason.INVALID_ARGS.value,
                    message="本轮只能处理一个工具调用，请拆分问题后重试。",
                    alternatives=_ALTERNATIVES,
                )
                state.drafts.append(draft)
                yield _draft_event(draft)
                message = f"{INVALID_ARGS_MESSAGE} {FALLBACK_MESSAGE}"
                state.assistant_content = message
                state.fallback = True
                yield _delta_event(
                    conversation_id, state.assistant_message_id, message
                )
                return
            tool_call = tool_calls[0]
            try:
                tool_name = ToolName(tool_call.name)
            except ValueError:
                draft = _result_draft(
                    tool_name=tool_call.name[:48] or "none",
                    status=ToolStatus.REFUSED,
                    refusal_reason=RefusalReason.UNKNOWN_TOOL.value,
                    message=UNKNOWN_TOOL_MESSAGE,
                    alternatives=_ALTERNATIVES,
                    args={},
                    error_message=UNKNOWN_TOOL_MESSAGE,
                )
                state.drafts.append(draft)
                yield _draft_event(draft)
                message = f"{UNKNOWN_TOOL_MESSAGE} {FALLBACK_MESSAGE}"
                state.assistant_content = message
                state.fallback = True
                yield _delta_event(
                    conversation_id, state.assistant_message_id, message
                )
                return
            try:
                parsed_args = parse_tool_args(tool_name, tool_call.arguments)
            except ToolArgsInvalid as error:
                if not arg_retry_used and model_calls < 4:
                    arg_retry_used = True
                    messages.append(
                        LlmMessage(
                            role="assistant", content="", tool_calls=(tool_call,)
                        )
                    )
                    messages.append(
                        LlmMessage(
                            role="tool",
                            content=error.message,
                            tool_call_id=tool_call.id,
                        )
                    )
                    continue
                draft = _result_draft(
                    tool_name=tool_name.value,
                    status=ToolStatus.REFUSED,
                    refusal_reason=RefusalReason.INVALID_ARGS.value,
                    message=INVALID_ARGS_MESSAGE,
                    alternatives=_ALTERNATIVES,
                    args={},
                    error_message=error.message,
                )
                state.drafts.append(draft)
                yield _draft_event(draft)
                message = f"{INVALID_ARGS_MESSAGE} {FALLBACK_MESSAGE}"
                state.assistant_content = message
                state.fallback = True
                yield _delta_event(
                    conversation_id, state.assistant_message_id, message
                )
                return
            definition = TOOL_DEFINITIONS[tool_name]
            if not definition.read_only:
                yield _stage_event(StageName.GENERATING)
                try:
                    preparation = await self._prepare_write_tool(
                        user_id=user_id, tool_name=tool_name, args=parsed_args
                    )
                except AssistantToolPrepareError as error:
                    draft = _result_draft(
                        tool_name=tool_name.value,
                        status=ToolStatus.FAILED,
                        refusal_reason=None,
                        message=error.message,
                        alternatives=_ALTERNATIVES,
                        args=parsed_args,
                        error_message=error.message,
                    )
                    state.drafts.append(draft)
                    yield _draft_event(draft)
                    message = f"{error.message} {FALLBACK_MESSAGE}"
                    state.assistant_content = message
                    state.fallback = True
                    yield _delta_event(
                        conversation_id, state.assistant_message_id, message
                    )
                    return
                except (CustomModelUnavailable, ModelSettingsInvalid):
                    draft = _result_draft(
                        tool_name=tool_name.value,
                        status=ToolStatus.FAILED,
                        refusal_reason=None,
                        message=MODEL_UNAVAILABLE_MESSAGE,
                        alternatives=_ALTERNATIVES,
                        args=parsed_args,
                        error_message=MODEL_UNAVAILABLE_MESSAGE,
                    )
                    state.drafts.append(draft)
                    yield _draft_event(draft)
                    message = f"{MODEL_UNAVAILABLE_MESSAGE} {FALLBACK_MESSAGE}"
                    state.assistant_content = message
                    state.fallback = True
                    state.degraded = True
                    yield _delta_event(
                        conversation_id, state.assistant_message_id, message
                    )
                    return
                confirm_card: dict[str, object] = {
                    "type": "confirm",
                    "status": "awaiting_confirm",
                    "title": preparation.title,
                    "detail": preparation.detail,
                    "estimate": preparation.estimate,
                }
                draft = ToolCallDraft(
                    id=uuid4(),
                    tool_name=tool_name.value,
                    args=parsed_args,
                    status=ToolStatus.AWAITING_CONFIRM,
                    refusal_reason=None,
                    card=confirm_card,
                    result_summary=None,
                    error_message=None,
                    latency_ms=None,
                    cost_yuan=Decimal("0"),
                )
                state.drafts.append(draft)
                yield _draft_event(draft)
                message = (
                    f"请确认是否执行“{preparation.title}”。"
                    "确认后系统才会执行，取消不会创建任务。"
                )
                state.assistant_content = message
                yield _delta_event(
                    conversation_id, state.assistant_message_id, message
                )
                return
            if read_tool_count >= 3:
                message = "本轮查询工具调用次数已达上限，请缩小问题范围后重试。"
                draft = _result_draft(
                    tool_name=tool_name.value,
                    status=ToolStatus.REFUSED,
                    refusal_reason=RefusalReason.TURN_LIMIT.value,
                    message=message,
                    alternatives=_ALTERNATIVES,
                    args=parsed_args,
                    error_message=message,
                )
                state.drafts.append(draft)
                yield _draft_event(draft)
                state.assistant_content = f"{message} {FALLBACK_MESSAGE}"
                state.fallback = True
                yield _delta_event(
                    conversation_id,
                    state.assistant_message_id,
                    state.assistant_content,
                )
                return
            read_tool_count += 1
            yield _stage_event(StageName.QUERYING)
            started = time.perf_counter()
            try:
                output = await self._execute_read_tool(
                    user_id=user_id,
                    tool_name=tool_name,
                    args=parsed_args,
                    resolved=resolved,
                    now=now,
                )
            except ToolExecutionFailure as error:
                latency_ms = max(0, round((time.perf_counter() - started) * 1000))
                card_payload: dict[str, object] = {
                    "type": "result",
                    "status": "failed",
                    "message": error.message,
                    "alternatives": _ALTERNATIVES,
                    **error.extra_card,
                }
                draft = ToolCallDraft(
                    id=uuid4(),
                    tool_name=tool_name.value,
                    args=parsed_args,
                    status=ToolStatus.FAILED,
                    refusal_reason=None,
                    card=card_payload,
                    result_summary=None,
                    error_message=error.message,
                    latency_ms=latency_ms,
                    cost_yuan=Decimal("0"),
                )
                state.drafts.append(draft)
                yield _draft_event(draft)
                state.assistant_content = f"{error.message} {FALLBACK_MESSAGE}"
                state.fallback = True
                yield _delta_event(
                    conversation_id,
                    state.assistant_message_id,
                    state.assistant_content,
                )
                return
            latency_ms = output.latency_ms or max(
                0, round((time.perf_counter() - started) * 1000)
            )
            state.tokens_in += output.tokens_in
            state.tokens_out += output.tokens_out
            state.cost_yuan += output.cost_yuan
            summary = output.summary[:500]
            draft = ToolCallDraft(
                id=uuid4(),
                tool_name=tool_name.value,
                args=parsed_args,
                status=ToolStatus.SUCCEEDED,
                refusal_reason=None,
                card=output.card,
                result_summary=summary,
                error_message=None,
                latency_ms=latency_ms,
                cost_yuan=Decimal(str(round(output.cost_yuan, 6))),
            )
            state.drafts.append(draft)
            yield _draft_event(draft)
            messages.append(
                LlmMessage(role="assistant", content="", tool_calls=(tool_call,))
            )
            messages.append(
                LlmMessage(
                    role="tool",
                    content=summary,
                    tool_call_id=tool_call.id,
                )
            )
        if not state.assistant_content:
            state.assistant_content = FALLBACK_MESSAGE
            state.fallback = True
            yield _delta_event(
                conversation_id,
                state.assistant_message_id,
                FALLBACK_MESSAGE,
            )

    async def _record_llm_usage(
        self,
        *,
        user_id: UUID,
        resolved: ResolvedLlm,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int,
        estimated: bool,
        latency_ms: int,
        status: str,
        error_code: str | None,
        now: datetime,
    ) -> float:
        cost = 0.0
        if resolved.source is ModelSource.OFFICIAL:
            cost = (
                input_tokens
                / 1_000_000
                * resolved.input_price_yuan_per_million
                + output_tokens
                / 1_000_000
                * resolved.output_price_yuan_per_million
            )
        await self._repo.record_model_usage(
            user_id=user_id,
            feature="assistant",
            model=resolved.model,
            model_source=resolved.source.value,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
            estimated=estimated,
            cost_yuan=cost,
            latency_ms=latency_ms,
            status=status,
            error_code=error_code,
            now=now,
        )
        return cost

    async def _execute_read_tool(
        self,
        *,
        user_id: UUID,
        tool_name: ToolName,
        args: dict[str, object],
        resolved: ResolvedLlm,
        now: datetime,
    ) -> ToolOutput:
        started = time.perf_counter()
        if tool_name is ToolName.SEARCH_QUESTIONS:
            output = await self._search_questions(user_id, args)
        elif tool_name is ToolName.EXPLAIN_QUESTION:
            output = await self._explain_question(user_id, args, resolved, now)
        elif tool_name is ToolName.QUERY_LEARNING_STATE:
            output = await self._query_learning_state(user_id, args, now)
        elif tool_name is ToolName.PLAN_LEARNING:
            output = await self._plan_learning(user_id, args, now)
        elif tool_name is ToolName.EXPLAIN_KNOWLEDGE_POINT:
            output = await self._explain_knowledge_point(user_id, args, resolved, now)
        elif tool_name is ToolName.LIST_PRESET_PAPERS:
            output = await self._list_preset_papers(user_id, args, now)
        elif tool_name is ToolName.SEARCH_WRONG_QUESTIONS:
            output = await self._search_wrong_questions(user_id, args)
        else:
            raise ToolExecutionFailure(UNKNOWN_TOOL_MESSAGE)
        latency_ms = max(0, round((time.perf_counter() - started) * 1000))
        if output.latency_ms == 0:
            return ToolOutput(
                card=output.card,
                summary=output.summary,
                cost_yuan=output.cost_yuan,
                tokens_in=output.tokens_in,
                tokens_out=output.tokens_out,
                latency_ms=latency_ms,
            )
        return output

    async def _embed_and_record(
        self,
        *,
        texts: list[str],
        now: datetime,
    ) -> list[tuple[float, ...]] | None:
        provider = create_embedding_provider(self._settings)
        started = time.perf_counter()
        try:
            batch = await provider.embed_texts(texts)
        except EmbeddingServiceError as error:
            latency_ms = max(0, round((time.perf_counter() - started) * 1000))
            await self._repo.record_embedding_usage(
                model=self._settings.embedding_model,
                dimension=self._settings.embedding_dimension,
                prompt_tokens=0,
                cost_yuan=0.0,
                latency_ms=latency_ms,
                success=False,
                error_code=error.code,
            )
            await provider.close()
            return None
        latency_ms = max(0, round((time.perf_counter() - started) * 1000))
        if (
            batch.model != self._settings.embedding_model
            or batch.dimension != self._settings.embedding_dimension
            or len(batch.vectors) != len(texts)
        ):
            await self._repo.record_embedding_usage(
                model=self._settings.embedding_model,
                dimension=self._settings.embedding_dimension,
                prompt_tokens=batch.prompt_tokens,
                cost_yuan=float(batch.cost_yuan),
                latency_ms=latency_ms,
                success=False,
                error_code="EMBEDDING_MODEL_MISMATCH",
            )
            await provider.close()
            return None
        vectors: list[tuple[float, ...]] = []
        try:
            for vector in batch.vectors:
                vectors.append(
                    validate_embedding_vector(
                        list(vector), self._settings.embedding_dimension
                    )
                )
        except ValueError:
            await self._repo.record_embedding_usage(
                model=self._settings.embedding_model,
                dimension=self._settings.embedding_dimension,
                prompt_tokens=batch.prompt_tokens,
                cost_yuan=float(batch.cost_yuan),
                latency_ms=latency_ms,
                success=False,
                error_code="EMBEDDING_VECTOR_INVALID",
            )
            await provider.close()
            return None
        await self._repo.record_embedding_usage(
            model=self._settings.embedding_model,
            dimension=self._settings.embedding_dimension,
            prompt_tokens=batch.prompt_tokens,
            cost_yuan=float(batch.cost_yuan),
            latency_ms=latency_ms,
            success=True,
            error_code=None,
        )
        await provider.close()
        return vectors

    async def _search_questions(
        self, user_id: UUID, args: dict[str, object]
    ) -> ToolOutput:
        parsed = validate_tool_args(SearchQuestionsArgs, args)
        now = await self._now()
        vectors = await self._embed_and_record(texts=[parsed.query], now=now)
        if vectors is None:
            raise ToolExecutionFailure("检索服务暂时不可用，请稍后重试。")
        items = await self._repo.search_questions(
            user_id=user_id,
            query_vector=vectors[0],
            embedding_model=self._settings.embedding_model,
            embedding_dimension=self._settings.embedding_dimension,
            limit=parsed.limit,
            difficulty=parsed.difficulty.value if parsed.difficulty is not None else None,
            question_type=(
                parsed.question_type.value if parsed.question_type is not None else None
            ),
        )
        card: dict[str, object] = {
            "type": "question_list",
            "items": items,
            "total": len(items),
            "empty_message": (
                "没有检索到匹配的题目，可以调整关键词或课程内容。"
                if not items
                else ""
            ),
        }
        if not items:
            summary = "题目检索结果：未找到匹配题目，请调整关键词后重试。"
        else:
            lines = [f"题目检索结果（共 {len(items)} 条，不含答案）："]
            for index, item in enumerate(items, start=1):
                lines.append(
                    f"{index}. question_id={item['question_id']}；"
                    f"{item['type_label']}；{item['difficulty_label']}；"
                    f"主考点={item['primary_knowledge_point_code']}"
                    f"（{item['primary_knowledge_point_name']}）；"
                    f"题干预览={item['stem_preview']}"
                )
            summary = "\n".join(lines)
        return ToolOutput(card=card, summary=summary[:500])

    async def _explain_question(
        self,
        user_id: UUID,
        args: dict[str, object],
        resolved: ResolvedLlm,
        now: datetime,
    ) -> ToolOutput:
        parsed = validate_tool_args(ExplainQuestionArgs, args)
        started = time.perf_counter()
        detail = await self._repo.load_question_detail(
            user_id=user_id, question_id=parsed.question_id
        )
        if detail is None:
            raise ToolExecutionFailure(QUESTION_NOT_FOUND_MESSAGE)
        answered = bool(detail.get("answered"))
        mode = "explain" if answered else "hint"
        evidence, degraded = await self._retrieve_evidence(detail, parsed.focus)
        context_hash = explain_context_hash(
            detail=detail,
            evidence=evidence,
            mode=mode,
            focus=parsed.focus,
            degraded=degraded,
        )
        cache = await self._repo.get_cache(
            question_id=parsed.question_id,
            question_version=int(str(detail.get("version", 0))),
            kind=mode,
            level=1,
            context_hash=context_hash,
        )
        tokens_in = 0
        tokens_out = 0
        cost = 0.0
        if cache is not None:
            content = str(cache["content"])
            model_name = str(cache.get("model") or resolved.model)
        else:
            messages = build_explain_messages(
                detail=detail,
                evidence=evidence,
                mode=mode,
                focus=parsed.focus,
            )
            call_started = time.perf_counter()
            try:
                result = await resolved.provider.chat(
                    feature="explain",
                    messages=messages,
                    temperature=0.2,
                    response_format=None,
                    timeout_seconds=resolved.timeout_seconds,
                )
            except LlmServiceError as error:
                latency_ms = max(0, round((time.perf_counter() - call_started) * 1000))
                await self._record_llm_usage(
                    user_id=user_id,
                    resolved=resolved,
                    input_tokens=error.input_tokens,
                    output_tokens=error.output_tokens,
                    cached_input_tokens=error.cached_input_tokens,
                    estimated=True,
                    latency_ms=latency_ms,
                    status="failed",
                    error_code=error.code,
                    now=now,
                )
                if resolved.source is ModelSource.CUSTOM:
                    raise ToolExecutionFailure(MODEL_UNAVAILABLE_MESSAGE) from None
                raise ToolExecutionFailure("模型服务暂时不可用，请稍后重试。") from None
            latency_ms = max(0, round((time.perf_counter() - call_started) * 1000))
            usage = result.usage
            tokens_in = (
                usage.input_tokens
                if usage is not None
                else max(1, sum(len(item.content) for item in messages) // 4)
            )
            tokens_out = (
                usage.output_tokens
                if usage is not None
                else max(1, len(result.text) // 4)
            )
            cost = await self._record_llm_usage(
                user_id=user_id,
                resolved=resolved,
                input_tokens=tokens_in,
                output_tokens=tokens_out,
                cached_input_tokens=(
                    usage.cached_input_tokens if usage is not None else 0
                ),
                estimated=usage is None,
                latency_ms=latency_ms,
                status="success",
                error_code=None,
                now=now,
            )
            content = result.text.strip()
            if not content:
                raise ToolExecutionFailure("讲解生成失败，请稍后重试。")
            model_name = resolved.model
            content = await self._repo.save_cache(
                question_id=parsed.question_id,
                question_version=int(str(detail.get("version", 0))),
                kind=mode,
                level=1,
                context_hash=context_hash,
                content=content,
                model=model_name,
                tokens=tokens_in + tokens_out,
                now=now,
            )
        mode_label = "完整讲解" if mode == "explain" else "方向提示"
        stem = str(detail.get("stem", ""))
        options = detail.get("options")
        option_views = [
            {"key": str(item.get("key", "")), "text": str(item.get("text", ""))}
            for item in (options if isinstance(options, list) else [])
            if isinstance(item, dict)
        ]
        card: dict[str, object] = {
            "type": "explanation",
            "question_id": str(parsed.question_id),
            "mode": mode,
            "cached": cache is not None,
            "mode_label": mode_label,
            "type_label": _TYPE_LABELS.get(
                str(detail.get("type", "")), str(detail.get("type", ""))
            ),
            "difficulty_label": _DIFFICULTY_LABELS.get(
                str(detail.get("difficulty", "")), str(detail.get("difficulty", ""))
            ),
            "stem_preview": preview_text(stem),
            "options": option_views if mode == "explain" else [],
            "evidence": [
                {
                    "document_title": str(item.get("document_title", "")),
                    "page": item.get("page"),
                    "snippet": preview_text(str(item.get("snippet", "")), 200),
                }
                for item in evidence[:3]
            ],
            "notice": (
                "该题尚未作答，仅提供方向提示，不展示答案。"
                if mode == "hint"
                else ""
            ),
            "ai_notice": "内容由 AI 生成，仅用于学习参考。",
        }
        return ToolOutput(
            card=card,
            summary=f"{mode_label}：{content}",
            cost_yuan=cost,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=max(0, round((time.perf_counter() - started) * 1000)),
        )

    async def _retrieve_evidence(
        self, detail: dict[str, object], focus: str | None
    ) -> tuple[list[dict[str, object]], bool]:
        primary_id = detail.get("primary_knowledge_point_id")
        if not isinstance(primary_id, UUID):
            return [], True
        codes = detail.get("knowledge_point_codes")
        code_text = " ".join(str(code) for code in codes) if isinstance(codes, list) else ""
        query = (
            f"{detail.get('stem', '')} {detail.get('primary_knowledge_point_name', '')} "
            f"{code_text} {focus or ''}"
        )[:1200]
        vectors = await self._embed_and_record(texts=[query], now=await self._now())
        if vectors is None:
            return [], True
        try:
            async with self._sessions() as session:
                hits = await SqlAlchemyDocumentStore(session).retrieve_chunks(
                    subject_id=cast(UUID, detail["subject_id"]),
                    chapter_id=None,
                    knowledge_point_ids=(primary_id,),
                    query_vector=vectors[0],
                    embedding_model=self._settings.embedding_model,
                    embedding_dimension=self._settings.embedding_dimension,
                    top_k=3,
                    min_similarity=0.0,
                )
        except Exception:
            return [], True
        return (
            [
                {
                    "chunk_id": str(hit.chunk_id),
                    "document_title": hit.document_title,
                    "page": hit.page,
                    "page_end": hit.page_end,
                    "snippet": hit.snippet,
                }
                for hit in hits
            ],
            False,
        )

    async def _query_learning_state(
        self, user_id: UUID, args: dict[str, object], now: datetime
    ) -> ToolOutput:
        parsed = validate_tool_args(QueryLearningStateArgs, args)
        sections = (
            list(parsed.sections)
            if parsed.sections
            else ["mastery", "wrong", "today", "statistics", "report"]
        )
        card: dict[str, object] = {
            "type": "learning_state",
            "sections": sections,
            "generated_at": now.isoformat(),
        }
        summary_lines: list[str] = []
        if "mastery" in sections:
            overview = await self._repo.mastery_overview(user_id)
            weak: list[dict[str, object]] = []
            subjects = overview.get("subjects")
            if isinstance(subjects, list):
                for subject in subjects:
                    if not isinstance(subject, dict):
                        continue
                    points = subject.get("knowledge_points")
                    if not isinstance(points, list):
                        continue
                    for point in points:
                        if not isinstance(point, dict):
                            continue
                        answered_count = int(str(point.get("answered_count", 0)))
                        if answered_count <= 0:
                            continue
                        levels = point.get("levels")
                        level_views = [
                            {
                                "bloom_level": str(level.get("bloom_level", "")),
                                "bloom_level_label": _BLOOM_LABELS.get(
                                    str(level.get("bloom_level", "")),
                                    str(level.get("bloom_level", "")),
                                ),
                                "value": round(float(str(level.get("value", 0.0))), 3),
                            }
                            for level in (levels if isinstance(levels, list) else [])
                            if isinstance(level, dict)
                        ]
                        weak.append(
                            {
                                "subject_code": str(subject.get("code", "")),
                                "subject_name": str(subject.get("name", "")),
                                "code": str(point.get("code", "")),
                                "name": str(point.get("name", "")),
                                "overall": round(float(str(point.get("overall", 0.0))), 3),
                                "answered_count": answered_count,
                                "levels": level_views,
                            }
                        )
            weak.sort(key=lambda item: float(str(item["overall"])))
            weak = weak[:5]
            card["mastery"] = weak
            if weak:
                summary_lines.append(
                    "薄弱考点："
                    + "、".join(
                        f"{item['name']}（{item['code']}，掌握度 {item['overall']}）"
                        for item in weak
                    )
                )
            else:
                summary_lines.append("薄弱考点：暂无已作答记录")
        if "wrong" in sections:
            wrongs = await self._repo.wrong_recent(user_id, limit=5)
            card["wrong"] = wrongs
            summary_lines.append(
                "最近错题："
                + (
                    "、".join(
                        f"{item['stem_preview']}（{item['error_cause_label']}）"
                        for item in wrongs
                    )
                    if wrongs
                    else "暂无"
                )
            )
        if "today" in sections:
            today = await self._repo.today_review(user_id, _beijing_today(now))
            card["today"] = today
            summary_lines.append(
                f"今日待复习：{today['due_count']} 项"
            )
        if "statistics" in sections:
            stats = await self._repo.statistics(user_id, now)
            card["statistics"] = stats
            summary_lines.append(
                f"统计：已提交练习 {stats['submitted_exercise_count']} 次，"
                f"累计作答 {stats['answered_count']} 题，"
                f"正确率 {stats['correct_rate']}，"
                f"活跃错题 {stats['active_wrong_count']} 道"
            )
        if "report" in sections:
            report = await self._repo.learning_report(
                user_id, _beijing_today(now), days=7
            )
            card["report"] = report
            summary_lines.append(
                f"近 7 天：今日已练 {report['today_answered']} 题，"
                f"连续打卡 {report['streak_days']} 天，"
                f"累计作答 {report['total_answered']} 题，"
                f"正确率 {report['overall_correct_rate']}"
            )
        return ToolOutput(card=card, summary="\n".join(summary_lines)[:500])

    async def _plan_learning(
        self, user_id: UUID, args: dict[str, object], now: datetime
    ) -> ToolOutput:
        parsed = validate_tool_args(PlanLearningArgs, args)
        subject_id: UUID | None = None
        scope = "全部课程"
        if parsed.subject_code is not None:
            subject = await self._repo.subject_by_code(parsed.subject_code)
            if subject is None:
                raise ToolExecutionFailure(SUBJECT_NOT_FOUND_MESSAGE)
            subject_id = cast(UUID, subject["id"])
            scope = str(subject.get("name") or parsed.subject_code)
        recommendations = await self._repo.recommendations(user_id, subject_id, now)
        weak_points = await self._weak_points_for_plan(user_id, subject_id)
        points = build_plan_points(recommendations, weak_points)
        due = await self._repo.today_review(user_id, _beijing_today(now))
        daily_goal = await self._repo.daily_goal(user_id)
        primary = None
        if subject_id is None:
            today_plan = TodayPlanService(
                SqlAlchemyTodayPlanStore(self._sessions), clock=self._clock
            )
            primary = await today_plan.primary_step(user_id)
        plan = build_learning_plan(
            today=_beijing_today(now),
            days=parsed.days,
            points=points,
            due_review_count=int(str(due.get("due_count", 0))),
            daily_goal=daily_goal,
            primary=primary,
        )
        card: dict[str, object] = {
            "type": "learning_plan",
            "scope": scope,
            "days": [plan_day_payload(day) for day in plan],
            "basis": {
                "due_review_count": int(str(due.get("due_count", 0))),
                "weak_point_count": len(points),
                "daily_goal": daily_goal,
            },
            "generated_at": now.isoformat(),
        }
        return ToolOutput(
            card=card,
            summary=learning_plan_summary(scope, plan)[:500],
        )

    async def _weak_points_for_plan(
        self, user_id: UUID, subject_id: UUID | None
    ) -> list[dict[str, object]]:
        overview = await self._repo.mastery_overview(user_id)
        subjects = overview.get("subjects")
        if not isinstance(subjects, list):
            return []
        result: list[dict[str, object]] = []
        for subject in subjects:
            if not isinstance(subject, dict):
                continue
            if subject_id is not None and str(subject.get("id")) != str(subject_id):
                continue
            raw_points = subject.get("knowledge_points")
            if not isinstance(raw_points, list):
                continue
            for point in raw_points:
                if not isinstance(point, dict):
                    continue
                if int(str(point.get("answered_count", 0))) <= 0:
                    continue
                result.append(
                    {
                        "code": str(point.get("code", "")),
                        "name": str(point.get("name", "")),
                        "overall": float(str(point.get("overall", 0.0))),
                    }
                )
        return result

    async def _point_overall(
        self, user_id: UUID, subject_id: UUID, kp_code: str
    ) -> float | None:
        overview = await self._repo.mastery_overview(user_id)
        subjects = overview.get("subjects")
        if not isinstance(subjects, list):
            return None
        for subject in subjects:
            if not isinstance(subject, dict):
                continue
            if str(subject.get("id")) != str(subject_id):
                continue
            raw_points = subject.get("knowledge_points")
            if not isinstance(raw_points, list):
                continue
            for point in raw_points:
                if not isinstance(point, dict):
                    continue
                if str(point.get("code")) != kp_code:
                    continue
                if int(str(point.get("answered_count", 0))) <= 0:
                    return None
                return round(float(str(point.get("overall", 0.0))), 3)
        return None

    async def _explain_knowledge_point(
        self,
        user_id: UUID,
        args: dict[str, object],
        resolved: ResolvedLlm,
        now: datetime,
    ) -> ToolOutput:
        parsed = validate_tool_args(ExplainKnowledgePointArgs, args)
        started = time.perf_counter()
        subject = await self._repo.subject_by_code(parsed.subject_code)
        if subject is None:
            raise ToolExecutionFailure(SUBJECT_NOT_FOUND_MESSAGE)
        subject_id = cast(UUID, subject["id"])
        subject_name = str(subject.get("name") or parsed.subject_code)
        point_rows = await self._repo.resolve_point_records(
            subject_id, [parsed.knowledge_point_code]
        )
        point = point_rows.get(parsed.knowledge_point_code)
        if point is None:
            raise ToolExecutionFailure(KNOWLEDGE_POINT_NOT_FOUND_MESSAGE)
        point_id = cast(UUID, point["id"])
        point_name = str(point.get("name") or parsed.knowledge_point_code)
        query = f"{subject_name} {point_name} {parsed.focus or ''}"[:1200]
        vectors = await self._embed_and_record(texts=[query], now=now)
        evidence: list[dict[str, object]] = []
        if vectors is not None:
            try:
                async with self._sessions() as session:
                    hits = await SqlAlchemyDocumentStore(session).retrieve_chunks(
                        subject_id=subject_id,
                        chapter_id=None,
                        knowledge_point_ids=(point_id,),
                        query_vector=vectors[0],
                        embedding_model=self._settings.embedding_model,
                        embedding_dimension=self._settings.embedding_dimension,
                        top_k=3,
                        min_similarity=0.0,
                    )
                evidence = [
                    {
                        "chunk_id": str(hit.chunk_id),
                        "document_title": hit.document_title,
                        "page": hit.page,
                        "page_end": hit.page_end,
                        "snippet": hit.snippet,
                    }
                    for hit in hits
                ]
            except Exception:
                evidence = []
        overall = await self._point_overall(
            user_id, subject_id, parsed.knowledge_point_code
        )
        messages = build_knowledge_point_messages(
            subject_name=subject_name,
            point_name=point_name,
            focus=parsed.focus,
            evidence=evidence,
            mastery=overall,
        )
        tokens_in = 0
        tokens_out = 0
        cost = 0.0
        call_started = time.perf_counter()
        try:
            result = await resolved.provider.chat(
                feature="explain",
                messages=messages,
                temperature=0.2,
                response_format=None,
                timeout_seconds=resolved.timeout_seconds,
            )
        except LlmServiceError as error:
            latency_ms = max(0, round((time.perf_counter() - call_started) * 1000))
            await self._record_llm_usage(
                user_id=user_id,
                resolved=resolved,
                input_tokens=error.input_tokens,
                output_tokens=error.output_tokens,
                cached_input_tokens=error.cached_input_tokens,
                estimated=True,
                latency_ms=latency_ms,
                status="failed",
                error_code=error.code,
                now=now,
            )
            if resolved.source is ModelSource.CUSTOM:
                raise ToolExecutionFailure(MODEL_UNAVAILABLE_MESSAGE) from None
            raise ToolExecutionFailure("模型服务暂时不可用，请稍后重试。") from None
        latency_ms = max(0, round((time.perf_counter() - call_started) * 1000))
        usage = result.usage
        tokens_in = (
            usage.input_tokens
            if usage is not None
            else max(1, sum(len(item.content) for item in messages) // 4)
        )
        tokens_out = (
            usage.output_tokens
            if usage is not None
            else max(1, len(result.text) // 4)
        )
        cost = await self._record_llm_usage(
            user_id=user_id,
            resolved=resolved,
            input_tokens=tokens_in,
            output_tokens=tokens_out,
            cached_input_tokens=(
                usage.cached_input_tokens if usage is not None else 0
            ),
            estimated=usage is None,
            latency_ms=latency_ms,
            status="success",
            error_code=None,
            now=now,
        )
        content = result.text.strip()
        if not content:
            raise ToolExecutionFailure("讲解生成失败，请稍后重试。")
        card: dict[str, object] = {
            "type": "explanation",
            "mode": "explain",
            "mode_label": "考点讲解",
            "stem_preview": f"{subject_name} · {point_name}",
            "notice": "知识点梳理，仅供学习参考",
            "ai_notice": "内容由 AI 生成，仅用于学习参考。",
            "evidence": [
                {
                    "document_title": str(item.get("document_title", "")),
                    "page": item.get("page"),
                    "snippet": preview_text(str(item.get("snippet", "")), 200),
                }
                for item in evidence[:3]
            ],
            "mastery": overall,
        }
        return ToolOutput(
            card=card,
            summary=content[:500],
            cost_yuan=cost,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=max(0, round((time.perf_counter() - started) * 1000)),
        )

    async def _list_preset_papers(
        self, user_id: UUID, args: dict[str, object], now: datetime
    ) -> ToolOutput:
        parsed = validate_tool_args(ListPresetPapersArgs, args)
        subject_id: UUID | None = None
        if parsed.subject_code is not None:
            subject = await self._repo.subject_by_code(parsed.subject_code)
            if subject is None:
                raise ToolExecutionFailure(SUBJECT_NOT_FOUND_MESSAGE)
            subject_id = cast(UUID, subject["id"])
        items = await self._repo.list_published_presets(
            user_id, subject_id, parsed.limit, now
        )
        card: dict[str, object] = {
            "type": "preset_paper_list",
            "items": items,
            "preset_papers": items,
            "total": len(items),
            "empty_message": "" if items else PRESET_PAPER_EMPTY_MESSAGE,
        }
        if not items:
            summary = f"预置练习册：{PRESET_PAPER_EMPTY_MESSAGE}"
        else:
            lines = [f"预置练习册（共 {len(items)} 套）："]
            for index, item in enumerate(items, start=1):
                rate = item.get("latest_correct_rate")
                progress = (
                    f"已完成，最近正确率 {round(float(str(rate)) * 100)}%"
                    if item.get("completed") and rate is not None
                    else ("已完成" if item.get("completed") else "未完成")
                )
                lines.append(
                    f"{index}. {item.get('title', '')}（{item.get('subject_name', '')}，"
                    f"{item.get('target_count', 0)} 题，{item.get('difficulty_label', '')}，"
                    f"{progress}，练习 {item.get('attempt_count', 0)} 次）"
                )
            summary = "\n".join(lines)
        return ToolOutput(card=card, summary=summary[:500])

    async def _search_wrong_questions(
        self, user_id: UUID, args: dict[str, object]
    ) -> ToolOutput:
        parsed = validate_tool_args(SearchWrongQuestionsArgs, args)
        subject_id: UUID | None = None
        if parsed.subject_code is not None:
            subject = await self._repo.subject_by_code(parsed.subject_code)
            if subject is None:
                raise ToolExecutionFailure(SUBJECT_NOT_FOUND_MESSAGE)
            subject_id = cast(UUID, subject["id"])
        items = await self._repo.search_wrong_questions(
            user_id,
            subject_id=subject_id,
            knowledge_point_code=parsed.knowledge_point_code,
            error_cause=(
                parsed.error_cause.value if parsed.error_cause is not None else None
            ),
            status=parsed.status,
            query=parsed.query,
            limit=parsed.limit,
        )
        empty_message = (
            "没有符合条件的错题，可以放宽课程、考点或错因条件。" if not items else ""
        )
        card: dict[str, object] = {
            "type": "wrong_list",
            "items": items,
            "wrong_items": items,
            "total": len(items),
            "empty_message": empty_message,
        }
        if not items:
            summary = f"错题查询结果：{empty_message}"
        else:
            lines = [f"错题查询结果（共 {len(items)} 条，不含标准答案）："]
            for index, item in enumerate(items, start=1):
                lines.append(
                    f"{index}. wrong_id={item['wrong_id']}；"
                    f"question_id={item['question_id']}；{item['type_label']}；"
                    f"错因={item['error_cause_label']}；错 {item['wrong_count']} 次；"
                    f"题干={item['stem_preview']}"
                )
            summary = "\n".join(lines)
        return ToolOutput(card=card, summary=summary[:500])

    # ------------------------------------------------------------------
    # 写操作工具：准备、确认与执行
    # ------------------------------------------------------------------

    async def _generation_model_choice(self, user_id: UUID) -> tuple[str, str, str]:
        async with self._sessions() as session:
            service = ModelSettingsService(
                settings=self._settings,
                store=SqlAlchemyUserModelStore(session),
                clock=self._clock,
            )
            view = await service.get_assignment_view(user_id, ModelScope.GENERATION)
        if view.effective is ModelSource.CUSTOM:
            return (
                ModelSource.CUSTOM.value,
                view.effective_model,
                f"自定义模型 {view.effective_model}",
            )
        label = f"平台默认模型 {view.effective_model}"
        return ModelSource.OFFICIAL.value, view.effective_model, label

    async def _resolve_subject(self, subject_code: str) -> dict[str, object]:
        subject = await self._repo.subject_by_code(subject_code)
        if subject is None:
            raise AssistantToolPrepareError(SUBJECT_NOT_FOUND_MESSAGE)
        return subject

    async def _resolve_point_codes(
        self,
        subject_id: UUID,
        codes: Sequence[str],
        *,
        fallback_empty: str = "所选考点不存在、已停用或不属于该课程。",
    ) -> list[dict[str, object]]:
        resolved = await self._repo.resolve_point_records(subject_id, codes)
        if len(resolved) != len(set(codes)):
            raise AssistantToolPrepareError(fallback_empty)
        points: list[dict[str, object]] = []
        for code in codes:
            points.append(resolved[code])
        return points

    async def _exercise_plan(
        self, user_id: UUID, args: dict[str, object]
    ) -> tuple[
        dict[str, object],
        list[dict[str, object]],
        dict[str, int],
        Difficulty | None,
        list[BloomLevel],
    ]:
        parsed = validate_tool_args(GenerateExerciseArgs, args)
        subject = await self._resolve_subject(parsed.subject_code)
        subject_id = cast(UUID, subject["id"])
        if parsed.knowledge_point_codes:
            points = await self._resolve_point_codes(
                subject_id, parsed.knowledge_point_codes
            )
        else:
            point_codes = await self._repo.weak_point_codes(user_id, subject_id, 3)
            if not point_codes:
                all_points = await self._repo.slug_point_records(subject_id)
                if not all_points:
                    raise AssistantToolPrepareError("该课程暂无可用启用考点。")
                point_codes = [str(all_points[0]["code"])]
            points = await self._resolve_point_codes(subject_id, point_codes)
        counts = exercise_question_counts(parsed.question_types, parsed.total_count)
        difficulty = (
            None if parsed.difficulty == "auto" else Difficulty(parsed.difficulty)
        )
        return subject, points, counts, difficulty, list(parsed.bloom_levels)

    async def _workbook_plan(
        self, user_id: UUID, args: dict[str, object]
    ) -> tuple[dict[str, object], PaperRequest, tuple[str, ...], PaperPreviewView]:
        parsed = validate_tool_args(BuildWorkbookArgs, args)
        subject = await self._resolve_subject(parsed.subject_code)
        subject_id = cast(UUID, subject["id"])
        chapter_ids: list[UUID] = []
        if parsed.chapter_codes:
            chapters = await self._repo.resolve_chapter_records(
                subject_id, parsed.chapter_codes
            )
            if len(chapters) != len(set(parsed.chapter_codes)):
                raise AssistantToolPrepareError(SCOPE_INVALID_MESSAGE)
            chapter_ids = [cast(UUID, chapters[code]["id"]) for code in parsed.chapter_codes]
        knowledge_point_ids: list[UUID] = []
        if parsed.knowledge_point_codes:
            points = await self._resolve_point_codes(
                subject_id, parsed.knowledge_point_codes, fallback_empty=SCOPE_INVALID_MESSAGE
            )
            knowledge_point_ids = [cast(UUID, point["id"]) for point in points]
        command = PaperRequest(
            subject_id=subject_id,
            strategy=parsed.strategy,
            total_count=parsed.total_count,
            chapter_ids=tuple(chapter_ids),
            knowledge_point_ids=tuple(knowledge_point_ids),
        )
        formats = normalize_formats(
            list(parsed.formats) if parsed.formats else None
        )
        try:
            async with self._sessions() as session:
                service = WorkbookService(
                    store=SqlAlchemyWorkbookStore(session), clock=self._clock
                )
                preview = await service.preview(user_id=user_id, command=command)
        except (SubjectNotFound, PaperScopeInvalid):
            raise AssistantToolPrepareError(SCOPE_INVALID_MESSAGE) from None
        if not preview.items:
            raise AssistantToolPrepareError(
                "当前范围内没有可用的组卷题目，请前往自动组卷页调整范围后重试。"
            )
        return subject, command, tuple(fmt.value for fmt in formats), preview

    async def _prepare_write_tool(
        self, *, user_id: UUID, tool_name: ToolName, args: dict[str, object]
    ) -> WritePreparation:
        model_source, model_name, model_label = await self._generation_model_choice(user_id)
        if tool_name is ToolName.GENERATE_EXERCISE:
            exercise_args = validate_tool_args(GenerateExerciseArgs, args)
            subject, points, counts, difficulty, bloom_levels = await self._exercise_plan(
                user_id, args
            )
            point_text = "、".join(f"{point['name']}（{point['code']}）" for point in points)
            type_text = "、".join(
                f"{_TYPE_LABELS.get(key, key)} {value} 题" for key, value in counts.items()
            )
            detail = [
                f"课程：{subject['name']}",
                f"考点：{point_text}",
                f"题型配比：{type_text}",
                f"题量：{exercise_args.total_count} 题",
                f"难度：{'自动' if difficulty is None else _DIFFICULTY_LABELS[difficulty.value]}",
                "认知层次："
                + (
                    "、".join(_BLOOM_LABELS[level.value] for level in bloom_levels)
                    if bloom_levels
                    else "由系统按考点默认层次决定"
                ),
                f"当前生效模型：{model_label}",
            ]
            return WritePreparation(
                title=f"生成 {exercise_args.total_count} 道练习题",
                detail=detail,
                estimate={
                    "duration": "约 10—30 秒",
                    "model_source": model_source,
                    "model": model_name,
                    "model_label": model_label,
                },
            )
        if tool_name is ToolName.BUILD_WORKBOOK:
            book_args = validate_tool_args(BuildWorkbookArgs, args)
            subject, command, formats, preview = await self._workbook_plan(user_id, args)
            scope_parts: list[str] = []
            if book_args.chapter_codes:
                scope_parts.append("章节：" + "、".join(book_args.chapter_codes))
            if book_args.knowledge_point_codes:
                scope_parts.append(
                    "考点：" + "、".join(book_args.knowledge_point_codes)
                )
            scope_text = "；".join(scope_parts) if scope_parts else "全课程启用内容"
            available = len(preview.items)
            shortfall = max(0, command.total_count - available)
            format_text = " + ".join(_FORMAT_LABELS[value] for value in formats)
            detail = [
                f"课程：{subject['name']}",
                f"组卷范围：{scope_text}",
                f"组卷策略：{_STRATEGY_LABELS[command.strategy.value]}",
                f"目标题量：{command.total_count} 题",
                f"预计可组题量：{available} 题"
                + (f"（缺口 {shortfall} 题）" if shortfall else ""),
                f"导出格式：{format_text}",
                "导出说明：组卷与导出不调用模型，确认后创建异步导出任务。",
            ]
            return WritePreparation(
                title="组卷并导出练习册",
                detail=detail,
                estimate={
                    "duration": "约 10—30 秒",
                    "model_source": "none",
                    "model": "",
                    "model_label": "组卷与导出不调用模型",
                },
            )
        if tool_name is ToolName.GENERATE_VARIANTS:
            variant_args = validate_tool_args(GenerateVariantsArgs, args)
            preview_info = await self._variant_preview(user_id, variant_args)
            detail = [
                f"原题：{preview_info['stem_preview']}（{preview_info['type_label']}）",
                f"错因：{preview_info['cause_label']}",
                f"题量：{preview_info['count']} 题",
                f"变式策略：{preview_info['strategy_label']}",
                f"当前生效模型：{model_label}",
            ]
            return WritePreparation(
                title="生成错因变式题",
                detail=detail,
                estimate={
                    "duration": "约 10—30 秒",
                    "model_source": model_source,
                    "model": model_name,
                    "model_label": model_label,
                },
            )
        raise AssistantToolPrepareError(UNKNOWN_TOOL_MESSAGE)

    async def _variant_preview(
        self, user_id: UUID, parsed: GenerateVariantsArgs
    ) -> dict[str, object]:
        info = await self._repo.wrong_preview(
            user_id=user_id, wrong_id=parsed.wrong_id
        )
        if info is None:
            raise AssistantToolPrepareError(WRONG_NOT_FOUND_MESSAGE)
        if not info.get("question_available"):
            raise AssistantToolPrepareError("原题已不可用，无法生成变式题。")
        question_type_raw = str(info.get("question_type", ""))
        snapshot_type_raw = str(info.get("snapshot_type", ""))
        try:
            question_type = QuestionType(question_type_raw)
            snapshot_type = QuestionType(snapshot_type_raw)
        except ValueError:
            raise AssistantToolPrepareError("当前不支持该题型的变式生成。") from None
        if question_type is not snapshot_type or not is_variant_type_supported(question_type):
            raise AssistantToolPrepareError("当前不支持该题型的变式生成。")
        cause_raw = (
            parsed.error_cause.value if parsed.error_cause is not None else info.get("error_cause")
        )
        if not cause_raw:
            raise AssistantToolPrepareError("请先到错题本选择错因后再生成变式题。")
        try:
            cause = VariantCause(str(cause_raw))
            difficulty = Difficulty(str(info.get("difficulty", "")))
        except ValueError:
            raise AssistantToolPrepareError("错题快照信息无效，暂无法生成变式题。") from None
        try:
            plan = build_variant_plan(cause, count=parsed.count, difficulty=difficulty)
        except ValueError as error:
            raise AssistantToolPrepareError(str(error)) from None
        return {
            "stem_preview": preview_text(str(info.get("stem", ""))),
            "type_label": _TYPE_LABELS.get(question_type.value, question_type.value),
            "cause": cause,
            "cause_label": _CAUSE_LABELS[cause.value],
            "count": plan.effective_count,
            "strategy_label": {
                "context_change": "情境迁移",
                "structure_harden": "结构强化",
                "data_replace": "数据替换",
                "scaffold": "支架降阶",
            }.get(plan.strategy.value, plan.strategy.value),
        }

    # ------------------------------------------------------------------
    # 确认与写操作执行
    # ------------------------------------------------------------------

    async def confirm_tool_call(
        self, *, user_id: UUID, tool_call_id: UUID, confirm: bool
    ) -> dict[str, object]:
        lock_value = _lock_key(f"assistant.tool_call:{tool_call_id}")
        async with self._sessions() as lock_session:
            acquired = await lock_session.scalar(
                text("SELECT pg_try_advisory_lock(:lock_key)"),
                {"lock_key": lock_value},
            )
            if not acquired:
                raise AssistantToolCallBusy()
            try:
                current = await self._repo.get_tool_call(
                    user_id=user_id, tool_call_id=tool_call_id
                )
                if current is None:
                    raise AssistantToolCallNotFound()
                now = await self._now()
                status = str(current["status"])
                if not confirm:
                    if status == ToolStatus.AWAITING_CONFIRM.value:
                        updated = await self._repo.update_tool_call(
                            user_id=user_id,
                            tool_call_id=tool_call_id,
                            status=ToolStatus.REJECTED.value,
                            card={
                                "type": "result",
                                "status": "rejected",
                                "message": "已取消本次操作",
                            },
                            result_summary=None,
                            error_message=None,
                            latency_ms=None,
                            cost_yuan=Decimal("0"),
                            confirmed_at=now,
                            now=now,
                        )
                        if updated is None:
                            raise AssistantToolCallNotFound()
                        return updated
                    if status == ToolStatus.REJECTED.value:
                        return current
                    raise AssistantToolCallStateInvalid()
                if status in {
                    ToolStatus.SUCCEEDED.value,
                    ToolStatus.FAILED.value,
                    ToolStatus.REFUSED.value,
                }:
                    return current
                if status != ToolStatus.AWAITING_CONFIRM.value:
                    raise AssistantToolCallStateInvalid()
                try:
                    tool_name = ToolName(str(current["tool_name"]))
                    raw_args = current["args"]
                    if not isinstance(raw_args, dict):
                        raise AssistantToolCallPrepareFailed("工具参数无效")
                    parsed_args = validate_tool_args(
                        TOOL_DEFINITIONS[tool_name].args_model, raw_args
                    ).model_dump(mode="json")
                except (ToolArgsInvalid, ValueError, AssistantToolCallPrepareFailed):
                    result = WriteExecutionResult(
                        status=ToolStatus.FAILED.value,
                        card={
                            "type": "result",
                            "status": "failed",
                            "message": "工具参数已失效，请重新发起请求。",
                            "alternatives": _ALTERNATIVES,
                        },
                        result_summary="",
                        error_message="工具参数已失效",
                        latency_ms=0,
                    )
                else:
                    result = await self._execute_write_tool(
                        user_id=user_id,
                        tool_call_id=tool_call_id,
                        tool_name=tool_name,
                        args=parsed_args,
                        now=now,
                    )
                updated = await self._repo.update_tool_call(
                    user_id=user_id,
                    tool_call_id=tool_call_id,
                    status=result.status,
                    card=result.card,
                    result_summary=result.result_summary,
                    error_message=result.error_message,
                    latency_ms=result.latency_ms,
                    cost_yuan=Decimal("0"),
                    confirmed_at=now,
                    now=now,
                )
                if updated is None:
                    raise AssistantToolCallNotFound()
                return updated
            finally:
                await lock_session.execute(
                    text("SELECT pg_advisory_unlock(:lock_key)"),
                    {"lock_key": lock_value},
                )
                await lock_session.rollback()

    async def _execute_write_tool(
        self,
        *,
        user_id: UUID,
        tool_call_id: UUID,
        tool_name: ToolName,
        args: dict[str, object],
        now: datetime,
    ) -> WriteExecutionResult:
        started = time.perf_counter()
        try:
            if tool_name is ToolName.GENERATE_EXERCISE:
                card, summary = await self._execute_generate_exercise(
                    user_id=user_id, tool_call_id=tool_call_id, args=args
                )
            elif tool_name is ToolName.BUILD_WORKBOOK:
                card, summary = await self._execute_build_workbook(
                    user_id=user_id, tool_call_id=tool_call_id, args=args
                )
            elif tool_name is ToolName.GENERATE_VARIANTS:
                card, summary = await self._execute_generate_variants(
                    user_id=user_id, tool_call_id=tool_call_id, args=args
                )
            else:
                raise ToolExecutionFailure(UNKNOWN_TOOL_MESSAGE)
            latency_ms = max(0, round((time.perf_counter() - started) * 1000))
            return WriteExecutionResult(
                status=ToolStatus.SUCCEEDED.value,
                card=card,
                result_summary=summary[:500],
                error_message=None,
                latency_ms=latency_ms,
            )
        except ToolExecutionFailure as error:
            latency_ms = max(0, round((time.perf_counter() - started) * 1000))
            card_payload: dict[str, object] = {
                "type": "result",
                "status": "failed",
                "message": error.message,
                "alternatives": _ALTERNATIVES,
                **error.extra_card,
            }
            return WriteExecutionResult(
                status=ToolStatus.FAILED.value,
                card=card_payload,
                result_summary="",
                error_message=error.message,
                latency_ms=latency_ms,
            )
        except AssistantToolPrepareError as error:
            latency_ms = max(0, round((time.perf_counter() - started) * 1000))
            card_payload = {
                "type": "result",
                "status": "failed",
                "message": error.message,
                "alternatives": _ALTERNATIVES,
            }
            return WriteExecutionResult(
                status=ToolStatus.FAILED.value,
                card=card_payload,
                result_summary="",
                error_message=error.message,
                latency_ms=latency_ms,
            )
        except IdempotencyKeyConflict:
            latency_ms = max(0, round((time.perf_counter() - started) * 1000))
            message = "请求参数已发生变化，请重新发起操作。"
            card_payload = {
                "type": "result",
                "status": "failed",
                "message": message,
                "alternatives": _ALTERNATIVES,
            }
            return WriteExecutionResult(
                status=ToolStatus.FAILED.value,
                card=card_payload,
                result_summary="",
                error_message=message,
                latency_ms=latency_ms,
            )
        except Exception as error:
            logger.error(
                "assistant_tool_failed tool=%s error_type=%s",
                tool_name.value,
                type(error).__name__,
            )
            latency_ms = max(0, round((time.perf_counter() - started) * 1000))
            message = "操作执行失败，请稍后重试。"
            return WriteExecutionResult(
                status=ToolStatus.FAILED.value,
                card={
                    "type": "result",
                    "status": "failed",
                    "message": message,
                    "alternatives": _ALTERNATIVES,
                },
                result_summary="",
                error_message=message,
                latency_ms=latency_ms,
            )

    async def _execute_generate_exercise(
        self, *, user_id: UUID, tool_call_id: UUID, args: dict[str, object]
    ) -> tuple[dict[str, object], str]:
        subject, points, counts, difficulty, bloom_levels = await self._exercise_plan(
            user_id, args
        )
        parsed = validate_tool_args(GenerateExerciseArgs, args)
        command = CreateGenerationTaskCommand(
            subject_id=cast(UUID, subject["id"]),
            knowledge_point_ids=tuple(cast(UUID, point["id"]) for point in points),
            question_counts=counts,
            difficulty=difficulty,
            bloom_levels=tuple(bloom_levels),
            model=self._settings.llm_model,
        )
        try:
            async with self._sessions() as session:
                service = GenerationTaskService(
                    store=SqlAlchemyGenerationTaskStore(session),
                    model=self._settings.llm_model,
                    global_limit=self._settings.llm_global_task_concurrency,
                )
                created: GenerationTaskCreated = await service.create(
                    user_id=user_id,
                    idempotency_key=f"assistant-g-{tool_call_id.hex}",
                    command=command,
                )
        except GenerationActiveScopeExists:
            raise ToolExecutionFailure(
                "当前范围已有进行中的练习或生成任务，请先完成后再试。"
            ) from None
        except (GenerationScopeInvalid, GenerationTypeNotSupported, GenerationCountNotSupported):
            raise ToolExecutionFailure(
                "生成参数不符合当前约束，请调整考点、题型或题量后重试。"
            ) from None
        model_source, model_name, _ = await self._generation_model_choice(user_id)
        card: dict[str, object] = {
            "type": "generation_task",
            "status": "succeeded",
            "task_id": str(created.task_id),
            "exercise_id": str(created.exercise_id),
            "task_status": created.status.value,
            "item_count": parsed.total_count,
            "model_source": model_source,
            "model": model_name,
            "progress_url": f"/generate?task={created.task_id}",
            "exercise_url": f"/exercises/{created.exercise_id}",
        }
        summary = (
            f"已创建生成任务：共 {parsed.total_count} 题，状态 {created.status.value}，"
            f"任务编号 {created.task_id}。"
        )
        return card, summary

    async def _execute_build_workbook(
        self, *, user_id: UUID, tool_call_id: UUID, args: dict[str, object]
    ) -> tuple[dict[str, object], str]:
        _, command, formats, preview = await self._workbook_plan(user_id, args)
        question_ids = tuple(item.question_id for item in preview.items)
        created: WorkbookCreatedView
        try:
            async with self._sessions() as session:
                workbook_service = WorkbookService(
                    store=SqlAlchemyWorkbookStore(session), clock=self._clock
                )
                created = await workbook_service.create(
                    user_id=user_id,
                    idempotency_key=f"assistant-w-{tool_call_id.hex}",
                    command=command,
                    question_ids=question_ids,
                )
        except GenerationActiveScopeExists:
            raise ToolExecutionFailure(
                "当前范围已有进行中的练习，请先完成后再试。"
            ) from None
        except PaperSelectionInvalid:
            raise ToolExecutionFailure(
                "所选题目或组卷范围已发生变化，请重新发起组卷。"
            ) from None
        exercise_url = f"/exercises/{created.exercise_id}"
        try:
            async with self._sessions() as session:
                export_service = WorkbookExportService(
                    store=SqlAlchemyWorkbookExportStore(session),
                    preset_store=SqlAlchemyPresetPaperStore(session),
                    storage=LocalDocumentStorage(self._settings.storage_root),
                    clock=self._clock,
                )
                exported = await export_service.create(
                    user_id=user_id,
                    source=ExportSource.EXERCISE,
                    source_id=created.exercise_id,
                    formats=formats,
                    idempotency_key=f"assistant-e-{tool_call_id.hex}",
                )
        except ExportActiveExists:
            message = "练习已组好，但导出任务创建失败：已有进行中的导出任务，请稍后重试。"
            raise ToolExecutionFailure(
                message,
                extra_card={
                    "exercise_id": str(created.exercise_id),
                    "exercise_url": exercise_url,
                },
            ) from None
        except Exception as error:
            from app.application.export_ports import WorkbookSourceInvalid

            if isinstance(error, WorkbookSourceInvalid):
                message = f"练习已组好，但导出任务创建失败：{error.message}"
                raise ToolExecutionFailure(
                    message,
                    extra_card={
                        "exercise_id": str(created.exercise_id),
                        "exercise_url": exercise_url,
                    },
                ) from None
            raise
        available = len(preview.items)
        shortfall = max(0, command.total_count - available)
        card: dict[str, object] = {
            "type": "workbook_export",
            "status": "succeeded",
            "exercise_id": str(created.exercise_id),
            "workbook_id": str(exported.workbook_id),
            "task_id": str(exported.task_id),
            "item_count": available,
            "target_count": command.total_count,
            "shortfall": shortfall,
            "formats": list(formats),
            "exercise_url": exercise_url,
            "export_url": "/workbooks",
        }
        summary = (
            f"已组卷并创建导出任务：实际 {available} 题，目标 {command.total_count} 题；"
            f"练习编号 {created.exercise_id}，导出记录 {exported.workbook_id}。"
        )
        return card, summary

    async def _execute_generate_variants(
        self, *, user_id: UUID, tool_call_id: UUID, args: dict[str, object]
    ) -> tuple[dict[str, object], str]:
        parsed = validate_tool_args(GenerateVariantsArgs, args)
        info = await self._variant_preview(user_id, parsed)
        try:
            async with self._sessions() as session:
                service = VariantTaskService(
                    store=SqlAlchemyGenerationTaskStore(session),
                    model=self._settings.llm_model,
                    global_limit=self._settings.llm_global_task_concurrency,
                )
                created = await service.create(
                    user_id=user_id,
                    idempotency_key=f"assistant-v-{tool_call_id.hex}",
                    command=CreateVariantTaskCommand(
                        wrong_id=parsed.wrong_id,
                        error_cause=parsed.error_cause,
                        count=parsed.count,
                    ),
                )
        except VariantCauseRequired:
            raise ToolExecutionFailure(
                "请先到错题本选择错因后再生成变式题。"
            ) from None
        except (VariantSourceUnavailable, VariantSourceTypeUnsupported) as error:
            raise ToolExecutionFailure(error.message) from None
        except GenerationActiveScopeExists:
            raise ToolExecutionFailure(
                "当前范围已有进行中的练习，请先完成后再试。"
            ) from None
        except GenerationScopeInvalid:
            raise ToolExecutionFailure(
                "变式任务参数不符合当前约束，请调整后重试。"
            ) from None
        card: dict[str, object] = {
            "type": "variant_task",
            "status": "succeeded",
            "task_id": str(created.task_id),
            "exercise_id": str(created.exercise_id),
            "task_status": created.status.value,
            "error_cause": info["cause"].value if isinstance(info["cause"], VariantCause) else None,
            "error_cause_label": info["cause_label"],
            "count": info["count"],
            "progress_url": f"/generate?task={created.task_id}",
            "exercise_url": f"/exercises/{created.exercise_id}",
        }
        summary = (
            f"已创建错因变式任务：共 {info['count']} 题，任务编号 {created.task_id}。"
        )
        return card, summary

    async def _prompt_inputs(self, user_id: UUID) -> dict[str, object]:
        catalog = await self._repo.catalog()
        overview = await self._repo.mastery_overview(user_id)
        weak_points: list[dict[str, object]] = []
        subjects = overview.get("subjects")
        if isinstance(subjects, list):
            for subject in subjects:
                if not isinstance(subject, dict):
                    continue
                points = subject.get("knowledge_points")
                if not isinstance(points, list):
                    continue
                for point in points:
                    if not isinstance(point, dict):
                        continue
                    if int(str(point.get("answered_count", 0))) > 0:
                        weak_points.append(
                            {
                                "name": str(point.get("name", "")),
                                "code": str(point.get("code", "")),
                                "overall": float(str(point.get("overall", 0.0))),
                            }
                        )
        weak_points.sort(key=lambda item: float(str(item["overall"])))
        recent_wrongs = await self._repo.wrong_recent(user_id, limit=3)
        return {
            "catalog": catalog,
            "weak_points": weak_points[:5],
            "recent_wrongs": recent_wrongs,
        }


class AssistantToolCallPrepareFailed(Exception):
    pass


def _result_draft(
    *,
    tool_name: str,
    status: ToolStatus,
    refusal_reason: str | None,
    message: str,
    alternatives: list[dict[str, str]],
    args: dict[str, object] | None = None,
    error_message: str | None = None,
) -> ToolCallDraft:
    return ToolCallDraft(
        id=uuid4(),
        tool_name=tool_name,
        args=args or {},
        status=status,
        refusal_reason=refusal_reason,
        card={
            "type": "result",
            "status": status.value,
            "message": message,
            "alternatives": alternatives,
        },
        result_summary=None,
        error_message=error_message or message,
        latency_ms=0,
        cost_yuan=Decimal("0"),
    )


def _refusal_message(reason: RefusalReason) -> str:
    if reason is RefusalReason.CONFIRM_BYPASS:
        return "写操作必须先经过确认卡片，不能绕过确认直接执行。"
    if reason is RefusalReason.OTHER_USER_DATA:
        return "我只能访问你本人的学习数据，无法查询或查看他人的信息。"
    return FALLBACK_MESSAGE
