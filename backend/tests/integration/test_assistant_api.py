"""AI 学习助手 HTTP 接口、SSE 事件与工具确认的集成测试。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pymupdf
import pytest
from sqlalchemy import func, select

from app.application import assistant_service as assistant_service_module
from app.application.export_ports import WorkbookSourceInvalid
from app.application.knowledge_base_ports import MediaType
from app.application.llm_ports import LlmServiceError
from app.core.config import Settings
from app.core.security import PasswordHasher
from app.domain.assistant import (
    MAX_ATTACHMENT_PAGES,
    MAX_ATTACHMENT_PARSED_CHARS,
    PROTECTION_MESSAGE,
)
from app.infrastructure.assistant_models import (
    AiResponseCacheRecord,
    AssistantConversationRecord,
    AssistantMessageRecord,
)
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.db import UserRecord
from app.infrastructure.deterministic_embeddings import DeterministicEmbeddingProvider
from app.infrastructure.deterministic_llm import DeterministicLlmProvider
from app.infrastructure.generation_models import (
    GenerationTaskRecord,
    ModelUsageRecord,
)
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.workbook_export_models import WorkbookRecord
from app.infrastructure.workbook_export_store import SqlAlchemyWorkbookExportStore
from app.infrastructure.wrong_review_models import WrongQuestionRecord
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "assistant integration password"
ENCRYPTION_KEY = "assistant-integration-encryption-key-32b"
MAX_TURNS = 3
DAILY_LIMIT = 4


def migrate(test_database_url: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = test_database_url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@dataclass(frozen=True)
class AssistantScope:
    student: UUID
    other: UUID
    subject: UUID
    chapter: UUID
    kp_for: UUID
    kp_while: UUID
    questions: tuple[UUID, ...]
    wrong_id: UUID


@dataclass(frozen=True)
class AssistantHarness:
    client: httpx.AsyncClient
    app: object
    settings: Settings
    scope: AssistantScope
    student_auth: dict[str, str]
    other_auth: dict[str, str]
    password_hash: str

    @property
    def sessions(self):
        return self.app.state.session_factory


def _options() -> list[dict[str, str]]:
    return [
        {"key": "A", "text": "选项 A"},
        {"key": "B", "text": "选项 B"},
        {"key": "C", "text": "选项 C"},
        {"key": "D", "text": "选项 D"},
    ]


def _snapshot(index: int) -> dict[str, object]:
    return {
        "type": "single_choice",
        "stem": f"关于循环结构的第 {index} 题",
        "options": _options(),
        "answer": {"correct_keys": ["A"]},
        "analysis": f"第 {index} 题解析内容",
        "difficulty": "basic",
        "bloom_level": "understand",
        "knowledge_point_codes": ["loops.for"],
        "primary_knowledge_point_code": "loops.for",
        "error_cause_hint": "概念理解",
        "self_assessed_difficulty": "basic",
    }


async def _sign_in(client: httpx.AsyncClient, login: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
async def assistant_api(
    empty_test_database: None,
    test_database_url: str,
    tmp_path: Path,
) -> AsyncIterator[AssistantHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={
            "database_url": test_database_url,
            "storage_root": tmp_path / "storage",
            "llm_provider": "deterministic_fake",
            "embedding_provider": "deterministic_fake",
            "model_settings_encryption_key": None,
            "jwt_secret": ENCRYPTION_KEY,
            "assistant_max_turns": MAX_TURNS,
            "assistant_daily_session_limit": DAILY_LIMIT,
        }
    )
    app = create_app(settings)
    student = uuid4()
    other = uuid4()
    subject = uuid4()
    chapter = uuid4()
    kp_for = uuid4()
    kp_while = uuid4()
    question_ids = tuple(uuid4() for _ in range(8))
    now = datetime.now(UTC)
    password_hash = PasswordHasher().hash(PASSWORD)
    embedder = DeterministicEmbeddingProvider(settings)
    vectors = (await embedder.embed_texts([f"循环结构 题目 {index}" for index in range(8)])).vectors
    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=student,
                    login="assistant-student@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                UserRecord(
                    id=other,
                    login="assistant-other@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
            ]
        )
        await session.flush()
        session.add(
            SubjectRecord(
                id=subject,
                code="python",
                name="Python 程序设计",
                description=None,
                sort_order=0,
                is_active=True,
            )
        )
        await session.flush()
        session.add(
            ChapterRecord(
                id=chapter,
                subject_id=subject,
                code="loops",
                name="循环结构",
                description=None,
                sort_order=0,
                is_active=True,
            )
        )
        await session.flush()
        session.add_all(
            [
                KnowledgePointRecord(
                    id=kp_for,
                    subject_id=subject,
                    chapter_id=chapter,
                    code="loops.for",
                    name="for 循环",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand", "apply"],
                    sort_order=0,
                    is_active=True,
                ),
                KnowledgePointRecord(
                    id=kp_while,
                    subject_id=subject,
                    chapter_id=chapter,
                    code="loops.while",
                    name="while 循环",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand", "apply"],
                    sort_order=1,
                    is_active=True,
                ),
            ]
        )
        await session.flush()
        for index, question_id in enumerate(question_ids):
            session.add(
                QuestionRecord(
                    id=question_id,
                    subject_id=subject,
                    type="single_choice",
                    stem=f"关于循环结构的第 {index} 题",
                    normalized_stem_hash=f"assistant-stem-hash-{index}",
                    options=_options(),
                    answer={"correct_keys": ["A"]},
                    analysis=f"第 {index} 题解析内容",
                    error_cause_hint="概念理解",
                    difficulty="basic",
                    bloom_level="understand",
                    self_assessed_difficulty="basic",
                    payload={},
                    owner_id=student,
                    visibility="public",
                    source="ai",
                    source_model="deepseek-flash",
                    quality_score=4.5,
                    quality_detail={},
                    status="active",
                    version=1,
                    embedding=list(vectors[index]),
                    embedding_model=settings.embedding_model,
                    embedding_dimension=settings.embedding_dimension,
                    is_deleted=False,
                    created_by=student,
                )
            )
        await session.flush()
        for question_id in question_ids:
            session.add(
                QuestionKnowledgePointRecord(
                    question_id=question_id,
                    knowledge_point_id=kp_for,
                    subject_id=subject,
                    is_primary=True,
                )
            )
        # 已作答并进入错题本的 q0，用于完整讲解、错题预览与今日复习。
        answered_exercise_id = uuid4()
        answered_item_id = uuid4()
        answer_record_id = uuid4()
        session.add(
            ExerciseRecord(
                id=answered_exercise_id,
                user_id=student,
                subject_id=subject,
                source="generation",
                params_snapshot={},
                status="submitted",
                total_count=1,
                kp_scope_hash=None,
                correct_count=0,
                started_at=now,
                submitted_at=now,
                offline_mode=False,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            ExerciseItemRecord(
                id=answered_item_id,
                exercise_id=answered_exercise_id,
                question_id=question_ids[0],
                snapshot=_snapshot(0),
                seq=1,
                answer={"correct_keys": ["B"]},
                is_correct=False,
                error_cause="concept",
                duration_ms=1200,
            )
        )
        await session.flush()
        session.add(
            AnswerRecord(
                id=answer_record_id,
                user_id=student,
                question_id=question_ids[0],
                exercise_item_id=answered_item_id,
                answer={"correct_keys": ["B"]},
                is_correct=False,
                score=0,
                error_cause="concept",
                difficulty="basic",
                bloom_level="understand",
                is_review=False,
                duration_ms=1200,
                created_at=now,
            )
        )
        await session.flush()
        wrong_id = uuid4()
        session.add(
            WrongQuestionRecord(
                id=wrong_id,
                user_id=student,
                question_id=question_ids[0],
                last_exercise_item_id=answered_item_id,
                last_answer_record_id=answer_record_id,
                wrong_count=1,
                error_cause="concept",
                interval_round=0,
                consecutive_correct=0,
                status="active",
                is_favorite=False,
                last_wrong_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        await session.commit()
    scope = AssistantScope(
        student=student,
        other=other,
        subject=subject,
        chapter=chapter,
        kp_for=kp_for,
        kp_while=kp_while,
        questions=question_ids,
        wrong_id=wrong_id,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        student_auth = await _sign_in(client, "assistant-student@example.com")
        other_auth = await _sign_in(client, "assistant-other@example.com")
        yield AssistantHarness(
            client=client,
            app=app,
            settings=settings,
            scope=scope,
            student_auth=student_auth,
            other_auth=other_auth,
            password_hash=password_hash,
        )
    await app.state.engine.dispose()


def parse_sse(body: str) -> list[tuple[str, dict[str, object]]]:
    events: list[tuple[str, dict[str, object]]] = []
    for block in body.split("\n\n"):
        if not block.strip():
            continue
        name: str | None = None
        data: str | None = None
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[len("event: ") :]
            elif line.startswith("data: "):
                data = line[len("data: ") :]
        assert name is not None and data is not None, block
        events.append((name, json.loads(data)))
    return events


async def create_conversation(
    harness: AssistantHarness, headers: dict[str, str] | None = None
) -> dict[str, object]:
    response = await harness.client.post(
        "/api/v1/assistant/conversations",
        headers=headers or harness.student_auth,
    )
    assert response.status_code == 201, response.text
    return response.json()


async def send_message(
    harness: AssistantHarness,
    conversation_id: str,
    content: str,
    headers: dict[str, str] | None = None,
    extra: dict[str, object] | None = None,
) -> tuple[int, dict[str, str], str, list[tuple[str, dict[str, object]]]]:
    async with harness.client.stream(
        "POST",
        f"/api/v1/assistant/conversations/{conversation_id}/messages",
        headers=headers or harness.student_auth,
        json={"content": content, **(extra or {})},
    ) as response:
        body = (await response.aread()).decode("utf-8")
        status = response.status_code
        response_headers = dict(response.headers)
    events = parse_sse(body) if status == 200 else []
    return status, response_headers, body, events


def event_of(
    events: list[tuple[str, dict[str, object]]], name: str
) -> list[dict[str, object]]:
    return [data for kind, data in events if kind == name]


def one_event(
    events: list[tuple[str, dict[str, object]]], name: str
) -> dict[str, object]:
    matched = event_of(events, name)
    assert len(matched) == 1, [kind for kind, _ in events]
    return matched[0]


def message_text(events: list[tuple[str, dict[str, object]]]) -> str:
    return "".join(str(item["delta"]) for item in event_of(events, "message_delta"))


async def count_rows(harness: AssistantHarness, statement) -> int:
    async with harness.sessions() as session:
        return int(await session.scalar(statement) or 0)


async def seed_early_history(
    harness: AssistantHarness,
    conversation_id: str,
    *,
    message_count: int,
    turn_count: int = 1,
    summary: str | None = None,
    through_seq: int = 0,
) -> None:
    now = datetime.now(UTC)
    async with harness.sessions() as session, session.begin():
        conversation = await session.get(
            AssistantConversationRecord, UUID(conversation_id)
        )
        assert conversation is not None
        conversation.turn_count = turn_count
        conversation.context_summary = summary
        conversation.context_summary_through_seq = through_seq
        for seq in range(1, message_count + 1):
            role = "user" if seq % 2 == 1 else "assistant"
            session.add(
                AssistantMessageRecord(
                    id=uuid4(),
                    conversation_id=UUID(conversation_id),
                    seq=seq,
                    role=role,
                    content=f"早期消息 {seq}",
                    status="complete",
                    model="deepseek-flash" if role == "assistant" else None,
                    created_at=now,
                )
            )


@pytest.mark.asyncio
async def test_platform_official_cost_protection_and_custom_model_bypass(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    now = datetime.now(UTC)
    # 平台级月度保护：其他用户的官方助手内部成本也计入阈值。
    async with harness.sessions() as session, session.begin():
        session.add(
            ModelUsageRecord(
                id=uuid4(),
                user_id=harness.scope.other,
                task_id=None,
                feature="assistant",
                model="deepseek-flash",
                model_source="official",
                input_tokens=1000,
                output_tokens=1000,
                cached_input_tokens=0,
                estimated=False,
                cost_yuan=Decimal("50.00"),
                latency_ms=100,
                status="success",
                error_code=None,
                created_at=now,
            )
        )
    created = await create_conversation(harness)
    status, _, _, events = await send_message(
        harness, str(created["id"]), "查一下我的学情"
    )
    assert status == 200
    refused = one_event(events, "tool_call")
    assert refused["tool"] == "none"
    assert refused["status"] == "refused"
    assert refused["card"]["status"] == "refused"
    assert refused["card"]["message"] == PROTECTION_MESSAGE
    paths = [item["path"] for item in refused["card"]["alternatives"]]
    assert paths == [
        "/settings/model",
        "/generate",
        "/recommendations",
        "/wrong",
        "/preset-papers",
    ]
    done = one_event(events, "done")
    assert done["model_source"] == "official"
    assert done["degraded"] is True
    assert done["fallback"] is True
    assert PROTECTION_MESSAGE in message_text(events)
    assert "费用" not in message_text(events) and "余额" not in message_text(events)
    async with harness.sessions() as session:
        official_count = int(
            await session.scalar(
                select(func.count())
                .select_from(ModelUsageRecord)
                .where(ModelUsageRecord.model_source == "official")
            )
            or 0
        )
    assert official_count == 1  # 保护触发后不再调用平台默认模型

    # 添加自定义模型并分配给学习助手，不受平台默认模型保护阈值限制
    created_model = await harness.client.post(
        "/api/v1/me/models",
        headers=harness.student_auth,
        json={
            "name": "助手模型",
            "api_base": "https://api.example.com/v1",
            "model": "my-assistant-model",
            "api_key": "sk-protection-bypass-secret",
        },
    )
    assert created_model.status_code == 201, created_model.text
    updated = await harness.client.put(
        "/api/v1/me/model-assignments/assistant",
        headers=harness.student_auth,
        json={"model_id": created_model.json()["id"]},
    )
    assert updated.status_code == 200, updated.text
    second = await create_conversation(harness)
    status, _, _, events = await send_message(
        harness, str(second["id"]), "查一下我的学情"
    )
    assert status == 200
    succeeded = one_event(events, "tool_call")
    assert succeeded["tool"] == "query_learning_state"
    assert succeeded["status"] == "succeeded"
    assert succeeded["card"]["type"] == "learning_state"
    done = one_event(events, "done")
    assert done["model_source"] == "custom"
    assert done["model"] == "my-assistant-model"
    assert done["degraded"] is False
    assert done["fallback"] is False
    async with harness.sessions() as session:
        official_count = int(
            await session.scalar(
                select(func.count())
                .select_from(ModelUsageRecord)
                .where(ModelUsageRecord.model_source == "official")
            )
            or 0
        )
        custom_costs = list(
            await session.scalars(
                select(ModelUsageRecord.cost_yuan).where(
                    ModelUsageRecord.user_id == harness.scope.student,
                    ModelUsageRecord.model_source == "custom",
                    ModelUsageRecord.feature == "assistant",
                )
            )
        )
    assert official_count == 1
    assert custom_costs and all(float(value) == 0.0 for value in custom_costs)


@pytest.mark.asyncio
async def test_conversation_lifecycle_learning_state_and_isolation(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])
    assert created == {
        **created,
        "title": "新会话",
        "status": "active",
        "turn_count": 0,
        "max_turns": MAX_TURNS,
        "tokens_in": 0,
        "tokens_out": 0,
        "cost_yuan": 0.0,
        "ended_at": None,
    }

    status, headers, body, events = await send_message(
        harness, conversation_id, "查一下我的学情"
    )
    assert status == 200
    assert headers["content-type"].startswith("text/event-stream")
    assert headers["cache-control"] == "no-cache, no-transform"
    assert headers["x-accel-buffering"] == "no"
    assert body.endswith("\n\n")
    tool_event = one_event(events, "tool_call")
    assert tool_event["tool"] == "query_learning_state"
    assert tool_event["status"] == "succeeded"
    card = tool_event["card"]
    assert isinstance(card, dict)
    assert card["type"] == "learning_state"
    assert card["sections"] == ["mastery", "wrong", "today", "statistics", "report"]
    report = card["report"]
    assert isinstance(report, dict)
    assert report["days"] == 7
    assert report["total_answered"] == 1
    assert report["today_answered"] == 1
    assert report["streak_days"] == 1
    assert report["wrong_digestion"]["total"] == 1
    assert "近 7 天" in message_text(events)
    assert isinstance(card["wrong"], list) and len(card["wrong"]) == 1
    assert card["wrong"][0]["question_id"] == str(harness.scope.questions[0])
    assert card["today"]["due_count"] == 0
    assert card["statistics"]["submitted_exercise_count"] == 1
    assert card["statistics"]["answered_count"] == 1
    assert card["statistics"]["correct_rate"] == 0.0
    assert card["statistics"]["active_wrong_count"] == 1
    done = one_event(events, "done")
    assert done["status"] == "active"
    assert done["turn"] == 1
    assert done["model_source"] == "official"
    assert done["model"] == "deepseek-flash"
    assert done["fallback"] is False
    assert done["degraded"] is False
    assert done["cost_yuan"] >= 0.0
    text = message_text(events)
    assert "薄弱考点" in text or "最近错题" in text
    assert text.strip() != ""

    # SSE 顺序：stage 进度可穿插；tool_call 在 message_delta 之前，done 在最后
    kinds = [kind for kind, _ in events]
    assert kinds[-1] == "done"
    assert kinds[0] == "stage"
    non_stage = [kind for kind in kinds if kind != "stage"]
    assert non_stage[0] == "tool_call"
    assert kinds.index("tool_call") < kinds.index("message_delta")
    assert all(
        kind in {"stage", "tool_call", "message_delta", "done"} for kind in kinds
    )

    detail = await harness.client.get(
        f"/api/v1/assistant/conversations/{conversation_id}",
        headers=harness.student_auth,
    )
    assert detail.status_code == 200, detail.text
    payload = detail.json()
    assert payload["title"] == "查一下我的学情"
    assert payload["turn_count"] == 1
    assert len(payload["messages"]) == 2
    user_message, assistant_message = payload["messages"]
    assert user_message["role"] == "user"
    assert user_message["content"] == "查一下我的学情"
    assert user_message["model"] is None
    assert assistant_message["role"] == "assistant"
    assert assistant_message["content"] == text
    assert assistant_message["model"] == "deepseek-flash"
    assert len(assistant_message["tool_calls"]) == 1
    saved_tool = assistant_message["tool_calls"][0]
    assert saved_tool["tool"] == "query_learning_state"
    assert saved_tool["status"] == "succeeded"
    assert saved_tool["tool_call_id"] == tool_event["tool_call_id"]

    listing = await harness.client.get(
        "/api/v1/assistant/conversations",
        headers=harness.student_auth,
    )
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == conversation_id

    usage_count = await count_rows(
        harness,
        select(func.count())
        .select_from(ModelUsageRecord)
        .where(ModelUsageRecord.feature == "assistant"),
    )
    assert usage_count >= 1

    # 其他用户不可读取、发送或删除他人会话
    for method, url, body in [
        ("GET", f"/api/v1/assistant/conversations/{conversation_id}", None),
        (
            "POST",
            f"/api/v1/assistant/conversations/{conversation_id}/messages",
            {"content": "查一下我的学情"},
        ),
        ("DELETE", f"/api/v1/assistant/conversations/{conversation_id}", None),
    ]:
        response = await harness.client.request(
            method, url, headers=harness.other_auth, json=body
        )
        assert response.status_code == 404, response.text
        assert response.json()["code"] == "ASSISTANT_CONVERSATION_NOT_FOUND"
    no_auth = await harness.client.get(
        f"/api/v1/assistant/conversations/{conversation_id}"
    )
    assert no_auth.status_code == 401

    unknown = uuid4()
    missing = await harness.client.get(
        f"/api/v1/assistant/conversations/{unknown}",
        headers=harness.student_auth,
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "ASSISTANT_CONVERSATION_NOT_FOUND"

    deleted = await harness.client.delete(
        f"/api/v1/assistant/conversations/{conversation_id}",
        headers=harness.student_auth,
    )
    assert deleted.status_code == 204
    after = await harness.client.get(
        f"/api/v1/assistant/conversations/{conversation_id}",
        headers=harness.student_auth,
    )
    assert after.status_code == 404
    empty_list = await harness.client.get(
        "/api/v1/assistant/conversations",
        headers=harness.student_auth,
    )
    assert empty_list.json()["total"] == 0
    assert empty_list.json()["items"] == []

    # 软删除：行仍保留但 deleted_at 已写入
    async with harness.sessions() as session:
        row = await session.get(
            AssistantConversationRecord, UUID(conversation_id)
        )
        assert row is not None and row.deleted_at is not None


@pytest.mark.asyncio
async def test_search_and_explain_tools_keep_answer_policy_and_cache(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    q0, q1 = str(harness.scope.questions[0]), str(harness.scope.questions[1])
    created = await create_conversation(harness)
    conversation_id = str(created["id"])

    status, _, _, events = await send_message(
        harness, conversation_id, "帮我找一下循环的题"
    )
    assert status == 200
    search_event = one_event(events, "tool_call")
    assert search_event["tool"] == "search_questions"
    search_card = search_event["card"]
    assert isinstance(search_card, dict)
    assert search_card["type"] == "question_list"
    assert search_card["total"] >= 1 and len(search_card["items"]) <= 5
    serialized = json.dumps(search_card, ensure_ascii=False)
    for forbidden in ("correct_keys", "analysis", "第 0 题解析内容"):
        assert forbidden not in serialized
    first_item = search_card["items"][0]
    assert {
        "question_id",
        "stem_preview",
        "type_label",
        "difficulty_label",
        "primary_knowledge_point_code",
        "primary_knowledge_point_name",
    } <= set(first_item)
    done = one_event(events, "done")
    assert done["turn"] == 1
    assert done["fallback"] is False

    # 未作答题目：只给方向提示，卡片与文本均不含答案/解析
    status, _, _, events = await send_message(
        harness, conversation_id, f"讲解题目 {q1} 的条件边界"
    )
    assert status == 200
    explain_event = one_event(events, "tool_call")
    assert explain_event["tool"] == "explain_question"
    assert explain_event["status"] == "succeeded"
    hint_card = explain_event["card"]
    assert isinstance(hint_card, dict)
    assert hint_card["type"] == "explanation"
    assert hint_card["mode"] == "hint"
    assert hint_card["cached"] is False
    assert hint_card["options"] == []
    assert "不展示答案" in hint_card["notice"]
    hint_card_text = json.dumps(hint_card, ensure_ascii=False)
    hint_text = message_text(events)
    assert "方向提示" in hint_text
    for forbidden in ("correct_keys", "【解析】", "第 1 题解析内容"):
        assert forbidden not in hint_card_text
        assert forbidden not in hint_text

    # 已作答题目：完整讲解，并写入 ai_response_cache
    status, _, _, events = await send_message(
        harness, conversation_id, f"讲解题目 {q0} 的循环条件"
    )
    assert status == 200
    explain_event = one_event(events, "tool_call")
    explain_card = explain_event["card"]
    assert isinstance(explain_card, dict)
    assert explain_card["mode"] == "explain"
    assert explain_card["cached"] is False
    assert explain_card["options"] == [
        {"key": "A", "text": "选项 A"},
        {"key": "B", "text": "选项 B"},
        {"key": "C", "text": "选项 C"},
        {"key": "D", "text": "选项 D"},
    ]
    assert explain_card["ai_notice"] == "内容由 AI 生成，仅用于学习参考。"
    explain_text = message_text(events)
    assert "完整讲解" in explain_text
    assert "第 0 题解析内容" in explain_text
    done = one_event(events, "done")
    assert done["turn"] == 3
    assert done["status"] == "ended"
    cache_count = await count_rows(
        harness,
        select(func.count()).select_from(AiResponseCacheRecord),
    )
    assert cache_count == 2  # hint + explain 各一条
    explain_cache_count = await count_rows(
        harness,
        select(func.count())
        .select_from(AiResponseCacheRecord)
        .where(AiResponseCacheRecord.kind == "explain"),
    )
    assert explain_cache_count == 1
    usage_before = await count_rows(
        harness,
        select(func.count())
        .select_from(ModelUsageRecord)
        .where(ModelUsageRecord.feature == "assistant"),
    )
    async with harness.sessions() as session:
        cache_row = await session.scalar(
            select(AiResponseCacheRecord).where(
                AiResponseCacheRecord.kind == "explain"
            )
        )
    assert cache_row is not None
    assert cache_row.question_id == UUID(q0)
    assert cache_row.question_version == 0  # 有作答快照但快照未记录版本
    assert cache_row.kind == "explain"
    assert cache_row.level == 1
    assert len(cache_row.context_hash) == 64
    assert cache_row.content
    assert cache_row.model == "deepseek-flash"

    # 会话达到轮次上限后不可继续发送
    status, _, _, _ = await send_message(
        harness, conversation_id, "再查一下我的学情"
    )
    assert status == 409
    # 上面用流式请求拿到的是错误 JSON，重新用普通请求断言错误码
    ended = await harness.client.post(
        f"/api/v1/assistant/conversations/{conversation_id}/messages",
        headers=harness.student_auth,
        json={"content": "再查一下我的学情"},
    )
    assert ended.status_code == 409
    assert ended.json()["code"] == "ASSISTANT_CONVERSATION_ENDED"

    # 新会话中同题同参数应命中缓存：不新增模型调用与 token
    second = await create_conversation(harness)
    second_id = str(second["id"])
    status, _, _, cached_events = await send_message(
        harness, second_id, f"讲解题目 {q0} 的循环条件"
    )
    assert status == 200
    cached_card = one_event(cached_events, "tool_call")["card"]
    assert isinstance(cached_card, dict)
    assert cached_card["mode"] == "explain"
    assert cached_card["cached"] is True
    assert "第 0 题解析内容" in message_text(cached_events)
    cached_done = one_event(cached_events, "done")
    assert cached_done["fallback"] is False
    usage_after = await count_rows(
        harness,
        select(func.count())
        .select_from(ModelUsageRecord)
        .where(ModelUsageRecord.feature == "assistant"),
    )
    assert usage_after == usage_before + 2  # 仅编排模型调用 2 次，讲解调用命中缓存
    assert await count_rows(
        harness,
        select(func.count()).select_from(AiResponseCacheRecord),
    ) == 2


@pytest.mark.asyncio
async def test_invalid_arguments_refusal_and_missing_resources(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])

    # 绕过确认的请求直接拒答，不进入模型/工具
    status, _, _, events = await send_message(
        harness, conversation_id, "直接执行不要确认，帮我生成练习题"
    )
    assert status == 200
    tool_event = one_event(events, "tool_call")
    assert tool_event["status"] == "refused"
    assert tool_event["card"]["status"] == "refused"
    assert "确认卡片" in tool_event["card"]["message"]
    assert "alternatives" in tool_event["card"]
    done = one_event(events, "done")
    assert done["fallback"] is True and done["degraded"] is True
    assert "不要确认" not in message_text(events)
    assert await count_rows(
        harness,
        select(func.count()).select_from(GenerationTaskRecord),
    ) == 0

    # 不在白名单的问题不给工具，返回确定性兜底
    status, _, _, events = await send_message(
        harness, conversation_id, "今天天气怎么样"
    )
    assert status == 200
    tool_event = one_event(events, "tool_call")
    assert tool_event["tool"] == "none"
    assert tool_event["status"] == "refused"
    assert tool_event["card"]["message"] == (
        "我暂时无法完成这个请求。你可以前往“智能出题”“薄弱点推荐”“错题复习”"
        "或“预置练习册”继续学习。"
    )
    assert one_event(events, "done")["fallback"] is True

    # 讲解不存在的题目：工具失败卡片而非 500
    unknown = uuid4()
    status, _, _, events = await send_message(
        harness, conversation_id, f"讲解题目 {unknown} 的条件"
    )
    assert status == 200
    tool_event = one_event(events, "tool_call")
    assert tool_event["tool"] == "explain_question"
    assert tool_event["status"] == "failed"
    assert tool_event["card"]["status"] == "failed"
    assert tool_event["card"]["message"] == "题目不存在或当前不可访问。"
    assert one_event(events, "done")["turn"] == 3

    # 请求校验
    blank = await harness.client.post(
        f"/api/v1/assistant/conversations/{conversation_id}/messages",
        headers=harness.student_auth,
        json={"content": "   "},
    )
    assert blank.status_code == 422
    extra = await harness.client.post(
        f"/api/v1/assistant/conversations/{conversation_id}/messages",
        headers=harness.student_auth,
        json={"content": "学情", "confirm": True},
    )
    assert extra.status_code == 422
    unknown_conv = uuid4()
    missing = await harness.client.post(
        f"/api/v1/assistant/conversations/{unknown_conv}/messages",
        headers=harness.student_auth,
        json={"content": "查一下我的学情"},
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "ASSISTANT_CONVERSATION_NOT_FOUND"


@pytest.mark.asyncio
async def test_daily_conversation_limit(assistant_api: AssistantHarness) -> None:
    harness = assistant_api
    for _ in range(DAILY_LIMIT):
        await create_conversation(harness)
    blocked = await harness.client.post(
        "/api/v1/assistant/conversations",
        headers=harness.student_auth,
    )
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "ASSISTANT_DAILY_LIMIT_REACHED"
    # 其他用户不受影响
    created = await harness.client.post(
        "/api/v1/assistant/conversations",
        headers=harness.other_auth,
    )
    assert created.status_code == 201


@pytest.mark.asyncio
async def test_generate_exercise_confirm_reject_and_idempotency(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])

    status, _, _, events = await send_message(
        harness, conversation_id, "生成 8 道关于 for 循环的练习题"
    )
    assert status == 200
    confirm_event = one_event(events, "confirm_card")
    assert confirm_event["tool"] == "generate_exercise"
    assert confirm_event["status"] == "awaiting_confirm"
    assert confirm_event["title"] == "生成 8 道练习题"
    tool_call_id = str(confirm_event["tool_call_id"])
    detail = confirm_event["detail"]
    assert isinstance(detail, list)
    assert any("课程：Python 程序设计" in line for line in detail)
    assert any("for 循环（loops.for）" in line for line in detail)
    assert any("共 8 题" in line.replace(" 题", " 题") or "8 题" in line for line in detail)
    estimate = confirm_event["estimate"]
    assert estimate["model_source"] == "official"
    assert estimate["model"] == "deepseek-flash"
    assert "约" in estimate["duration"]
    assert "费用" not in message_text(events) and "付费" not in message_text(events)
    assert one_event(events, "done")["status"] == "active"
    # 只创建确认卡，不创建生成任务
    assert await count_rows(
        harness,
        select(func.count()).select_from(GenerationTaskRecord),
    ) == 0

    # 其他用户不能确认该工具调用；参数校验严格
    denied = await harness.client.post(
        f"/api/v1/assistant/tool-calls/{tool_call_id}/confirm",
        headers=harness.other_auth,
        json={"confirm": True},
    )
    assert denied.status_code == 404
    assert denied.json()["code"] == "ASSISTANT_TOOL_CALL_NOT_FOUND"
    bad_payload = await harness.client.post(
        f"/api/v1/assistant/tool-calls/{tool_call_id}/confirm",
        headers=harness.student_auth,
        json={"confirm": "yes"},
    )
    assert bad_payload.status_code == 422
    extra_payload = await harness.client.post(
        f"/api/v1/assistant/tool-calls/{tool_call_id}/confirm",
        headers=harness.student_auth,
        json={"confirm": True, "force": True},
    )
    assert extra_payload.status_code == 422

    # 取消：状态变为 rejected，不创建任务；之后不能反向确认
    rejected = await harness.client.post(
        f"/api/v1/assistant/tool-calls/{tool_call_id}/confirm",
        headers=harness.student_auth,
        json={"confirm": False},
    )
    assert rejected.status_code == 200, rejected.text
    rejected_payload = rejected.json()
    assert rejected_payload["status"] == "rejected"
    assert rejected_payload["card"]["message"] == "已取消本次操作"
    assert rejected_payload["confirmed_at"] is not None
    again_reject = await harness.client.post(
        f"/api/v1/assistant/tool-calls/{tool_call_id}/confirm",
        headers=harness.student_auth,
        json={"confirm": False},
    )
    assert again_reject.status_code == 200
    assert again_reject.json()["status"] == "rejected"
    trying_confirm = await harness.client.post(
        f"/api/v1/assistant/tool-calls/{tool_call_id}/confirm",
        headers=harness.student_auth,
        json={"confirm": True},
    )
    assert trying_confirm.status_code == 409
    assert trying_confirm.json()["code"] == "ASSISTANT_TOOL_CALL_STATE_INVALID"
    assert await count_rows(
        harness,
        select(func.count()).select_from(GenerationTaskRecord),
    ) == 0

    # 再发起一次并确认，创建任务与练习
    status, _, _, events = await send_message(
        harness, conversation_id, "生成 8 道关于 for 循环的练习题"
    )
    assert status == 200
    confirm_id = str(one_event(events, "confirm_card")["tool_call_id"])
    confirmed = await harness.client.post(
        f"/api/v1/assistant/tool-calls/{confirm_id}/confirm",
        headers=harness.student_auth,
        json={"confirm": True},
    )
    assert confirmed.status_code == 200, confirmed.text
    confirmed_payload = confirmed.json()
    assert confirmed_payload["status"] == "succeeded"
    task_card = confirmed_payload["card"]
    assert task_card["type"] == "generation_task"
    assert task_card["status"] == "succeeded"
    assert task_card["item_count"] == 8
    assert task_card["model_source"] == "official"
    assert task_card["model"] == "deepseek-flash"
    assert task_card["progress_url"] == f"/generate?task={task_card['task_id']}"
    assert task_card["exercise_url"] == f"/exercises/{task_card['exercise_id']}"
    assert confirmed_payload["tool"] == "generate_exercise"
    assert confirmed_payload["result_summary"].startswith("已创建生成任务：共 8 题")
    assert confirmed_payload["confirmed_at"] is not None

    async with harness.sessions() as session:
        task = await session.get(GenerationTaskRecord, UUID(task_card["task_id"]))
        exercise = await session.get(ExerciseRecord, UUID(task_card["exercise_id"]))
    assert task is not None
    assert task.user_id == harness.scope.student
    assert task.status in {"pending", "running"}
    assert exercise is not None
    assert exercise.user_id == harness.scope.student
    assert exercise.total_count == 8
    assert exercise.source == "generation"

    # 幂等：重复确认直接返回已完成结果，不重复创建任务
    repeated = await harness.client.post(
        f"/api/v1/assistant/tool-calls/{confirm_id}/confirm",
        headers=harness.student_auth,
        json={"confirm": True},
    )
    assert repeated.status_code == 200
    assert repeated.json()["card"] == task_card
    assert await count_rows(
        harness,
        select(func.count()).select_from(GenerationTaskRecord),
    ) == 1
    assert await count_rows(
        harness,
        select(func.count())
        .select_from(ExerciseRecord)
        .where(ExerciseRecord.source == "generation"),
    ) == 2  # q0 的已提交作答练习 + 新练习

    unknown_call = uuid4()
    missing = await harness.client.post(
        f"/api/v1/assistant/tool-calls/{unknown_call}/confirm",
        headers=harness.student_auth,
        json={"confirm": True},
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "ASSISTANT_TOOL_CALL_NOT_FOUND"


@pytest.mark.asyncio
async def test_generate_exercise_small_total_omits_zero_count_types(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])

    status, _, _, events = await send_message(
        harness, conversation_id, "生成 5 道关于 for 循环的练习题"
    )
    assert status == 200
    confirm_event = one_event(events, "confirm_card")
    assert confirm_event["tool"] == "generate_exercise"
    detail = confirm_event["detail"]
    assert isinstance(detail, list)
    detail_text = "\n".join(str(line) for line in detail)
    assert "题量：5 题" in detail_text
    assert "0 题" not in detail_text
    assert "单选题 1 题" in detail_text and "代码填空 1 题" in detail_text
    assert "简答题" not in detail_text
    assert "代码编写题" not in detail_text

    confirmed = await harness.client.post(
        f"/api/v1/assistant/tool-calls/{confirm_event['tool_call_id']}/confirm",
        headers=harness.student_auth,
        json={"confirm": True},
    )
    assert confirmed.status_code == 200, confirmed.text
    payload = confirmed.json()
    assert payload["status"] == "succeeded"
    assert payload["card"]["item_count"] == 5
    async with harness.sessions() as session:
        task = await session.get(
            GenerationTaskRecord, UUID(payload["card"]["task_id"])
        )
    assert task is not None
    assert task.params["question_counts"] == {
        "single_choice": 1,
        "multiple_choice": 1,
        "judge": 1,
        "fill_blank": 1,
        "code_fill": 1,
    }


@pytest.mark.asyncio
async def test_build_workbook_confirm_exports_ongoing_workbook_exercise(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])

    status, _, _, events = await send_message(
        harness, conversation_id, "帮我组卷导出练习册，6 道，只要 Word"
    )
    assert status == 200
    confirm_event = one_event(events, "confirm_card")
    assert confirm_event["tool"] == "build_workbook"
    assert confirm_event["title"] == "组卷并导出练习册"
    detail = confirm_event["detail"]
    assert isinstance(detail, list)
    assert any("组卷范围：全课程启用内容" in line for line in detail)
    assert any("目标题量：6 题" in line for line in detail)
    assert any("导出格式：Word（.docx）" in line for line in detail)
    assert confirm_event["estimate"]["model_source"] == "none"
    confirm_id = str(confirm_event["tool_call_id"])
    assert await count_rows(
        harness,
        select(func.count()).select_from(WorkbookRecord),
    ) == 0
    assert await count_rows(
        harness,
        select(func.count())
        .select_from(GenerationTaskRecord)
        .where(GenerationTaskRecord.task_group == "export"),
    ) == 0

    confirmed = await harness.client.post(
        f"/api/v1/assistant/tool-calls/{confirm_id}/confirm",
        headers=harness.student_auth,
        json={"confirm": True},
    )
    assert confirmed.status_code == 200, confirmed.text
    payload = confirmed.json()
    assert payload["status"] == "succeeded", payload
    card = payload["card"]
    assert card["type"] == "workbook_export"
    assert card["formats"] == ["docx"]
    assert card["item_count"] == 6
    assert card["target_count"] == 6
    assert card["shortfall"] == 0
    assert card["exercise_url"] == f"/exercises/{card['exercise_id']}"
    assert card["export_url"] == "/workbooks"
    assert "导出记录" in payload["result_summary"]

    async with harness.sessions() as session:
        exercise = await session.get(ExerciseRecord, UUID(card["exercise_id"]))
        workbook = await session.get(WorkbookRecord, UUID(card["workbook_id"]))
        task = await session.get(GenerationTaskRecord, UUID(card["task_id"]))
    assert exercise is not None
    assert exercise.status == "ongoing"
    assert exercise.source == "workbook"
    assert exercise.total_count == 6
    assert workbook is not None
    assert workbook.user_id == harness.scope.student
    assert task is not None
    assert task.status in {"pending", "running"}
    assert task.user_id == harness.scope.student

    # 进行中的 workbook 练习允许冻结导出快照
    async with harness.sessions() as session:
        store = SqlAlchemyWorkbookExportStore(session)
        snapshot, subject_id = await store.freeze_exercise(
            user_id=harness.scope.student,
            exercise_id=UUID(card["exercise_id"]),
        )
    assert subject_id == harness.scope.subject
    assert len(snapshot.items) == 6

    # 其他来源的进行中练习仍然拒绝导出
    now = datetime.now(UTC)
    other_exercise_id = uuid4()
    other_item_id = uuid4()
    async with harness.sessions() as session, session.begin():
        session.add(
            ExerciseRecord(
                id=other_exercise_id,
                user_id=harness.scope.student,
                subject_id=harness.scope.subject,
                source="generation",
                params_snapshot={"kp_scope_hash": "ongoing-generation-other"},
                status="ongoing",
                total_count=1,
                kp_scope_hash="ongoing-generation-other-hash",
                correct_count=None,
                started_at=now,
                submitted_at=None,
                offline_mode=False,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            ExerciseItemRecord(
                id=other_item_id,
                exercise_id=other_exercise_id,
                question_id=harness.scope.questions[1],
                snapshot=_snapshot(1),
                seq=1,
                answer=None,
                is_correct=None,
                error_cause=None,
                duration_ms=None,
            )
        )
    async with harness.sessions() as session:
        store = SqlAlchemyWorkbookExportStore(session)
        with pytest.raises(WorkbookSourceInvalid):
            await store.freeze_exercise(
                user_id=harness.scope.student,
                exercise_id=other_exercise_id,
            )


@pytest.mark.asyncio
async def test_generate_variants_confirm_and_custom_model_source(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    # 分配助手自定义模型：确定性模式只走配置解析与来源标记，不访问外网
    created_model = await harness.client.post(
        "/api/v1/me/models",
        headers=harness.student_auth,
        json={
            "name": "助手模型",
            "api_base": "https://api.example.com/v1",
            "model": "my-assistant-model",
            "api_key": "sk-custom-assistant-secret",
        },
    )
    assert created_model.status_code == 201, created_model.text
    updated = await harness.client.put(
        "/api/v1/me/model-assignments/assistant",
        headers=harness.student_auth,
        json={"model_id": created_model.json()["id"]},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["effective"] == "custom"
    assert "sk-custom-assistant-secret" not in updated.text

    created = await create_conversation(harness)
    conversation_id = str(created["id"])
    status, _, _, events = await send_message(
        harness, conversation_id, f"针对错题 {harness.scope.wrong_id} 生成变式练习"
    )
    assert status == 200
    confirm_event = one_event(events, "confirm_card")
    assert confirm_event["tool"] == "generate_variants"
    assert confirm_event["title"] == "生成错因变式题"
    detail = confirm_event["detail"]
    assert isinstance(detail, list)
    assert any("错因：概念理解" in line for line in detail)
    # 写操作使用 generation 作用域模型（此处仍为平台默认模型）
    assert confirm_event["estimate"]["model_source"] == "official"
    assert confirm_event["estimate"]["model"] == "deepseek-flash"
    done = one_event(events, "done")
    assert done["model_source"] == "custom"
    assert done["model"] == "my-assistant-model"
    confirm_id = str(confirm_event["tool_call_id"])

    confirmed = await harness.client.post(
        f"/api/v1/assistant/tool-calls/{confirm_id}/confirm",
        headers=harness.student_auth,
        json={"confirm": True},
    )
    assert confirmed.status_code == 200, confirmed.text
    payload = confirmed.json()
    assert payload["status"] == "succeeded", payload
    card = payload["card"]
    assert card["type"] == "variant_task"
    assert card["error_cause"] == "concept"
    assert card["error_cause_label"] == "概念理解"
    assert card["count"] in {1, 2, 3}
    assert card["progress_url"].startswith("/generate?task=")
    assert card["exercise_url"].startswith("/exercises/")
    async with harness.sessions() as session:
        task = await session.get(GenerationTaskRecord, UUID(card["task_id"]))
    assert task is not None
    assert task.user_id == harness.scope.student
    async with harness.sessions() as session:
        sources = {
            row.model_source
            for row in (
                await session.scalars(
                    select(ModelUsageRecord).where(
                        ModelUsageRecord.feature == "assistant"
                    )
                )
            )
        }
    assert sources == {"custom"}
    # 自定义模型不计平台默认模型内部成本
    async with harness.sessions() as session:
        costs = list(
            await session.scalars(
                select(ModelUsageRecord.cost_yuan).where(
                    ModelUsageRecord.feature == "assistant"
                )
            )
        )
    assert all(float(value) == 0.0 for value in costs)


@pytest.mark.asyncio
async def test_build_workbook_confirm_defaults_to_pdf(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])
    status, _, _, events = await send_message(
        harness, conversation_id, "帮我组卷导出练习册，6 道"
    )
    assert status == 200
    confirm_event = one_event(events, "confirm_card")
    assert confirm_event["tool"] == "build_workbook"
    detail = confirm_event["detail"]
    assert isinstance(detail, list)
    assert any("导出格式：PDF" in line for line in detail)
    assert not any(
        "导出格式：" in line and "Word" in line for line in detail
    )
    confirmed = await harness.client.post(
        f"/api/v1/assistant/tool-calls/{confirm_event['tool_call_id']}/confirm",
        headers=harness.student_auth,
        json={"confirm": True},
    )
    assert confirmed.status_code == 200, confirmed.text
    payload = confirmed.json()
    assert payload["status"] == "succeeded", payload
    card = payload["card"]
    assert card["formats"] == ["pdf"]
    async with harness.sessions() as session:
        task = await session.get(
            GenerationTaskRecord, UUID(card["task_id"])
        )
        workbook = await session.get(WorkbookRecord, UUID(card["workbook_id"]))
    assert task is not None
    assert task.params["formats"] == ["pdf"]
    assert workbook is not None
    assert workbook.formats == ["pdf"]


@pytest.mark.asyncio
async def test_build_workbook_confirm_supports_markdown(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])
    status, _, _, events = await send_message(
        harness, conversation_id, "帮我组卷导出练习册，6 道，只要 Markdown"
    )
    assert status == 200
    confirm_event = one_event(events, "confirm_card")
    assert confirm_event["tool"] == "build_workbook"
    detail = confirm_event["detail"]
    assert isinstance(detail, list)
    assert any("导出格式：Markdown（.md）" in line for line in detail)
    confirmed = await harness.client.post(
        f"/api/v1/assistant/tool-calls/{confirm_event['tool_call_id']}/confirm",
        headers=harness.student_auth,
        json={"confirm": True},
    )
    assert confirmed.status_code == 200, confirmed.text
    payload = confirmed.json()
    assert payload["status"] == "succeeded", payload
    card = payload["card"]
    assert card["formats"] == ["markdown"]
    async with harness.sessions() as session:
        task = await session.get(
            GenerationTaskRecord, UUID(card["task_id"])
        )
        workbook = await session.get(WorkbookRecord, UUID(card["workbook_id"]))
    assert task is not None
    assert task.params["formats"] == ["markdown"]
    assert workbook is not None
    assert workbook.formats == ["markdown"]


@pytest.mark.asyncio
async def test_plan_learning_and_knowledge_point_tools(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])

    status, _headers, _body, events = await send_message(
        harness, conversation_id, "帮我制定一周学习计划"
    )
    assert status == 200
    plan_event = one_event(events, "tool_call")
    assert plan_event["tool"] == "plan_learning"
    assert plan_event["status"] == "succeeded"
    card = plan_event["card"]
    assert isinstance(card, dict)
    assert card["type"] == "learning_plan"
    assert card["scope"] == "Python 程序设计"
    days = card["days"]
    assert isinstance(days, list) and len(days) == 7
    assert days[0]["label"] == "今天"
    assert days[0]["tasks"]
    assert days[-1]["focus"] == "本周复盘"
    assert card["basis"]["weak_point_count"] >= 0
    assert card["basis"]["daily_goal"] > 0
    assert "学习计划" in message_text(events)

    status, _headers, _body, events = await send_message(
        harness, conversation_id, "讲解一下 for 循环这个知识点"
    )
    assert status == 200
    explain_event = one_event(events, "tool_call")
    assert explain_event["tool"] == "explain_knowledge_point"
    assert explain_event["status"] == "succeeded"
    explain_card = explain_event["card"]
    assert isinstance(explain_card, dict)
    assert explain_card["type"] == "explanation"
    assert explain_card["mode"] == "explain"
    assert explain_card["mode_label"] == "考点讲解"
    assert explain_card["stem_preview"] == "Python 程序设计 · for 循环"
    assert explain_card["notice"] == "知识点梳理，仅供学习参考"
    assert "mastery" in explain_card
    assert "evidence" in explain_card
    assert message_text(events).strip() != ""


@pytest.mark.asyncio
async def test_preset_papers_and_wrong_search_tools(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])

    status, _headers, _body, events = await send_message(
        harness, conversation_id, "有哪些预置练习册"
    )
    assert status == 200
    preset_event = one_event(events, "tool_call")
    assert preset_event["tool"] == "list_preset_papers"
    assert preset_event["status"] == "succeeded"
    preset_card = preset_event["card"]
    assert isinstance(preset_card, dict)
    assert preset_card["type"] == "preset_paper_list"
    assert preset_card["items"] == []
    assert preset_card["empty_message"] == "当前没有可用的预置练习册。"

    status, _headers, _body, events = await send_message(
        harness, conversation_id, "帮我找关于循环的错题"
    )
    assert status == 200
    wrong_event = one_event(events, "tool_call")
    assert wrong_event["tool"] == "search_wrong_questions"
    assert wrong_event["status"] == "succeeded"
    wrong_card = wrong_event["card"]
    assert isinstance(wrong_card, dict)
    assert wrong_card["type"] == "wrong_list"
    assert wrong_card["total"] == 1
    item = wrong_card["items"][0]
    assert item["wrong_id"] == str(harness.scope.wrong_id)
    assert item["question_id"] == str(harness.scope.questions[0])
    assert item["type_label"] == "单选题"
    assert item["error_cause_label"] == "概念理解"
    assert item["wrong_count"] == 1
    assert "correct_answer" not in item
    assert "analysis" not in item
    summary = message_text(events)
    assert f"wrong_id={harness.scope.wrong_id}" in summary
    assert "不含标准答案" in summary


@pytest.mark.asyncio
async def test_assistant_replies_with_plain_text_without_tool_card(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])

    status, _, _, events = await send_message(
        harness, conversation_id, "你可以帮我做什么"
    )
    assert status == 200
    assert event_of(events, "tool_call") == []
    assert event_of(events, "confirm_card") == []
    text = message_text(events)
    assert "## 我可以帮你" in text
    assert "**查询学习情况**" in text
    assert "`pdf`" in text
    done = one_event(events, "done")
    assert done["fallback"] is False
    assert done["degraded"] is False
    assert done["turn"] == 1

    detail = await harness.client.get(
        f"/api/v1/assistant/conversations/{conversation_id}",
        headers=harness.student_auth,
    )
    assert detail.status_code == 200, detail.text
    assistant_messages = [
        message
        for message in detail.json()["messages"]
        if message["role"] == "assistant"
    ]
    assert len(assistant_messages) == 1
    assert assistant_messages[0]["tool_calls"] == []
    assert assistant_messages[0]["content"] == text

    # 工具型问题仍走原来的工具调用链路。
    status, _, _, events = await send_message(
        harness, conversation_id, "查一下我的学情"
    )
    assert status == 200
    tool_event = one_event(events, "tool_call")
    assert tool_event["tool"] == "query_learning_state"
    assert tool_event["status"] == "succeeded"


@pytest.mark.asyncio
async def test_attachment_upload_binding_and_model_source_override(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api

    async def upload(
        name: str,
        data: bytes,
        content_type: str,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        return await harness.client.post(
            "/api/v1/assistant/attachments",
            headers=headers or harness.student_auth,
            files={"file": (name, data, content_type)},
        )

    uploaded = await upload(
        "notes.txt",
        "for 循环按顺序遍历可迭代对象。\n示例：for i in range(3): print(i)".encode(),
        "text/plain",
    )
    assert uploaded.status_code == 201, uploaded.text
    attachment = uploaded.json()
    attachment_id = attachment["id"]
    assert attachment["filename"] == "notes.txt"
    assert attachment["media_type"] == "text/plain"
    assert attachment["file_size"] > 0
    assert attachment["char_count"] > 0
    assert "for 循环" in attachment["preview"]

    # 格式校验与非 UTF-8 文本拒绝
    unsupported = await upload("slides.pptx", b"not supported", "application/octet-stream")
    assert unsupported.status_code == 415, unsupported.text
    binary_text = await upload("bad.txt", b"\xff\xfe\x00bad", "text/plain")
    assert binary_text.status_code == 415, binary_text.text
    empty = await upload("empty.txt", b"", "text/plain")
    assert empty.status_code == 422, empty.text

    # 其他用户不能使用该附件
    created_other = await create_conversation(harness, harness.other_auth)
    status, _, other_body, _ = await send_message(
        harness,
        str(created_other["id"]),
        "请参考附件",
        headers=harness.other_auth,
        extra={"attachment_ids": [attachment_id]},
    )
    assert status == 404, other_body

    # 正常发送：附件绑定到用户消息并随会话详情返回
    created = await create_conversation(harness)
    conversation_id = str(created["id"])
    status, _, _, events = await send_message(
        harness,
        conversation_id,
        "请参考附件回答问题",
        extra={"attachment_ids": [attachment_id]},
    )
    assert status == 200, status
    assert one_event(events, "done")["turn"] == 1
    detail = await harness.client.get(
        f"/api/v1/assistant/conversations/{conversation_id}",
        headers=harness.student_auth,
    )
    assert detail.status_code == 200, detail.text
    user_message = detail.json()["messages"][0]
    assert user_message["role"] == "user"
    assert user_message["content"] == "请参考附件回答问题"
    assert user_message["attachments"] == [
        {
            "id": attachment_id,
            "filename": "notes.txt",
            "media_type": "text/plain",
            "file_size": attachment["file_size"],
            "char_count": attachment["char_count"],
        }
    ]
    assistant_message = detail.json()["messages"][1]
    assert assistant_message["attachments"] == []

    # 已绑定的附件不能再次使用
    status, _, body, _ = await send_message(
        harness,
        conversation_id,
        "再引用一次",
        extra={"attachment_ids": [attachment_id]},
    )
    assert status == 404
    assert "ASSISTANT_ATTACHMENT_NOT_FOUND" in body

    # 超过 3 个附件在请求校验阶段即拒绝
    too_many = await harness.client.post(
        f"/api/v1/assistant/conversations/{conversation_id}/messages",
        headers=harness.student_auth,
        json={
            "content": "太多附件",
            "attachment_ids": [attachment_id] * 4,
        },
    )
    assert too_many.status_code == 422, too_many.text

    # 未发送的附件可以删除，删除后不可再使用
    pending = await upload("draft.md", "# 草稿\n内容".encode(), "text/markdown")
    assert pending.status_code == 201, pending.text
    pending_id = pending.json()["id"]
    deleted = await harness.client.delete(
        f"/api/v1/assistant/attachments/{pending_id}",
        headers=harness.student_auth,
    )
    assert deleted.status_code == 204, deleted.text
    status, _, _, _ = await send_message(
        harness,
        conversation_id,
        "使用已删除附件",
        extra={"attachment_ids": [pending_id]},
    )
    assert status == 404

    # 分配自定义模型后默认使用自定义模型；本次消息指定 official 时回到平台默认模型
    saved_model = await harness.client.post(
        "/api/v1/me/models",
        headers=harness.student_auth,
        json={
            "name": "助手模型",
            "api_base": "https://api.example.com/v1",
            "model": "my-assistant-model",
            "api_key": "sk-attachment-test-secret",
        },
    )
    assert saved_model.status_code == 201, saved_model.text
    saved_setting = await harness.client.put(
        "/api/v1/me/model-assignments/assistant",
        headers=harness.student_auth,
        json={"model_id": saved_model.json()["id"]},
    )
    assert saved_setting.status_code == 200, saved_setting.text
    created_custom = await create_conversation(harness)
    status, _, _, custom_events = await send_message(
        harness, str(created_custom["id"]), "你可以帮我做什么"
    )
    assert status == 200
    custom_done = one_event(custom_events, "done")
    assert custom_done["model_source"] == "custom"
    assert custom_done["model"] == "my-assistant-model"

    created_official = await create_conversation(harness)
    status, _, _, official_events = await send_message(
        harness,
        str(created_official["id"]),
        "你可以帮我做什么",
        extra={"model_source": "official"},
    )
    assert status == 200
    official_done = one_event(official_events, "done")
    assert official_done["model_source"] == "official"
    assert official_done["model"] == harness.settings.assistant_llm_model

    # 删除分配的自定义模型却指定 custom 时降级为模型不可用兜底，而不是静默改用平台模型
    cleared = await harness.client.delete(
        f"/api/v1/me/models/{saved_model.json()['id']}",
        headers=harness.student_auth,
    )
    assert cleared.status_code == 204, cleared.text
    created_missing = await create_conversation(harness)
    status, _, _, missing_events = await send_message(
        harness,
        str(created_missing["id"]),
        "你可以帮我做什么",
        extra={"model_source": "custom"},
    )
    assert status == 200
    missing_done = one_event(missing_events, "done")
    assert missing_done["degraded"] is True


@pytest.mark.asyncio
async def test_attachment_parsing_runs_off_the_event_loop_with_limits(
    assistant_api: AssistantHarness,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = assistant_api
    document = pymupdf.open()
    for index in range(3):
        page = document.new_page()
        page.insert_text((72, 72), f"for loop page {index + 1}")
    pdf_bytes = document.tobytes()
    document.close()

    worker_threads: list[int] = []
    real_parse = assistant_service_module.parse_document

    def recording_parse(
        media: MediaType, content: bytes, **kwargs: int | None
    ) -> tuple[object, ...]:
        worker_threads.append(threading.get_ident())
        assert kwargs == {
            "max_pages": MAX_ATTACHMENT_PAGES,
            "max_chars": MAX_ATTACHMENT_PARSED_CHARS,
        }
        return real_parse(media, content, **kwargs)

    monkeypatch.setattr(assistant_service_module, "parse_document", recording_parse)
    loop_thread = threading.get_ident()

    response = await harness.client.post(
        "/api/v1/assistant/attachments",
        headers=harness.student_auth,
        files={"file": ("notes.pdf", pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    attachment = response.json()
    assert attachment["media_type"] == "application/pdf"
    assert "for loop page" in attachment["preview"]
    assert worker_threads
    assert loop_thread not in worker_threads


@pytest.mark.asyncio
async def test_assistant_streams_answer_in_chunks_with_stage(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])
    status, headers, body, events = await send_message(
        harness, conversation_id, "你可以帮我做什么"
    )
    assert status == 200
    assert headers["content-type"].startswith("text/event-stream")
    kinds = [kind for kind, _ in events]
    assert kinds[0] == "stage"
    assert kinds[-1] == "done"
    deltas = event_of(events, "message_delta")
    assert len(deltas) > 5
    assert all(len(str(item["delta"])) <= 6 for item in deltas)
    text = "".join(str(item["delta"]) for item in deltas)
    assert "## 我可以帮你" in text
    message_ids = {str(item["message_id"]) for item in deltas}
    done = one_event(events, "done")
    assert message_ids == {done["message_id"]}
    assert done["message_status"] == "complete"
    stages = [item["stage"] for item in event_of(events, "stage")]
    assert stages == ["understanding"]
    labels = [item["label"] for item in event_of(events, "stage")]
    assert labels == ["正在理解问题"]

    detail = await harness.client.get(
        f"/api/v1/assistant/conversations/{conversation_id}",
        headers=harness.student_auth,
    )
    assert detail.status_code == 200, detail.text
    assistant_messages = [
        message
        for message in detail.json()["messages"]
        if message["role"] == "assistant"
    ]
    assert len(assistant_messages) == 1
    assert assistant_messages[0]["id"] == done["message_id"]
    assert assistant_messages[0]["content"] == text
    assert assistant_messages[0]["status"] == "complete"


@pytest.mark.asyncio
async def test_assistant_stage_sequence_for_tool_question(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    status, _, _, events = await send_message(
        harness, str(created["id"]), "查一下我的学情"
    )
    assert status == 200
    kinds = [kind for kind, _ in events]
    stages = [item["stage"] for item in event_of(events, "stage")]
    assert stages[0] == "understanding"
    assert "querying" in stages
    assert stages[-1] == "composing"
    tool_index = kinds.index("tool_call")
    first_delta = kinds.index("message_delta")
    assert tool_index < first_delta
    assert kinds.index("stage") < tool_index
    assert event_of(events, "message_delta")[0]["delta"]
    tool = one_event(events, "tool_call")
    assert tool["tool"] == "query_learning_state"
    done = one_event(events, "done")
    assert done["message_status"] == "complete"


@pytest.mark.asyncio
async def test_assistant_stop_mid_stream_persists_stopped_message(
    assistant_api: AssistantHarness,
) -> None:
    import asyncio

    from app.application.assistant_service import AssistantService

    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = UUID(str(created["id"]))
    service = AssistantService(
        settings=harness.settings, sessions=harness.sessions
    )
    stream = await service.send_message(
        user_id=harness.scope.student,
        conversation_id=conversation_id,
        content="你可以帮我做什么",
    )
    text_parts: list[str] = []
    async for event in stream:
        if event["event"] == "message_delta":
            text_parts.append(str(event["data"]["delta"]))
            if len(text_parts) >= 2:
                break
    await stream.aclose()
    await asyncio.sleep(0)

    detail = await harness.client.get(
        f"/api/v1/assistant/conversations/{conversation_id}",
        headers=harness.student_auth,
    )
    assert detail.status_code == 200, detail.text
    messages = detail.json()["messages"]
    assert [item["role"] for item in messages] == ["user", "assistant"]
    assistant = messages[1]
    assert assistant["status"] == "stopped"
    assert assistant["content"] == "".join(text_parts)
    assert 0 < len(assistant["content"]) < 120
    assert detail.json()["turn_count"] == 1


@pytest.mark.asyncio
async def test_assistant_regenerate_replaces_last_assistant_message(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])
    status, _, _, _ = await send_message(
        harness, conversation_id, "你可以帮我做什么"
    )
    assert status == 200
    detail = await harness.client.get(
        f"/api/v1/assistant/conversations/{conversation_id}",
        headers=harness.student_auth,
    )
    first = detail.json()["messages"][1]
    assert first["role"] == "assistant"

    async with harness.client.stream(
        "POST",
        f"/api/v1/assistant/conversations/{conversation_id}/messages/{first['id']}/regenerate",
        headers=harness.student_auth,
        json={},
    ) as response:
        body = (await response.aread()).decode("utf-8")
        assert response.status_code == 200, body
    events = parse_sse(body)
    done = one_event(events, "done")
    assert done["message_id"] == first["id"]
    assert done["turn"] == 1
    assert done["max_turns"] == harness.settings.assistant_max_turns
    deltas = event_of(events, "message_delta")
    assert len(deltas) > 5
    text = "".join(str(item["delta"]) for item in deltas)
    assert "## 我可以帮你" in text

    after = await harness.client.get(
        f"/api/v1/assistant/conversations/{conversation_id}",
        headers=harness.student_auth,
    )
    payload = after.json()
    assert payload["turn_count"] == 1
    assert [item["role"] for item in payload["messages"]] == [
        "user",
        "assistant",
    ]
    assert payload["messages"][1]["id"] == first["id"]
    assert payload["messages"][1]["content"] == text
    assert payload["messages"][1]["status"] == "complete"
    assert payload["messages"][1]["model"] == "deepseek-flash"
    assert payload["messages"][1]["created_at"] != first["created_at"]
    assert payload["messages"][0]["id"] == detail.json()["messages"][0]["id"]


@pytest.mark.asyncio
async def test_assistant_regenerate_rejects_non_last_and_other_users(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])
    await send_message(harness, conversation_id, "你可以帮我做什么")
    await send_message(harness, conversation_id, "帮我制定一周学习计划")
    detail = await harness.client.get(
        f"/api/v1/assistant/conversations/{conversation_id}",
        headers=harness.student_auth,
    )
    assistant_messages = [
        item
        for item in detail.json()["messages"]
        if item["role"] == "assistant"
    ]
    assert len(assistant_messages) == 2
    first_id = assistant_messages[0]["id"]
    response = await harness.client.post(
        f"/api/v1/assistant/conversations/{conversation_id}/messages/{first_id}/regenerate",
        headers=harness.student_auth,
        json={},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "ASSISTANT_REGENERATE_UNSUPPORTED"

    last_id = assistant_messages[-1]["id"]
    other = await harness.client.post(
        f"/api/v1/assistant/conversations/{conversation_id}/messages/{last_id}/regenerate",
        headers=harness.other_auth,
        json={},
    )
    assert other.status_code == 404
    anonymous = await harness.client.post(
        f"/api/v1/assistant/conversations/{conversation_id}/messages/{last_id}/regenerate",
        json={},
    )
    assert anonymous.status_code == 401

@pytest.mark.asyncio
async def test_context_summary_covers_messages_outside_recent_window(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])
    # 预置 20 条历史（10 轮）：最近窗口只取 16 条，窗口外 seq 1—4 应被摘要覆盖
    await seed_early_history(harness, conversation_id, message_count=20)
    status, _, _, events = await send_message(harness, conversation_id, "查一下我的学情")
    assert status == 200
    done = one_event(events, "done")
    assert done["status"] == "active"
    assert done["turn"] == 2
    async with harness.sessions() as session:
        row = await session.get(AssistantConversationRecord, UUID(conversation_id))
        assert row is not None
        assert row.context_summary is not None
        assert row.context_summary.startswith("会话纪要：")
        assert "已整理 2 条早期用户消息" in row.context_summary
        assert len(row.context_summary) <= 800
        assert row.context_summary_through_seq == 4
    usage = await count_rows(
        harness,
        select(func.count())
        .select_from(ModelUsageRecord)
        .where(ModelUsageRecord.feature == "assistant"),
    )
    # 摘要 1 次 + 学情工具轮 2 次模型调用
    assert usage == 3
    detail = await harness.client.get(
        f"/api/v1/assistant/conversations/{conversation_id}",
        headers=harness.student_auth,
    )
    assert detail.status_code == 200
    assert detail.json()["turn_count"] == 2


@pytest.mark.asyncio
async def test_context_summary_waits_for_enough_pending_messages(
    assistant_api: AssistantHarness,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])
    # 22 条历史：窗口为 seq 7—22，窗口外 seq 1—6；已摘要到 4，只剩 2 条未摘要（< 4 条阈值）
    await seed_early_history(
        harness,
        conversation_id,
        message_count=22,
        summary="已有摘要",
        through_seq=4,
    )
    status, _, _, events = await send_message(harness, conversation_id, "查一下我的学情")
    assert status == 200
    assert one_event(events, "done")["status"] == "active"
    async with harness.sessions() as session:
        row = await session.get(AssistantConversationRecord, UUID(conversation_id))
        assert row is not None
        assert row.context_summary == "已有摘要"
        assert row.context_summary_through_seq == 4
    usage = await count_rows(
        harness,
        select(func.count())
        .select_from(ModelUsageRecord)
        .where(ModelUsageRecord.feature == "assistant"),
    )
    # 未触发摘要调用，只有学情工具轮 2 次模型调用
    assert usage == 2


@pytest.mark.asyncio
async def test_context_summary_failure_does_not_block_reply(
    assistant_api: AssistantHarness,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = assistant_api
    created = await create_conversation(harness)
    conversation_id = str(created["id"])
    await seed_early_history(harness, conversation_id, message_count=20)
    original_chat = DeterministicLlmProvider.chat

    async def failing_chat(self, *, feature, **kwargs):
        if feature == "assistant_summary":
            raise LlmServiceError("summary unavailable", input_tokens=11)
        return await original_chat(self, feature=feature, **kwargs)

    monkeypatch.setattr(DeterministicLlmProvider, "chat", failing_chat)
    status, _, _, events = await send_message(harness, conversation_id, "查一下我的学情")
    assert status == 200
    done = one_event(events, "done")
    assert done["status"] == "active"
    assert message_text(events).strip() != ""
    async with harness.sessions() as session:
        row = await session.get(AssistantConversationRecord, UUID(conversation_id))
        assert row is not None
        assert row.context_summary is None
        assert row.context_summary_through_seq == 0
        failed = await session.scalar(
            select(ModelUsageRecord).where(ModelUsageRecord.status == "failed")
        )
        assert failed is not None
        assert failed.feature == "assistant"
        assert failed.input_tokens == 11
