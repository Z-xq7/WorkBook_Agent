"""题内三级提示与追问 HTTP 接口集成测试。"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select, text, update

from app.core.config import Settings
from app.core.security import PasswordHasher
from app.domain.assistant import PROTECTION_MESSAGE
from app.domain.tutor import HINT_LEVEL_NAMES
from app.infrastructure.assistant_models import AiResponseCacheRecord
from app.infrastructure.db import UserRecord
from app.infrastructure.deterministic_embeddings import DeterministicEmbeddingProvider
from app.infrastructure.generation_models import ModelUsageRecord
from app.infrastructure.knowledge_base_models import (
    DocumentChunkKnowledgePointRecord,
    DocumentChunkRecord,
    KnowledgeDocumentRecord,
)
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.model_crypto import encrypt_api_key
from app.infrastructure.model_settings_models import (
    UserModelAssignmentRecord,
    UserModelRecord,
)
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.tutor_models import QuestionTutorTurnRecord
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "tutor integration password"
ENCRYPTION_KEY = "tutor-integration-encryption-key-32b"
ANSWER_MARKER = "独特正确答案标记TUTORANS"
ANALYSIS_MARKER = "独特解析标记TUTOREXP"
EVIDENCE_TEXT = "for 循环会按顺序遍历可迭代对象中的元素。"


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
class TutorScope:
    student: UUID
    other: UUID
    subject: UUID
    chapter: UUID
    kp: UUID
    questions: dict[str, UUID]
    ongoing_exercise: UUID
    explain_exercise: UUID
    abandoned_exercise: UUID


@dataclass(frozen=True)
class TutorHarness:
    client: httpx.AsyncClient
    app: object
    settings: Settings
    scope: TutorScope
    student_auth: dict[str, str]
    other_auth: dict[str, str]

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


def _snapshot(stem: str, index: int) -> dict[str, object]:
    return {
        "type": "single_choice",
        "stem": stem,
        "options": _options(),
        "answer": {"correct_keys": ["A"], "marker": ANSWER_MARKER},
        "analysis": f"{ANALYSIS_MARKER} 第 {index} 题解析",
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


async def _hint(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    question_id: UUID,
    exercise_id: UUID,
    level: int | None = None,
) -> httpx.Response:
    payload: dict[str, object] = {"exercise_id": str(exercise_id)}
    if level is not None:
        payload["level"] = level
    return await client.post(
        f"/api/v1/questions/{question_id}/hint",
        headers=auth,
        json=payload,
    )


async def _ask(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    question_id: UUID,
    exercise_id: UUID,
    content: str,
) -> httpx.Response:
    return await client.post(
        f"/api/v1/questions/{question_id}/ask",
        headers=auth,
        json={"exercise_id": str(exercise_id), "content": content},
    )


async def _state(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    exercise_id: UUID,
    question_id: UUID,
) -> httpx.Response:
    return await client.get(
        f"/api/v1/exercises/{exercise_id}/tutor",
        headers=auth,
        params={"question_id": str(question_id)},
    )


@pytest.fixture
async def tutor_api(
    empty_test_database: None,
    test_database_url: str,
    tmp_path: Path,
) -> AsyncIterator[TutorHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={
            "database_url": test_database_url,
            "storage_root": tmp_path / "storage",
            "llm_provider": "deterministic_fake",
            "embedding_provider": "deterministic_fake",
            "model_settings_encryption_key": None,
            "jwt_secret": ENCRYPTION_KEY,
            "tutor_exercise_limit": 10,
            "tutor_followup_limit": 5,
        }
    )
    app = create_app(settings)
    student, other = uuid4(), uuid4()
    subject, chapter, kp = uuid4(), uuid4(), uuid4()
    questions = {
        "ongoing_a": uuid4(),
        "ongoing_b": uuid4(),
        "explain": uuid4(),
        "unrelated": uuid4(),
    }
    ongoing_exercise = uuid4()
    explain_exercise = uuid4()
    abandoned_exercise = uuid4()
    now = datetime.now(UTC)
    password_hash = PasswordHasher().hash(PASSWORD)
    embedder = DeterministicEmbeddingProvider(settings)
    chunk_vector = (
        await embedder.embed_texts([EVIDENCE_TEXT])
    ).vectors[0]
    document_id, chunk_id = uuid4(), uuid4()
    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=student,
                    login="tutor-student@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                UserRecord(
                    id=other,
                    login="tutor-other@example.com",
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
        session.add(
            KnowledgePointRecord(
                id=kp,
                subject_id=subject,
                chapter_id=chapter,
                code="loops.for",
                name="for 循环",
                description=None,
                reference_difficulty="basic",
                bloom_levels=["understand", "apply"],
                sort_order=0,
                is_active=True,
            )
        )
        await session.flush()
        for index, (key, question_id) in enumerate(questions.items()):
            stem = f"题内提示测试题 {key} {index}"
            session.add(
                QuestionRecord(
                    id=question_id,
                    subject_id=subject,
                    type="single_choice",
                    stem=stem,
                    normalized_stem_hash=hashlib.sha256(
                        stem.encode("utf-8")
                    ).hexdigest(),
                    options=_options(),
                    answer={"correct_keys": ["A"], "marker": ANSWER_MARKER},
                    analysis=f"{ANALYSIS_MARKER} 第 {index} 题解析",
                    error_cause_hint="概念理解",
                    difficulty="basic",
                    bloom_level="understand",
                    self_assessed_difficulty="basic",
                    payload={},
                    owner_id=student,
                    visibility="public",
                    source="ai",
                    source_model="deepseek-flash",
                    quality_score=Decimal("4.50"),
                    quality_detail={},
                    status="active",
                    version=1,
                    embedding=None,
                    embedding_model=None,
                    embedding_dimension=None,
                    is_deleted=False,
                    created_by=student,
                    created_at=now,
                    updated_at=now,
                )
            )
        await session.flush()
        for question_id in questions.values():
            session.add(
                QuestionKnowledgePointRecord(
                    question_id=question_id,
                    knowledge_point_id=kp,
                    subject_id=subject,
                    is_primary=True,
                )
            )
        session.add(
            KnowledgeDocumentRecord(
                id=document_id,
                subject_id=subject,
                chapter_id=chapter,
                title="循环结构讲义",
                original_filename="loops.pdf",
                media_type="application/pdf",
                file_size=100,
                sha256=hashlib.sha256(EVIDENCE_TEXT.encode("utf-8")).hexdigest(),
                storage_key=f"documents/{document_id}/source.pdf",
                status="ready",
                parser_version="v1",
                embedding_model=settings.embedding_model,
                embedding_dimension=settings.embedding_dimension,
                chunk_count=1,
                quarantined_count=0,
                uploaded_by=student,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            DocumentChunkRecord(
                id=chunk_id,
                document_id=document_id,
                subject_id=subject,
                chapter_id=chapter,
                sequence=1,
                content=EVIDENCE_TEXT,
                page_start=3,
                page_end=3,
                char_start=0,
                char_end=len(EVIDENCE_TEXT),
                content_hash=hashlib.sha256(
                    EVIDENCE_TEXT.encode("utf-8")
                ).hexdigest(),
                metadata_json={},
                is_quarantined=False,
                embedding=list(chunk_vector),
            )
        )
        await session.flush()
        session.add(
            DocumentChunkKnowledgePointRecord(
                chunk_id=chunk_id,
                knowledge_point_id=kp,
                subject_id=subject,
            )
        )
        for exercise_id, status in (
            (ongoing_exercise, "ongoing"),
            (explain_exercise, "submitted"),
            (abandoned_exercise, "abandoned"),
        ):
            session.add(
                ExerciseRecord(
                    id=exercise_id,
                    user_id=student,
                    subject_id=subject,
                    source="generation",
                    params_snapshot={},
                    status=status,
                    total_count=2 if exercise_id == ongoing_exercise else 1,
                    kp_scope_hash=None,
                    correct_count=None,
                    started_at=now,
                    submitted_at=now if status == "submitted" else None,
                    offline_mode=False,
                    created_at=now,
                    updated_at=now,
                )
            )
        await session.flush()
        session.add_all(
            [
                ExerciseItemRecord(
                    id=uuid4(),
                    exercise_id=ongoing_exercise,
                    question_id=questions["ongoing_a"],
                    snapshot=_snapshot("题内提示测试题 ongoing_a 0", 0),
                    seq=1,
                    answer=None,
                    is_correct=None,
                    error_cause=None,
                    duration_ms=None,
                ),
                ExerciseItemRecord(
                    id=uuid4(),
                    exercise_id=ongoing_exercise,
                    question_id=questions["ongoing_b"],
                    snapshot=_snapshot("题内提示测试题 ongoing_b 1", 1),
                    seq=2,
                    answer=None,
                    is_correct=None,
                    error_cause=None,
                    duration_ms=None,
                ),
                ExerciseItemRecord(
                    id=uuid4(),
                    exercise_id=explain_exercise,
                    question_id=questions["explain"],
                    snapshot=_snapshot("题内提示测试题 explain 2", 2),
                    seq=1,
                    answer=None,
                    is_correct=None,
                    error_cause=None,
                    duration_ms=None,
                ),
            ]
        )
        await session.commit()
    scope = TutorScope(
        student=student,
        other=other,
        subject=subject,
        chapter=chapter,
        kp=kp,
        questions=questions,
        ongoing_exercise=ongoing_exercise,
        explain_exercise=explain_exercise,
        abandoned_exercise=abandoned_exercise,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        student_auth = await _sign_in(client, "tutor-student@example.com")
        other_auth = await _sign_in(client, "tutor-other@example.com")
        yield TutorHarness(
            client=client,
            app=app,
            settings=settings,
            scope=scope,
            student_auth=student_auth,
            other_auth=other_auth,
        )
    await app.state.engine.dispose()


async def _turn_count(harness: TutorHarness, exercise_id: UUID) -> int:
    async with harness.sessions() as session:
        return int(
            await session.scalar(
                select(func.count())
                .select_from(QuestionTutorTurnRecord)
                .where(QuestionTutorTurnRecord.exercise_id == exercise_id)
            )
            or 0
        )


async def _usage_count(harness: TutorHarness, feature: str = "tutor") -> int:
    async with harness.sessions() as session:
        return int(
            await session.scalar(
                select(func.count())
                .select_from(ModelUsageRecord)
                .where(ModelUsageRecord.feature == feature)
            )
            or 0
        )


@pytest.mark.asyncio
async def test_tutor_ownership_modes_and_validation(tutor_api: TutorHarness) -> None:
    harness = tutor_api
    scope = harness.scope
    qid = scope.questions["ongoing_a"]

    unauth = await harness.client.get(
        f"/api/v1/exercises/{scope.ongoing_exercise}/tutor",
        params={"question_id": str(qid)},
    )
    assert unauth.status_code == 401

    foreign = await _state(
        harness.client,
        harness.other_auth,
        scope.ongoing_exercise,
        qid,
    )
    assert foreign.status_code == 404
    assert foreign.json()["code"] == "EXERCISE_NOT_FOUND"

    foreign_hint = await _hint(
        harness.client,
        harness.other_auth,
        qid,
        scope.ongoing_exercise,
    )
    assert foreign_hint.status_code == 404
    assert foreign_hint.json()["code"] == "EXERCISE_NOT_FOUND"

    wrong_question = await _state(
        harness.client,
        harness.student_auth,
        scope.ongoing_exercise,
        scope.questions["unrelated"],
    )
    assert wrong_question.status_code == 404
    assert wrong_question.json()["code"] == "TUTOR_QUESTION_NOT_FOUND"

    abandoned = await _hint(
        harness.client,
        harness.student_auth,
        qid,
        scope.abandoned_exercise,
    )
    assert abandoned.status_code == 409
    assert abandoned.json()["code"] == "TUTOR_NOT_AVAILABLE"

    preparing_exercise = uuid4()
    now = datetime.now(UTC)
    async with harness.sessions() as session, session.begin():
        session.add(
            ExerciseRecord(
                id=preparing_exercise,
                user_id=scope.student,
                subject_id=scope.subject,
                source="generation",
                params_snapshot={},
                status="preparing",
                total_count=0,
                kp_scope_hash=None,
                correct_count=None,
                started_at=now,
                submitted_at=None,
                offline_mode=False,
                created_at=now,
                updated_at=now,
            )
        )
    preparing_state = await _state(
        harness.client,
        harness.student_auth,
        preparing_exercise,
        qid,
    )
    assert preparing_state.status_code == 409
    assert preparing_state.json()["code"] == "TUTOR_NOT_AVAILABLE"
    preparing_ask = await _ask(
        harness.client,
        harness.student_auth,
        qid,
        preparing_exercise,
        "还能追问吗",
    )
    assert preparing_ask.status_code == 409
    assert preparing_ask.json()["code"] == "TUTOR_NOT_AVAILABLE"

    # 进行中练习：mode=hint，初始状态完整
    state = await _state(
        harness.client,
        harness.student_auth,
        scope.ongoing_exercise,
        qid,
    )
    assert state.status_code == 200, state.text
    body = state.json()
    assert body["mode"] == "hint"
    assert body["mode_label"] == "渐进提示"
    assert body["unlocked_level"] == 0
    assert body["next_hint_level"] == 1
    assert body["can_request_hint"] is True
    assert body["can_request_explain"] is False
    assert body["can_ask"] is False
    assert body["usage"] == {"used": 0, "limit": 10, "remaining": 10}
    assert body["followup_used"] == 0
    assert body["followup_limit"] == 5
    assert body["hints"] == []
    assert body["explain"] is None
    assert body["ai_notice"] == "内容由 AI 生成，仅用于学习参考。"

    # 已提交练习：mode=explain
    submitted_state = await _state(
        harness.client,
        harness.student_auth,
        scope.explain_exercise,
        scope.questions["explain"],
    )
    assert submitted_state.status_code == 200
    submitted_body = submitted_state.json()
    assert submitted_body["mode"] == "explain"
    assert submitted_body["mode_label"] == "完整讲解"
    assert submitted_body["can_request_explain"] is True
    assert submitted_body["can_request_hint"] is False
    assert submitted_body["explain"] is None

    # 请求体校验
    for payload in (
        {},
        {"exercise_id": str(scope.ongoing_exercise), "level": 0},
        {"exercise_id": str(scope.ongoing_exercise), "level": 4},
        {"exercise_id": str(scope.ongoing_exercise), "level": "1"},
        {"exercise_id": str(scope.ongoing_exercise), "unknown": 1},
    ):
        response = await harness.client.post(
            f"/api/v1/questions/{qid}/hint",
            headers=harness.student_auth,
            json=payload,
        )
        assert response.status_code == 422, payload
        assert response.json()["code"] == "VALIDATION_ERROR"
    for content in ("", "   ", "字" * 201):
        response = await _ask(
            harness.client,
            harness.student_auth,
            qid,
            scope.ongoing_exercise,
            content,
        )
        assert response.status_code == 422, content
        assert response.json()["code"] == "VALIDATION_ERROR"

    # 首尾空白不计入 200 字上限：去空白后正文 200 字应通过校验（随后因未解锁提示被拒绝）
    boundary = await _ask(
        harness.client,
        harness.student_auth,
        qid,
        scope.ongoing_exercise,
        f" {'字' * 200} ",
    )
    assert boundary.status_code == 409
    assert boundary.json()["code"] == "TUTOR_ASK_LOCKED"


@pytest.mark.asyncio
async def test_progressive_hints_answer_ethics_and_ask_limits(
    tutor_api: TutorHarness,
) -> None:
    harness = tutor_api
    scope = harness.scope
    qid = scope.questions["ongoing_a"]
    exercise_id = scope.ongoing_exercise

    ask_locked = await _ask(
        harness.client, harness.student_auth, qid, exercise_id, "举个例子"
    )
    assert ask_locked.status_code == 409
    assert ask_locked.json()["code"] == "TUTOR_ASK_LOCKED"

    # 跳级被拒绝
    locked = await _hint(
        harness.client, harness.student_auth, qid, exercise_id, level=2
    )
    assert locked.status_code == 409
    assert locked.json()["code"] == "TUTOR_HINT_LOCKED"

    first = await _hint(harness.client, harness.student_auth, qid, exercise_id)
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert first_body["mode"] == "hint"
    assert first_body["kind"] == "hint"
    assert first_body["level"] == 1
    assert first_body["level_name"] == HINT_LEVEL_NAMES[1]
    assert first_body["cached"] is False
    assert first_body["usage"] == {"used": 1, "limit": 10, "remaining": 9}
    assert first_body["followup"] == {"used": 0, "limit": 5, "remaining": 5}
    assert "方向引导" in first_body["content"]
    assert ANSWER_MARKER not in first.text
    assert ANALYSIS_MARKER not in first.text
    assert "【参考答案】" not in first.text
    assert "【解析】" not in first.text
    assert first_body["evidence"], "应返回 RAG 证据"
    assert first_body["evidence"][0]["document_title"] == "循环结构讲义"
    assert first_body["evidence"][0]["page"] == 3
    assert first_body["evidence"][0]["snippet"] == EVIDENCE_TEXT

    # 重复请求已有层级：复用，不扣次、不调用模型
    usage_before = await _usage_count(harness)
    reused = await _hint(
        harness.client, harness.student_auth, qid, exercise_id, level=1
    )
    assert reused.status_code == 200
    reused_body = reused.json()
    assert reused_body["cached"] is True
    assert reused_body["content"] == first_body["content"]
    assert reused_body["usage"] == first_body["usage"]
    assert await _usage_count(harness) == usage_before
    assert await _turn_count(harness, exercise_id) == 1

    second = await _hint(harness.client, harness.student_auth, qid, exercise_id)
    assert second.status_code == 200
    second_body = second.json()
    assert second_body["level"] == 2
    assert second_body["level_name"] == HINT_LEVEL_NAMES[2]
    assert second_body["usage"]["used"] == 2
    assert second_body["content"] != first_body["content"]
    assert ANSWER_MARKER not in second.text
    assert ANALYSIS_MARKER not in second.text

    third = await _hint(
        harness.client, harness.student_auth, qid, exercise_id, level=3
    )
    assert third.status_code == 200
    third_body = third.json()
    assert third_body["level"] == 3
    assert third_body["usage"]["used"] == 3
    assert ANSWER_MARKER not in third.text
    assert ANALYSIS_MARKER not in third.text

    exhausted = await _hint(
        harness.client, harness.student_auth, qid, exercise_id
    )
    assert exhausted.status_code == 409
    assert exhausted.json()["code"] == "TUTOR_HINT_LEVEL_EXHAUSTED"

    # 追问：5 轮上限与内容不泄露答案
    for turn in range(1, 6):
        response = await _ask(
            harness.client,
            harness.student_auth,
            qid,
            exercise_id,
            f"第 {turn} 个追问：这一步为什么？",
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["mode"] == "hint"
        assert body["turn"] == turn
        assert body["followup"] == {
            "used": turn,
            "limit": 5,
            "remaining": 5 - turn,
        }
        assert body["usage"]["used"] == 3 + turn
        assert ANSWER_MARKER not in response.text
        assert ANALYSIS_MARKER not in response.text
        assert body["evidence"]

    sixth = await _ask(
        harness.client,
        harness.student_auth,
        qid,
        exercise_id,
        "还能再追问吗",
    )
    assert sixth.status_code == 409
    assert sixth.json()["code"] == "TUTOR_FOLLOWUP_LIMIT_REACHED"

    # 状态接口返回已解锁提示、追问历史与计数
    state = await _state(
        harness.client, harness.student_auth, exercise_id, qid
    )
    assert state.status_code == 200
    state_body = state.json()
    assert state_body["unlocked_level"] == 3
    assert state_body["next_hint_level"] is None
    assert [item["level"] for item in state_body["hints"]] == [1, 2, 3]
    assert all(item["cached"] is True for item in state_body["hints"])
    assert len(state_body["followups"]) == 5
    assert state_body["followup_used"] == 5
    assert state_body["usage"] == {"used": 8, "limit": 10, "remaining": 2}
    assert state_body["can_ask"] is False
    assert state_body["can_request_hint"] is False

    # 落库的提示与追问记录不含答案/解析标记
    async with harness.sessions() as session:
        rows = list(
            await session.scalars(
                select(QuestionTutorTurnRecord).where(
                    QuestionTutorTurnRecord.exercise_id == exercise_id
                )
            )
        )
        assert len(rows) == 8
        for row in rows:
            assert ANSWER_MARKER not in row.assistant_content
            assert ANALYSIS_MARKER not in row.assistant_content


@pytest.mark.asyncio
async def test_exercise_limit_and_submitted_explain(
    tutor_api: TutorHarness,
) -> None:
    harness = tutor_api
    scope = harness.scope
    exercise_id = scope.ongoing_exercise
    qa = scope.questions["ongoing_a"]
    qb = scope.questions["ongoing_b"]

    # qa 用掉 8 次（3 提示 + 5 追问）
    for _ in range(3):
        response = await _hint(harness.client, harness.student_auth, qa, exercise_id)
        assert response.status_code == 200
    for index in range(5):
        response = await _ask(
            harness.client, harness.student_auth, qa, exercise_id, f"追问 {index}"
        )
        assert response.status_code == 200

    # qb 用到第 10 次上限
    for _ in range(2):
        response = await _hint(harness.client, harness.student_auth, qb, exercise_id)
        assert response.status_code == 200, response.text
    over = await _hint(harness.client, harness.student_auth, qb, exercise_id)
    assert over.status_code == 429
    assert over.json()["code"] == "TUTOR_LIMIT_REACHED"
    assert "上限 10 次" in over.json()["message"]
    over_ask = await _ask(
        harness.client, harness.student_auth, qb, exercise_id, "再追问"
    )
    assert over_ask.status_code == 429
    assert over_ask.json()["code"] == "TUTOR_LIMIT_REACHED"

    # 已提交练习：完整讲解含答案与解析，再次查看复用不扣次
    explain_q = scope.questions["explain"]
    explain_exercise = scope.explain_exercise
    hints_before = await _turn_count(harness, explain_exercise)
    evidence_before = await _state(
        harness.client, harness.student_auth, explain_exercise, explain_q
    )
    assert evidence_before.json()["can_request_explain"] is True

    explain = await _hint(
        harness.client, harness.student_auth, explain_q, explain_exercise
    )
    assert explain.status_code == 200, explain.text
    explain_body = explain.json()
    assert explain_body["mode"] == "explain"
    assert explain_body["kind"] == "explain"
    assert explain_body["level"] == 1
    assert explain_body["level_name"] == "完整讲解"
    assert explain_body["cached"] is False
    assert ANSWER_MARKER in explain_body["content"]
    assert ANALYSIS_MARKER in explain_body["content"]
    assert explain_body["usage"] == {"used": 1, "limit": 10, "remaining": 9}
    assert explain_body["followup"] == {"used": 0, "limit": 5, "remaining": 5}

    usage_before = await _usage_count(harness)
    again = await _hint(
        harness.client, harness.student_auth, explain_q, explain_exercise
    )
    assert again.status_code == 200
    again_body = again.json()
    assert again_body["cached"] is True
    assert again_body["content"] == explain_body["content"]
    assert again_body["usage"] == explain_body["usage"]
    assert await _usage_count(harness) == usage_before
    assert await _turn_count(harness, explain_exercise) == hints_before + 1

    explain_ask = await _ask(
        harness.client,
        harness.student_auth,
        explain_q,
        explain_exercise,
        "再讲一遍这一步",
    )
    assert explain_ask.status_code == 200, explain_ask.text
    ask_body = explain_ask.json()
    assert ask_body["mode"] == "explain"
    assert ask_body["turn"] == 1
    assert ANSWER_MARKER in ask_body["content"]
    assert ask_body["usage"] == {"used": 2, "limit": 10, "remaining": 8}

    state = await _state(
        harness.client, harness.student_auth, explain_exercise, explain_q
    )
    state_body = state.json()
    assert state_body["mode"] == "explain"
    assert state_body["explain"]["content"] == explain_body["content"]
    assert state_body["can_request_explain"] is False
    assert len(state_body["followups"]) == 1
    assert state_body["followups"][0]["mode"] == "explain"


@pytest.mark.asyncio
async def test_cache_reuse_across_exercises_and_question_version(
    tutor_api: TutorHarness,
) -> None:
    harness = tutor_api
    scope = harness.scope
    qid = scope.questions["ongoing_a"]
    second_exercise = uuid4()
    third_exercise = uuid4()
    now = datetime.now(UTC)
    async with harness.sessions() as session:
        for exercise_id in (second_exercise, third_exercise):
            session.add(
                ExerciseRecord(
                    id=exercise_id,
                    user_id=scope.student,
                    subject_id=scope.subject,
                    source="generation",
                    params_snapshot={},
                    status="ongoing",
                    total_count=1,
                    kp_scope_hash=None,
                    correct_count=None,
                    started_at=now,
                    submitted_at=None,
                    offline_mode=False,
                    created_at=now,
                    updated_at=now,
                )
            )
        await session.flush()
        for exercise_id in (second_exercise, third_exercise):
            session.add(
                ExerciseItemRecord(
                    id=uuid4(),
                    exercise_id=exercise_id,
                    question_id=qid,
                    snapshot=_snapshot("题内提示测试题 ongoing_a 0", 0),
                    seq=1,
                    answer=None,
                    is_correct=None,
                    error_cause=None,
                    duration_ms=None,
                )
            )
        await session.commit()

    first = await _hint(
        harness.client, harness.student_auth, qid, scope.ongoing_exercise
    )
    assert first.status_code == 200 and first.json()["cached"] is False
    usage_after_first = await _usage_count(harness)

    # 同用户另一练习同题同版本同层级：命中 ai_response_cache，不新增模型用量
    second = await _hint(
        harness.client, harness.student_auth, qid, second_exercise
    )
    assert second.status_code == 200, second.text
    second_body = second.json()
    assert second_body["cached"] is True
    assert second_body["content"] == first.json()["content"]
    assert second_body["usage"] == {"used": 1, "limit": 10, "remaining": 9}
    assert await _usage_count(harness) == usage_after_first
    async with harness.sessions() as session:
        cache_rows = list(
            await session.scalars(
                select(AiResponseCacheRecord).where(
                    AiResponseCacheRecord.question_id == qid
                )
            )
        )
        assert len(cache_rows) == 1
        assert cache_rows[0].kind == "hint"
        assert cache_rows[0].level == 1

    # 题目版本升级后缓存不复用
    async with harness.sessions() as session:
        await session.execute(
            update(QuestionRecord)
            .where(QuestionRecord.id == qid)
            .values(version=2)
        )
        await session.commit()
    third = await _hint(
        harness.client, harness.student_auth, qid, third_exercise
    )
    assert third.status_code == 200, third.text
    assert third.json()["cached"] is False
    assert await _usage_count(harness) == usage_after_first + 1
    async with harness.sessions() as session:
        versions = list(
            await session.scalars(
                select(AiResponseCacheRecord.question_version).where(
                    AiResponseCacheRecord.question_id == qid
                )
            )
        )
        assert sorted(versions) == [1, 2]


@pytest.mark.asyncio
async def test_tutor_concurrency_busy(tutor_api: TutorHarness) -> None:
    harness = tutor_api
    scope = harness.scope
    lock_value = int.from_bytes(
        hashlib.sha256(
            f"tutor:{scope.student}:{scope.ongoing_exercise}".encode()
        ).digest()[:8],
        "big",
        signed=True,
    )
    async with harness.sessions() as lock_session:
        await lock_session.execute(
            text("SELECT pg_advisory_lock(:lock_key)"),
            {"lock_key": lock_value},
        )
        try:
            busy = await _hint(
                harness.client,
                harness.student_auth,
                scope.questions["ongoing_a"],
                scope.ongoing_exercise,
            )
            assert busy.status_code == 409
            assert busy.json()["code"] == "TUTOR_BUSY"
            busy_ask = await _ask(
                harness.client,
                harness.student_auth,
                scope.questions["ongoing_a"],
                scope.ongoing_exercise,
                "举个例子",
            )
            assert busy_ask.status_code == 409
            assert busy_ask.json()["code"] == "TUTOR_BUSY"
            # 其他用户不受该锁影响
            state = await _state(
                harness.client,
                harness.student_auth,
                scope.ongoing_exercise,
                scope.questions["ongoing_a"],
            )
            assert state.status_code == 200
        finally:
            await lock_session.execute(
                text("SELECT pg_advisory_unlock(:lock_key)"),
                {"lock_key": lock_value},
            )
            await lock_session.rollback()
    assert await _turn_count(harness, scope.ongoing_exercise) == 0


@pytest.mark.asyncio
async def test_tutor_custom_model_and_protection(tutor_api: TutorHarness) -> None:
    harness = tutor_api
    scope = harness.scope
    qid = scope.questions["ongoing_a"]
    exercise_id = scope.ongoing_exercise
    now = datetime.now(UTC)

    # 平台默认模型月度保护：插入官方 tutor 成本达到阈值
    async with harness.sessions() as session, session.begin():
        session.add(
            ModelUsageRecord(
                id=uuid4(),
                user_id=None,
                task_id=None,
                feature="tutor",
                model="deepseek-flash",
                model_source="official",
                input_tokens=1000,
                output_tokens=1000,
                cached_input_tokens=0,
                estimated=False,
                cost_yuan=Decimal("60.000000"),
                latency_ms=10,
                status="success",
                error_code=None,
                created_at=now,
            )
        )
    protected = await _hint(
        harness.client, harness.student_auth, qid, exercise_id
    )
    assert protected.status_code == 429
    assert protected.json()["code"] == "TUTOR_PROTECTION_LIMIT"
    assert protected.json()["message"] == PROTECTION_MESSAGE
    assert protected.json()["details"]["alternatives"] == [
        {"label": "前往模型设置", "path": "/settings/model"}
    ]
    assert await _turn_count(harness, exercise_id) == 0

    # 启用自定义模型后不受平台保护限制，并记录 custom 用量与 0 成本
    async with harness.sessions() as session, session.begin():
        model_id = uuid4()
        session.add(
            UserModelRecord(
                id=model_id,
                user_id=scope.student,
                name="助手模型",
                api_base="https://api.example.com/v1",
                model="custom-tutor-model",
                api_key_ciphertext=encrypt_api_key(
                    harness.settings, "sk-custom"
                ),
                last_tested_at=None,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            UserModelAssignmentRecord(
                user_id=scope.student,
                generation_model_id=None,
                assistant_model_id=model_id,
                updated_at=now,
            )
        )
    allowed = await _hint(
        harness.client, harness.student_auth, qid, exercise_id
    )
    assert allowed.status_code == 200, allowed.text
    async with harness.sessions() as session:
        usages = list(
            await session.scalars(
                select(ModelUsageRecord).where(
                    ModelUsageRecord.feature == "tutor",
                    ModelUsageRecord.user_id == scope.student,
                )
            )
        )
        assert len(usages) == 1
        assert usages[0].model == "custom-tutor-model"
        assert usages[0].model_source == "custom"
        assert float(usages[0].cost_yuan) == 0.0
        turns = list(
            await session.scalars(
                select(QuestionTutorTurnRecord).where(
                    QuestionTutorTurnRecord.exercise_id == exercise_id
                )
            )
        )
        assert turns[0].model == "custom-tutor-model"

    # 自定义配置解密失败：503 中文提示且不扣次
    async with harness.sessions() as session, session.begin():
        await session.execute(
            update(UserModelRecord)
            .where(UserModelRecord.user_id == scope.student)
            .values(api_key_ciphertext=b"broken-cipher")
        )
    broken_qid = scope.questions["ongoing_b"]
    broken = await _hint(
        harness.client, harness.student_auth, broken_qid, exercise_id
    )
    assert broken.status_code == 503
    assert broken.json()["code"] == "TUTOR_MODEL_UNAVAILABLE"
    assert "自定义模型不可用" in broken.json()["message"]
    assert broken.json()["details"]["alternatives"] == [
        {"label": "前往模型设置", "path": "/settings/model"}
    ]
    assert await _turn_count(harness, exercise_id) == 1


@pytest.mark.asyncio
async def test_tutor_model_failure_does_not_consume_limit(
    tutor_api: TutorHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness = tutor_api
    scope = harness.scope
    from app.application import question_tutor_service as service_module

    # 用异常模拟模型解析前的自定义不可用：503 且不落记录
    async def unavailable(**kwargs: object):
        del kwargs
        from app.domain.model_settings import CustomModelUnavailable

        raise CustomModelUnavailable()

    monkeypatch.setattr(service_module, "resolve_assistant_llm", unavailable)
    response = await _hint(
        harness.client,
        harness.student_auth,
        scope.questions["ongoing_a"],
        scope.ongoing_exercise,
    )
    assert response.status_code == 503
    assert response.json()["code"] == "TUTOR_MODEL_UNAVAILABLE"
    assert await _turn_count(harness, scope.ongoing_exercise) == 0


@pytest.mark.asyncio
async def test_tutor_evidence_degraded_when_no_knowledge_point(
    tutor_api: TutorHarness,
) -> None:
    """题目快照考点在当前课程中找不到时降级为空证据但仍可生成提示。"""

    harness = tutor_api
    scope = harness.scope
    qid = scope.questions["ongoing_a"]
    async with harness.sessions() as session, session.begin():
        item = await session.scalar(
            select(ExerciseItemRecord).where(
                ExerciseItemRecord.exercise_id == scope.ongoing_exercise,
                ExerciseItemRecord.question_id == qid,
            )
        )
        assert item is not None
        snapshot = dict(item.snapshot)
        snapshot["knowledge_point_codes"] = ["loops.missing"]
        snapshot["primary_knowledge_point_code"] = "loops.missing"
        item.snapshot = snapshot
    response = await _hint(
        harness.client, harness.student_auth, qid, scope.ongoing_exercise
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["evidence"] == []
    assert ANSWER_MARKER not in response.text


@pytest.mark.asyncio
async def test_tutor_evidence_keeps_inactive_knowledge_point(
    tutor_api: TutorHarness,
) -> None:
    """考点停用不影响历史快照的参考依据检索。"""

    harness = tutor_api
    scope = harness.scope
    qid = scope.questions["ongoing_a"]
    async with harness.sessions() as session, session.begin():
        await session.execute(
            update(KnowledgePointRecord)
            .where(KnowledgePointRecord.id == scope.kp)
            .values(is_active=False)
        )
    response = await _hint(
        harness.client, harness.student_auth, qid, scope.ongoing_exercise
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["evidence"]
    assert body["evidence"][0]["document_title"] == "循环结构讲义"
    assert body["evidence"][0]["snippet"] == EVIDENCE_TEXT
    assert ANSWER_MARKER not in response.text


@pytest.mark.asyncio
async def test_tutor_snapshot_content_and_cache_isolation(
    tutor_api: TutorHarness,
) -> None:
    """旧快照与新修订题目版本号相同时不串用缓存；快照优先于题库内容。"""

    harness = tutor_api
    scope = harness.scope
    qid = scope.questions["ongoing_a"]
    now = datetime.now(UTC)

    # 修订题库题目：版本递增，但旧练习快照保持不变
    async with harness.sessions() as session, session.begin():
        await session.execute(
            update(QuestionRecord)
            .where(QuestionRecord.id == qid)
            .values(
                stem="修订后的题干 LIVE_STEM",
                analysis="修订后的解析 LIVE_ANALYSIS",
                answer={"correct_keys": ["B"], "marker": "LIVE_ANSWER"},
                version=2,
            )
        )

    first = await _hint(
        harness.client, harness.student_auth, qid, scope.ongoing_exercise
    )
    assert first.status_code == 200, first.text
    assert first.json()["cached"] is False
    first_content = first.json()["content"]
    assert ANALYSIS_MARKER not in first.json()["evidence"][0]["snippet"]

    # 新建练习：同一道题修订后的新快照，version 同为 2，但快照内容不同
    new_exercise = uuid4()
    new_snapshot = _snapshot("修订后新练习快照题干", 9)
    new_snapshot["answer"] = {"correct_keys": ["B"], "marker": "LIVE_ANSWER"}
    new_snapshot["analysis"] = "修订后的解析 LIVE_ANALYSIS"
    async with harness.sessions() as session, session.begin():
        session.add(
            ExerciseRecord(
                id=new_exercise,
                user_id=scope.student,
                subject_id=scope.subject,
                source="generation",
                params_snapshot={},
                status="ongoing",
                total_count=1,
                kp_scope_hash=None,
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
                id=uuid4(),
                exercise_id=new_exercise,
                question_id=qid,
                snapshot=new_snapshot,
                seq=1,
                answer=None,
                is_correct=None,
                error_cause=None,
                duration_ms=None,
            )
        )
    second = await _hint(
        harness.client, harness.student_auth, qid, new_exercise
    )
    assert second.status_code == 200, second.text
    assert second.json()["cached"] is False
    assert second.json()["content"] != first_content
    assert await _usage_count(harness) == 2

    # 快照答案与解析优先于题库修订：已提交练习完整讲解使用旧快照
    explain_q = scope.questions["explain"]
    async with harness.sessions() as session, session.begin():
        await session.execute(
            update(QuestionRecord)
            .where(QuestionRecord.id == explain_q)
            .values(
                analysis="修订后的新解析 LIVE_EXPLAIN",
                answer={"correct_keys": ["B"], "marker": "LIVE_EXPLAIN"},
                version=2,
            )
        )
        item = await session.scalar(
            select(ExerciseItemRecord).where(
                ExerciseItemRecord.exercise_id == scope.explain_exercise,
                ExerciseItemRecord.question_id == explain_q,
            )
        )
        assert item is not None
        snapshot = dict(item.snapshot)
        snapshot["analysis"] = ""
        item.snapshot = snapshot
    explain = await _hint(
        harness.client,
        harness.student_auth,
        explain_q,
        scope.explain_exercise,
    )
    assert explain.status_code == 200, explain.text
    explain_text = explain.json()["content"]
    assert ANSWER_MARKER in explain_text
    assert "LIVE_EXPLAIN" not in explain_text
    assert "修订后的新解析" not in explain_text


@pytest.mark.asyncio
async def test_tutor_failed_model_and_empty_output_do_not_consume_limit(
    tutor_api: TutorHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.application import question_tutor_service as service_module
    from app.application.llm_ports import (
        LlmResult,
        LlmServiceError,
        LlmUsage,
    )
    from app.application.model_gateway import ResolvedLlm
    from app.domain.model_settings import ModelSource

    harness = tutor_api
    scope = harness.scope
    exercise_id = scope.ongoing_exercise
    qid = scope.questions["ongoing_a"]

    class FailingProvider:
        async def chat(self, **kwargs: object) -> LlmResult:
            del kwargs
            raise LlmServiceError(
                "upstream failed", input_tokens=11, output_tokens=2
            )

        async def close(self) -> None:
            return None

    def resolved(provider: object) -> ResolvedLlm:
        return ResolvedLlm(
            provider=provider,  # type: ignore[arg-type]
            source=ModelSource.OFFICIAL,
            model="deepseek-flash",
            owns_provider=True,
            input_price_yuan_per_million=1.0,
            output_price_yuan_per_million=2.0,
            timeout_seconds=5.0,
            max_transient_retries=0,
        )

    async def fail_resolve(**kwargs: object) -> ResolvedLlm:
        del kwargs
        return resolved(FailingProvider())

    monkeypatch.setattr(service_module, "resolve_assistant_llm", fail_resolve)
    failed = await _hint(
        harness.client, harness.student_auth, qid, exercise_id
    )
    assert failed.status_code == 503
    assert failed.json()["code"] == "TUTOR_MODEL_UNAVAILABLE"
    assert failed.json()["message"] == "模型服务暂时不可用，请稍后重试。"
    assert await _turn_count(harness, exercise_id) == 0

    class EmptyProvider:
        async def chat(self, **kwargs: object) -> LlmResult:
            del kwargs
            return LlmResult(
                text="   ",
                model="deepseek-flash",
                usage=LlmUsage(input_tokens=3, output_tokens=0),
                latency_ms=1,
            )

        async def close(self) -> None:
            return None

    async def empty_resolve(**kwargs: object) -> ResolvedLlm:
        del kwargs
        return resolved(EmptyProvider())

    monkeypatch.setattr(service_module, "resolve_assistant_llm", empty_resolve)
    empty = await _hint(
        harness.client, harness.student_auth, qid, exercise_id
    )
    assert empty.status_code == 503
    assert empty.json()["code"] == "TUTOR_MODEL_UNAVAILABLE"
    assert empty.json()["message"] == "模型服务暂时不可用，请稍后重试。"
    assert await _turn_count(harness, exercise_id) == 0

    async with harness.sessions() as session:
        usages = list(
            await session.scalars(
                select(ModelUsageRecord)
                .where(
                    ModelUsageRecord.feature == "tutor",
                    ModelUsageRecord.user_id == scope.student,
                )
                .order_by(ModelUsageRecord.created_at, ModelUsageRecord.id)
            )
        )
    assert len(usages) == 2
    assert all(usage.status == "failed" for usage in usages)
    assert usages[0].error_code == "LLM_FAILURE"
    assert usages[0].input_tokens == 11
    assert usages[0].output_tokens == 2
    assert usages[1].error_code == "EMPTY_RESPONSE"


@pytest.mark.asyncio
async def test_tutor_real_concurrent_request_gets_busy(
    tutor_api: TutorHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from app.application.question_tutor_service import QuestionTutorService

    harness = tutor_api
    scope = harness.scope
    exercise_id = scope.ongoing_exercise
    original = QuestionTutorService._generate_content
    started = asyncio.Event()
    release = asyncio.Event()

    async def slow_generate(self, **kwargs: object):
        started.set()
        await release.wait()
        return await original(self, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(
        QuestionTutorService, "_generate_content", slow_generate
    )
    first_task = asyncio.create_task(
        _hint(
            harness.client,
            harness.student_auth,
            scope.questions["ongoing_a"],
            exercise_id,
        )
    )
    await asyncio.wait_for(started.wait(), timeout=5)
    second = await _hint(
        harness.client,
        harness.student_auth,
        scope.questions["ongoing_b"],
        exercise_id,
    )
    assert second.status_code == 409
    assert second.json()["code"] == "TUTOR_BUSY"
    release.set()
    first = await asyncio.wait_for(first_task, timeout=5)
    assert first.status_code == 200, first.text
    assert await _turn_count(harness, exercise_id) == 1


@pytest.mark.asyncio
async def test_submit_returns_result_question_id(tutor_api: TutorHarness) -> None:
    harness = tutor_api
    scope = harness.scope
    qid = scope.questions["ongoing_b"]
    response = await harness.client.post(
        f"/api/v1/exercises/{scope.ongoing_exercise}/submit",
        headers={**harness.student_auth, "Idempotency-Key": "tutor-submit-0001"},
        json={"answers": []},
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert items[0]["question_id"] == str(scope.questions["ongoing_a"])
    assert items[1]["question_id"] == str(qid)
    detail = await harness.client.get(
        f"/api/v1/exercises/{scope.ongoing_exercise}",
        headers=harness.student_auth,
    )
    assert detail.status_code == 200
    assert detail.json()["status"] == "submitted"


@pytest.mark.asyncio
async def test_mode_switches_after_submit_preserving_hints(
    tutor_api: TutorHarness,
) -> None:
    harness = tutor_api
    scope = harness.scope
    qid = scope.questions["ongoing_b"]
    exercise_id = scope.ongoing_exercise

    hint = await _hint(
        harness.client, harness.student_auth, qid, exercise_id
    )
    assert hint.status_code == 200, hint.text
    submit = await harness.client.post(
        f"/api/v1/exercises/{exercise_id}/submit",
        headers={**harness.student_auth, "Idempotency-Key": "tutor-mode-switch-01"},
        json={"answers": []},
    )
    assert submit.status_code == 200, submit.text

    state = await _state(
        harness.client, harness.student_auth, exercise_id, qid
    )
    assert state.status_code == 200
    body = state.json()
    assert body["mode"] == "explain"
    assert body["unlocked_level"] == 1
    assert body["hints"][0]["content"] == hint.json()["content"]
    assert body["explain"] is None
    assert body["can_request_explain"] is True
    assert body["can_request_hint"] is False
    assert body["usage"] == {"used": 1, "limit": 10, "remaining": 9}

    explain = await _hint(
        harness.client, harness.student_auth, qid, exercise_id
    )
    assert explain.status_code == 200, explain.text
    explain_body = explain.json()
    assert explain_body["mode"] == "explain"
    assert explain_body["kind"] == "explain"
    assert explain_body["cached"] is False
    assert ANSWER_MARKER in explain_body["content"]

    ask = await _ask(
        harness.client, harness.student_auth, qid, exercise_id, "再讲一遍"
    )
    assert ask.status_code == 200, ask.text
    ask_body = ask.json()
    assert ask_body["mode"] == "explain"
    assert ask_body["turn"] == 1
    assert ANSWER_MARKER in ask_body["content"]
    assert ask_body["usage"] == {"used": 3, "limit": 10, "remaining": 7}


@pytest.mark.asyncio
async def test_followup_cache_reuse_without_extra_usage(
    tutor_api: TutorHarness,
) -> None:
    harness = tutor_api
    scope = harness.scope
    qid = scope.questions["ongoing_a"]
    now = datetime.now(UTC)
    other_exercise = uuid4()
    async with harness.sessions() as session:
        session.add(
            ExerciseRecord(
                id=other_exercise,
                user_id=scope.student,
                subject_id=scope.subject,
                source="generation",
                params_snapshot={},
                status="ongoing",
                total_count=1,
                kp_scope_hash=None,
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
                id=uuid4(),
                exercise_id=other_exercise,
                question_id=qid,
                snapshot=_snapshot("题内提示测试题 ongoing_a 0", 0),
                seq=1,
                answer=None,
                is_correct=None,
                error_cause=None,
                duration_ms=None,
            )
        )
        await session.commit()

    for exercise_id in (scope.ongoing_exercise, other_exercise):
        hinted = await _hint(
            harness.client, harness.student_auth, qid, exercise_id
        )
        assert hinted.status_code == 200, hinted.text

    first_ask = await _ask(
        harness.client,
        harness.student_auth,
        qid,
        scope.ongoing_exercise,
        "为什么这样想？",
    )
    assert first_ask.status_code == 200, first_ask.text
    assert first_ask.json()["cached"] is False
    assert ANSWER_MARKER not in first_ask.text
    usage_after = await _usage_count(harness)

    second_ask = await _ask(
        harness.client,
        harness.student_auth,
        qid,
        other_exercise,
        "为什么这样想？",
    )
    assert second_ask.status_code == 200, second_ask.text
    second_body = second_ask.json()
    assert second_body["cached"] is True
    assert second_body["content"] == first_ask.json()["content"]
    assert second_body["turn"] == 1
    assert second_body["usage"] == {"used": 2, "limit": 10, "remaining": 8}
    assert await _usage_count(harness) == usage_after
