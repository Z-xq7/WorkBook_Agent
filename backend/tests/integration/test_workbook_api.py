from __future__ import annotations

import asyncio
import hashlib
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import event, func, select, update

from app.application.workbook_ports import PaperRequest
from app.core.config import Settings
from app.core.security import PasswordHasher
from app.domain.paper import PaperStrategy
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.db import UserRecord
from app.infrastructure.generation_models import GenerationTaskRecord, IdempotencyRecord
from app.infrastructure.knowledge_models import (
    AuditLogRecord,
    ChapterRecord,
    KnowledgePointRecord,
    KnowledgeRelationRecord,
    SubjectRecord,
)
from app.infrastructure.mastery_models import MasteryHistoryRecord, MasteryRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.workbook_store import load_paper_data
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "workbook api integration password"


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
class WorkbookScope:
    first_user: UUID
    second_user: UUID
    subject: UUID
    subject_other: UUID
    subject_disabled: UUID
    chapter_a: UUID
    chapter_b: UUID
    chapter_empty: UUID
    chapter_disabled: UUID
    chapter_other: UUID
    kp_a1: UUID
    kp_a2: UUID
    kp_b1: UUID
    kp_inactive: UUID
    kp_disabled_chapter: UUID
    kp_other: UUID
    kp_disabled_subject: UUID
    questions: dict[str, UUID]


@dataclass(frozen=True)
class WorkbookApiHarness:
    client: httpx.AsyncClient
    app: object
    scope: WorkbookScope
    first_student: dict[str, str]
    second_student: dict[str, str]


def _kp(
    kp_id: UUID,
    *,
    subject: UUID,
    chapter: UUID,
    code: str,
    name: str,
    bloom_levels: list[str],
    sort_order: int,
    is_active: bool = True,
) -> KnowledgePointRecord:
    return KnowledgePointRecord(
        id=kp_id,
        subject_id=subject,
        chapter_id=chapter,
        code=code,
        name=name,
        description=None,
        reference_difficulty="basic",
        bloom_levels=bloom_levels,
        sort_order=sort_order,
        is_active=is_active,
    )


def _add_mastery(
    session,
    *,
    user_id: UUID,
    knowledge_point_id: UUID,
    bloom_level: str,
    value: float,
) -> None:
    session.add(
        MasteryRecord(
            id=uuid4(),
            user_id=user_id,
            knowledge_point_id=knowledge_point_id,
            bloom_level=bloom_level,
            value=Decimal(str(value)),
            window_rate=Decimal("0"),
            version=1,
            updated_at=datetime.now(UTC),
        )
    )


async def _add_question(
    session,
    *,
    question_id: UUID,
    subject_id: UUID,
    owner_id: UUID,
    primary_kp_id: UUID,
    difficulty: str = "basic",
    bloom_level: str = "understand",
    question_type: str = "single_choice",
    status: str = "active",
    visibility: str = "public",
    is_deleted: bool = False,
    stem: str | None = None,
    options: list[dict[str, object]] | None = None,
    answer: dict[str, object] | None = None,
    created_at: datetime | None = None,
    quality_score: Decimal | None = Decimal("4.00"),
) -> UUID:
    now = created_at or datetime.now(UTC)
    text = stem or f"组卷集成测试题目 {question_id.hex[:8]}"
    if options is None:
        options = (
            []
            if question_type == "short_answer"
            else [
                {"key": "A", "text": "选项 A"},
                {"key": "B", "text": "选项 B"},
                {"key": "C", "text": "选项 C"},
                {"key": "D", "text": "选项 D"},
            ]
        )
    if answer is None:
        answer = (
            {
                "correct_keys": [],
                "blank_answers": [],
                "judge_value": None,
                "reference_points": ["要点一", "要点二", "要点三"],
                "reference_answer": "参考答案内容",
            }
            if question_type == "short_answer"
            else {
                "correct_keys": ["A"],
                "blank_answers": [],
                "judge_value": None,
                "reference_points": [],
            }
        )
    session.add(
        QuestionRecord(
            id=question_id,
            parent_question_id=None,
            subject_id=subject_id,
            type=question_type,
            stem=text,
            normalized_stem_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
            options=options,
            answer=answer,
            analysis="解析说明",
            error_cause_hint="",
            difficulty=difficulty,
            bloom_level=bloom_level,
            self_assessed_difficulty=difficulty,
            payload={},
            owner_id=owner_id,
            visibility=visibility,
            source="ai",
            source_model="deepseek-flash",
            quality_score=quality_score,
            quality_detail={"total": float(quality_score)} if quality_score else None,
            status=status,
            version=1,
            embedding=None,
            embedding_model=None,
            embedding_dimension=None,
            is_deleted=is_deleted,
            created_by=owner_id,
            created_at=now,
            updated_at=now,
        )
    )
    await session.flush()
    session.add(
        QuestionKnowledgePointRecord(
            question_id=question_id,
            knowledge_point_id=primary_kp_id,
            subject_id=subject_id,
            is_primary=True,
        )
    )
    return question_id


def _attribution(
    *,
    current_kp_id: UUID,
    bloom_level: str,
    conclusion: str,
    suspect_kp_id: UUID | None = None,
    reason: str,
) -> dict[str, object]:
    return {
        "version": 1,
        "conclusion": conclusion,
        "suspect_kp_id": None if suspect_kp_id is None else str(suspect_kp_id),
        "current_kp_id": str(current_kp_id),
        "bloom_level": bloom_level,
        "thresholds": {"intervention": 0.6, "attribution": 0.4},
        "reason": reason,
        "computed_at": "2026-12-20T00:00:00+00:00",
        "evidence": [],
    }


async def _add_answer_for_question(
    session,
    *,
    user_id: UUID,
    subject_id: UUID,
    question_id: UUID,
    created_at: datetime,
    is_correct: bool,
    bloom_level: str = "understand",
    difficulty: str = "basic",
    attribution: dict[str, object] | None = None,
    seq: int = 1,
) -> None:
    exercise_id = uuid4()
    item_id = uuid4()
    session.add(
        ExerciseRecord(
            id=exercise_id,
            user_id=user_id,
            subject_id=subject_id,
            source="generation",
            params_snapshot={},
            status="submitted",
            total_count=1,
            kp_scope_hash=None,
            correct_count=None,
            started_at=created_at,
            submitted_at=created_at,
            offline_mode=False,
            created_at=created_at,
            updated_at=created_at,
        )
    )
    await session.flush()
    session.add(
        ExerciseItemRecord(
            id=item_id,
            exercise_id=exercise_id,
            question_id=question_id,
            snapshot={},
            seq=seq,
            answer=None,
            is_correct=None,
            error_cause=None,
            duration_ms=None,
        )
    )
    await session.flush()
    session.add(
        AnswerRecord(
            id=uuid4(),
            user_id=user_id,
            question_id=question_id,
            exercise_item_id=item_id,
            answer={},
            is_correct=is_correct,
            score=Decimal("1") if is_correct else Decimal("0"),
            error_cause=None,
            difficulty=difficulty,
            bloom_level=bloom_level,
            attribution=attribution,
            is_review=False,
            duration_ms=None,
            created_at=created_at,
        )
    )
    await session.flush()


@pytest.fixture
async def workbook_api(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[WorkbookApiHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(update={"database_url": test_database_url})
    app = create_app(settings)
    first_user, second_user = uuid4(), uuid4()
    subject = uuid4()
    subject_other = uuid4()
    subject_disabled = uuid4()
    chapter_a = uuid4()
    chapter_b = uuid4()
    chapter_empty = uuid4()
    chapter_disabled = uuid4()
    chapter_other = uuid4()
    chapter_disabled_subject = uuid4()
    kp_a1, kp_a2, kp_b1 = uuid4(), uuid4(), uuid4()
    kp_inactive, kp_disabled_chapter = uuid4(), uuid4()
    kp_other, kp_disabled_subject = uuid4(), uuid4()
    password_hash = PasswordHasher().hash(PASSWORD)
    now = datetime.now(UTC)
    question_ids: dict[str, UUID] = {}

    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=first_user,
                    login="workbook-api-0@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                UserRecord(
                    id=second_user,
                    login="workbook-api-1@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                SubjectRecord(
                    id=subject,
                    code="python",
                    name="Python 程序设计",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
                SubjectRecord(
                    id=subject_other,
                    code="data-structure",
                    name="数据结构",
                    description=None,
                    sort_order=1,
                    is_active=True,
                ),
                SubjectRecord(
                    id=subject_disabled,
                    code="disabled-course",
                    name="已停用课程",
                    description=None,
                    sort_order=2,
                    is_active=False,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                ChapterRecord(
                    id=chapter_a,
                    subject_id=subject,
                    code="loops",
                    name="循环结构",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
                ChapterRecord(
                    id=chapter_b,
                    subject_id=subject,
                    code="functions",
                    name="函数",
                    description=None,
                    sort_order=1,
                    is_active=True,
                ),
                ChapterRecord(
                    id=chapter_empty,
                    subject_id=subject,
                    code="empty",
                    name="空章节",
                    description=None,
                    sort_order=2,
                    is_active=True,
                ),
                ChapterRecord(
                    id=chapter_disabled,
                    subject_id=subject,
                    code="disabled-chapter",
                    name="已停用章节",
                    description=None,
                    sort_order=3,
                    is_active=False,
                ),
                ChapterRecord(
                    id=chapter_other,
                    subject_id=subject_other,
                    code="list",
                    name="线性表",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
                ChapterRecord(
                    id=chapter_disabled_subject,
                    subject_id=subject_disabled,
                    code="legacy",
                    name="停用课程章节",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                _kp(
                    kp_a1,
                    subject=subject,
                    chapter=chapter_a,
                    code="loops.for",
                    name="for 循环",
                    bloom_levels=["remember", "understand"],
                    sort_order=0,
                ),
                _kp(
                    kp_a2,
                    subject=subject,
                    chapter=chapter_a,
                    code="loops.while",
                    name="while 循环",
                    bloom_levels=["understand"],
                    sort_order=1,
                ),
                _kp(
                    kp_b1,
                    subject=subject,
                    chapter=chapter_b,
                    code="func.define",
                    name="函数定义",
                    bloom_levels=["understand"],
                    sort_order=0,
                ),
                _kp(
                    kp_inactive,
                    subject=subject,
                    chapter=chapter_a,
                    code="loops.old",
                    name="已停用考点",
                    bloom_levels=["understand"],
                    sort_order=2,
                    is_active=False,
                ),
                _kp(
                    kp_disabled_chapter,
                    subject=subject,
                    chapter=chapter_disabled,
                    code="loops.disabled",
                    name="停用章节考点",
                    bloom_levels=["understand"],
                    sort_order=0,
                ),
                _kp(
                    kp_other,
                    subject=subject_other,
                    chapter=chapter_other,
                    code="list.basic",
                    name="列表基础",
                    bloom_levels=["understand"],
                    sort_order=0,
                ),
                _kp(
                    kp_disabled_subject,
                    subject=subject_disabled,
                    chapter=chapter_disabled_subject,
                    code="old.point",
                    name="停用课程考点",
                    bloom_levels=["understand"],
                    sort_order=0,
                ),
            ]
        )
        await session.flush()
        session.add(
            KnowledgeRelationRecord(
                id=uuid4(),
                subject_id=subject,
                prerequisite_id=kp_a2,
                knowledge_point_id=kp_a1,
                strength=Decimal("0.50"),
                created_by=first_user,
                created_at=now,
            )
        )

        async def add(key: str, **kwargs) -> None:
            question_ids[key] = await _add_question(
                session,
                question_id=uuid4(),
                subject_id=kwargs.pop("subject_id", subject),
                owner_id=kwargs.pop("owner_id", second_user),
                primary_kp_id=kwargs.pop("primary_kp_id"),
                **kwargs,
            )

        await add("a1_basic_und", primary_kp_id=kp_a1)
        await add(
            "a1_basic_rem",
            primary_kp_id=kp_a1,
            bloom_level="remember",
        )
        await add(
            "a1_inter_und",
            primary_kp_id=kp_a1,
            difficulty="intermediate",
        )
        await add(
            "a1_adv_und",
            primary_kp_id=kp_a1,
            difficulty="advanced",
        )
        await add("a2_basic_und", primary_kp_id=kp_a2)
        await add(
            "a2_inter_und",
            primary_kp_id=kp_a2,
            difficulty="intermediate",
        )
        await add("b1_basic_und", primary_kp_id=kp_b1)
        await add(
            "b1_inter_und",
            primary_kp_id=kp_b1,
            difficulty="intermediate",
        )
        await add(
            "own_public_b1_basic",
            primary_kp_id=kp_b1,
            owner_id=first_user,
            status="active",
            visibility="public",
        )
        await add(
            "personal_a2_basic",
            primary_kp_id=kp_a2,
            owner_id=first_user,
            status="auto_passed",
            visibility="private",
        )
        await add(
            "other_private_a1",
            primary_kp_id=kp_a1,
            owner_id=second_user,
            status="auto_passed",
            visibility="private",
        )
        await add(
            "generating_a1",
            primary_kp_id=kp_a1,
            owner_id=first_user,
            status="generating",
            visibility="private",
        )
        await add("suspended_a1", primary_kp_id=kp_a1, status="suspended")
        await add("discarded_a1", primary_kp_id=kp_a1, status="discarded")
        await add("deleted_a1", primary_kp_id=kp_a1, is_deleted=True)
        await add(
            "short_answer_a1",
            primary_kp_id=kp_a1,
            question_type="short_answer",
        )
        await add("inactive_kp", primary_kp_id=kp_inactive)
        await add("disabled_chapter", primary_kp_id=kp_disabled_chapter)
        await add(
            "other_subject",
            subject_id=subject_other,
            primary_kp_id=kp_other,
        )
        await add(
            "disabled_subject",
            subject_id=subject_disabled,
            primary_kp_id=kp_disabled_subject,
        )
        await add(
            "own_active_private_a1",
            primary_kp_id=kp_a1,
            owner_id=first_user,
            status="active",
            visibility="private",
        )

        _add_mastery(
            session,
            user_id=first_user,
            knowledge_point_id=kp_a1,
            bloom_level="remember",
            value=0.85,
        )
        _add_mastery(
            session,
            user_id=first_user,
            knowledge_point_id=kp_a1,
            bloom_level="understand",
            value=0.30,
        )
        _add_mastery(
            session,
            user_id=first_user,
            knowledge_point_id=kp_a2,
            bloom_level="understand",
            value=0.75,
        )
        _add_mastery(
            session,
            user_id=first_user,
            knowledge_point_id=kp_b1,
            bloom_level="understand",
            value=0.50,
        )
        await session.commit()

    scope = WorkbookScope(
        first_user=first_user,
        second_user=second_user,
        subject=subject,
        subject_other=subject_other,
        subject_disabled=subject_disabled,
        chapter_a=chapter_a,
        chapter_b=chapter_b,
        chapter_empty=chapter_empty,
        chapter_disabled=chapter_disabled,
        chapter_other=chapter_other,
        kp_a1=kp_a1,
        kp_a2=kp_a2,
        kp_b1=kp_b1,
        kp_inactive=kp_inactive,
        kp_disabled_chapter=kp_disabled_chapter,
        kp_other=kp_other,
        kp_disabled_subject=kp_disabled_subject,
        questions=question_ids,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        first = await _sign_in(client, "workbook-api-0@example.com")
        second = await _sign_in(client, "workbook-api-1@example.com")
        yield WorkbookApiHarness(
            client=client,
            app=app,
            scope=scope,
            first_student=first,
            second_student=second,
        )
    await app.state.engine.dispose()


async def _sign_in(client: httpx.AsyncClient, login: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _headers(auth: dict[str, str], key: str | None = None) -> dict[str, str]:
    headers = dict(auth)
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


async def _preview(
    harness: WorkbookApiHarness,
    body: dict[str, object],
    *,
    auth: dict[str, str] | None = None,
) -> httpx.Response:
    return await harness.client.post(
        "/api/v1/exercises/preview",
        headers=_headers(
            harness.first_student if auth is None else auth
        ),
        json=body,
    )


async def _confirm(
    harness: WorkbookApiHarness,
    body: dict[str, object],
    *,
    key: str | None,
    auth: dict[str, str] | None = None,
) -> httpx.Response:
    return await harness.client.post(
        "/api/v1/exercises",
        headers=_headers(
            harness.first_student if auth is None else auth,
            key,
        ),
        json=body,
    )


async def _table_counts(harness: WorkbookApiHarness) -> dict[str, int]:
    models = {
        "questions": QuestionRecord,
        "question_kp": QuestionKnowledgePointRecord,
        "exercises": ExerciseRecord,
        "exercise_items": ExerciseItemRecord,
        "answer_records": AnswerRecord,
        "masteries": MasteryRecord,
        "mastery_history": MasteryHistoryRecord,
        "generation_tasks": GenerationTaskRecord,
        "idempotency_records": IdempotencyRecord,
        "audit_logs": AuditLogRecord,
    }
    async with harness.app.state.session_factory() as session:
        return {
            name: int(
                await session.scalar(select(func.count()).select_from(model))
                or 0
            )
            for name, model in models.items()
        }


def _allocation_map(report: dict[str, object]) -> dict[str, dict[str, object]]:
    allocations = report["kp_allocations"]
    assert isinstance(allocations, list)
    return {
        str(item["knowledge_point_id"]): item
        for item in allocations
        if isinstance(item, dict)
    }


@pytest.mark.asyncio
async def test_preview_returns_items_report_scope_and_is_read_only(
    workbook_api: WorkbookApiHarness,
) -> None:
    harness = workbook_api
    scope = harness.scope
    unauth = await harness.client.post(
        "/api/v1/exercises/preview",
        json={"subject_id": str(scope.subject)},
    )
    assert unauth.status_code == 401
    before = await _table_counts(harness)
    response = await harness.client.post(
        "/api/v1/exercises/preview",
        headers=_headers(harness.first_student, "preview-no-idempotency-needed-01"),
        json={"subject_id": str(scope.subject)},
    )
    after = await _table_counts(harness)
    assert response.status_code == 200, response.text
    assert after == before
    body = response.json()
    assert set(body) == {"subject", "strategy", "total_count", "scope", "items", "report"}
    assert body["subject"] == {
        "id": str(scope.subject),
        "code": "python",
        "name": "Python 程序设计",
    }
    assert body["strategy"] == "mastery_driven"
    assert body["total_count"] == 15
    assert body["scope"] == {
        "chapter_ids": [],
        "knowledge_point_ids": [],
        "knowledge_point_count": 3,
    }
    items = body["items"]
    assert len(items) == 11
    assert [item["seq"] for item in items] == list(range(1, 12))
    assert set(items[0]) == {
        "question_id",
        "seq",
        "type",
        "stem",
        "options",
        "difficulty",
        "bloom_level",
        "knowledge_point_id",
        "knowledge_point_code",
        "knowledge_point_name",
        "source",
    }
    assert all("answer" not in item and "analysis" not in item for item in items)
    included_keys = (
        "a1_basic_und",
        "a1_basic_rem",
        "a1_inter_und",
        "a1_adv_und",
        "a2_basic_und",
        "a2_inter_und",
        "b1_basic_und",
        "b1_inter_und",
        "own_public_b1_basic",
        "short_answer_a1",
        "personal_a2_basic",
    )
    included_ids = {str(scope.questions[key]) for key in included_keys}
    assert {item["question_id"] for item in items} == included_ids
    excluded_keys = (
        "other_private_a1",
        "generating_a1",
        "suspended_a1",
        "discarded_a1",
        "deleted_a1",
        "inactive_kp",
        "disabled_chapter",
        "other_subject",
        "disabled_subject",
        "own_active_private_a1",
    )
    for key in excluded_keys:
        assert str(scope.questions[key]) not in {
            item["question_id"] for item in items
        }
    by_id = {item["question_id"]: item for item in items}
    assert by_id[str(scope.questions["personal_a2_basic"])]["source"] == "personal"
    assert by_id[str(scope.questions["own_public_b1_basic"])]["source"] == "shared"
    # 题目按考点拓扑序分组：考点关系为 kp_a2 → kp_a1，因此 kp_a2 排在 kp_a1 前。
    kp_sequence: list[str] = []
    for item in items:
        if not kp_sequence or kp_sequence[-1] != item["knowledge_point_id"]:
            kp_sequence.append(item["knowledge_point_id"])
    assert kp_sequence == [
        str(scope.kp_a2),
        str(scope.kp_a1),
        str(scope.kp_b1),
    ]

    report = body["report"]
    assert set(report) == {
        "strategy",
        "target_count",
        "actual_count",
        "shortfall",
        "offline_mode",
        "kp_allocations",
        "uncovered_kps",
        "difficulty",
        "bloom_substitutions",
        "dedup_skipped",
        "pool",
        "warnings",
    }
    assert report["strategy"] == "mastery_driven"
    assert report["target_count"] == 15
    assert report["actual_count"] == 11
    assert report["shortfall"] == 4
    assert report["offline_mode"] is True
    assert report["pool"] == {
        "available": 11,
        "shared": 10,
        "personal": 1,
        "excluded_recent": 0,
    }
    assert report["uncovered_kps"] == []
    assert report["difficulty"]["enforced"] is True
    assert report["difficulty"]["satisfied"] is False
    assert report["difficulty"]["target"] == {
        "basic": 10,
        "intermediate": 3,
        "advanced": 2,
    }
    assert report["difficulty"]["actual"] == {
        "basic": 7,
        "intermediate": 3,
        "advanced": 1,
    }
    assert report["dedup_skipped"] == 0
    assert report["warnings"] == [
        "题量缺口：目标 15 题，当前题库只能组出 11 题。",
        "难度配比未达标：基础 7 题（目标 10 题）、提高 3 题（目标 3 题）、综合 1 题（目标 2 题）。",
        "部分考点目标层次题目不足，已用其他层次补足。",
    ]
    allocations = _allocation_map(report)
    assert set(allocations) == {
        str(scope.kp_a1),
        str(scope.kp_a2),
        str(scope.kp_b1),
    }
    assert sum(int(item["quota"]) for item in allocations.values()) == 15
    assert allocations[str(scope.kp_a1)]["actual"] == 5
    assert allocations[str(scope.kp_a2)]["actual"] == 3
    assert allocations[str(scope.kp_b1)]["actual"] == 3
    assert report["bloom_substitutions"] == [
        {
            "knowledge_point_id": str(scope.kp_a1),
            "kp_code": "loops.for",
            "kp_name": "for 循环",
            "target_level": "understand",
            "fallback_count": 1,
        }
    ]


@pytest.mark.asyncio
async def test_preview_scope_resolution_and_validation_errors(
    workbook_api: WorkbookApiHarness,
) -> None:
    harness = workbook_api
    scope = harness.scope

    chapter_response = await _preview(
        harness,
        {
            "subject_id": str(scope.subject),
            "chapter_ids": [str(scope.chapter_a), str(scope.chapter_a)],
            "knowledge_point_ids": [str(scope.kp_a2), str(scope.kp_a2)],
        },
    )
    assert chapter_response.status_code == 200, chapter_response.text
    body = chapter_response.json()
    assert body["scope"] == {
        "chapter_ids": [str(scope.chapter_a)],
        "knowledge_point_ids": [str(scope.kp_a2)],
        "knowledge_point_count": 2,
    }
    assert body["report"]["pool"] == {
        "available": 8,
        "shared": 7,
        "personal": 1,
        "excluded_recent": 0,
    }
    assert {item["question_id"] for item in body["items"]} == {
        str(scope.questions[key])
        for key in (
            "a1_basic_und",
            "a1_basic_rem",
            "a1_inter_und",
            "a1_adv_und",
            "short_answer_a1",
            "a2_basic_und",
            "a2_inter_und",
            "personal_a2_basic",
        )
    }

    union_response = await _preview(
        harness,
        {
            "subject_id": str(scope.subject),
            "chapter_ids": [str(scope.chapter_b)],
            "knowledge_point_ids": [str(scope.kp_a1)],
        },
    )
    assert union_response.status_code == 200, union_response.text
    union_body = union_response.json()
    assert union_body["scope"] == {
        "chapter_ids": [str(scope.chapter_b)],
        "knowledge_point_ids": [str(scope.kp_a1)],
        "knowledge_point_count": 2,
    }

    kp_only = await _preview(
        harness,
        {
            "subject_id": str(scope.subject),
            "knowledge_point_ids": [str(scope.kp_a2)],
        },
    )
    assert kp_only.status_code == 200, kp_only.text
    assert kp_only.json()["report"]["pool"] == {
        "available": 3,
        "shared": 2,
        "personal": 1,
        "excluded_recent": 0,
    }

    for body_value in (
        {"subject_id": str(scope.subject), "chapter_ids": [str(uuid4())]},
        {
            "subject_id": str(scope.subject),
            "chapter_ids": [str(scope.chapter_disabled)],
        },
        {
            "subject_id": str(scope.subject),
            "chapter_ids": [str(scope.chapter_other)],
        },
        {
            "subject_id": str(scope.subject),
            "chapter_ids": [str(scope.chapter_empty)],
        },
        {
            "subject_id": str(scope.subject),
            "knowledge_point_ids": [str(scope.kp_inactive)],
        },
        {
            "subject_id": str(scope.subject),
            "knowledge_point_ids": [str(scope.kp_disabled_chapter)],
        },
        {
            "subject_id": str(scope.subject),
            "knowledge_point_ids": [str(scope.kp_other)],
        },
        {
            "subject_id": str(scope.subject),
            "knowledge_point_ids": [str(uuid4())],
        },
        {
            "subject_id": str(scope.subject),
            "chapter_ids": [str(scope.chapter_a)],
            "knowledge_point_ids": [str(scope.kp_other)],
        },
    ):
        invalid_scope = await _preview(harness, body_value)
        assert invalid_scope.status_code == 422, invalid_scope.text
        assert invalid_scope.json()["code"] == "PAPER_SCOPE_INVALID"

    for subject_id in (scope.subject_disabled, uuid4()):
        missing_subject = await _preview(harness, {"subject_id": str(subject_id)})
        assert missing_subject.status_code == 404
        assert missing_subject.json()["code"] == "SUBJECT_NOT_FOUND"

    for invalid_body in (
        {},
        {"subject_id": str(scope.subject), "total_count": 4},
        {"subject_id": str(scope.subject), "total_count": 31},
        {"subject_id": str(scope.subject), "total_count": "15"},
        {"subject_id": str(scope.subject), "total_count": 15.0},
        {"subject_id": str(scope.subject), "total_count": True},
        {"subject_id": str(scope.subject), "strategy": "unknown"},
        {"subject_id": str(scope.subject), "unknown_field": 1},
        {"subject_id": "not-a-uuid"},
        {
            "subject_id": str(scope.subject),
            "chapter_ids": [str(uuid4()) for _ in range(201)],
        },
        {
            "subject_id": str(scope.subject),
            "knowledge_point_ids": [str(uuid4()) for _ in range(201)],
        },
    ):
        invalid_request = await _preview(harness, invalid_body)
        assert invalid_request.status_code == 422, invalid_request.text
        assert invalid_request.json()["code"] == "VALIDATION_ERROR"


@pytest.mark.asyncio
async def test_candidate_pool_visibility_and_recent_exclusion(
    workbook_api: WorkbookApiHarness,
) -> None:
    harness = workbook_api
    scope = harness.scope
    now = datetime.now(UTC)
    async with harness.app.state.session_factory() as session:
        await _add_answer_for_question(
            session,
            user_id=scope.first_user,
            subject_id=scope.subject,
            question_id=scope.questions["a1_basic_und"],
            created_at=now - timedelta(days=5),
            is_correct=False,
        )
        await _add_answer_for_question(
            session,
            user_id=scope.first_user,
            subject_id=scope.subject,
            question_id=scope.questions["a1_basic_rem"],
            created_at=now - timedelta(days=31),
            is_correct=False,
        )
        await _add_answer_for_question(
            session,
            user_id=scope.first_user,
            subject_id=scope.subject,
            question_id=scope.questions["personal_a2_basic"],
            created_at=now - timedelta(days=10),
            is_correct=True,
        )
        await _add_answer_for_question(
            session,
            user_id=scope.second_user,
            subject_id=scope.subject,
            question_id=scope.questions["a2_basic_und"],
            created_at=now - timedelta(days=2),
            is_correct=False,
        )
        await session.commit()

    first_response = await _preview(harness, {"subject_id": str(scope.subject)})
    assert first_response.status_code == 200, first_response.text
    first_body = first_response.json()
    first_items = {item["question_id"]: item for item in first_body["items"]}
    assert str(scope.questions["a1_basic_und"]) not in first_items
    assert str(scope.questions["personal_a2_basic"]) not in first_items
    assert str(scope.questions["a1_basic_rem"]) in first_items
    assert str(scope.questions["a2_basic_und"]) in first_items
    assert first_body["report"]["pool"] == {
        "available": 9,
        "shared": 9,
        "personal": 0,
        "excluded_recent": 2,
    }
    assert first_body["report"]["actual_count"] == 9

    second_response = await _preview(
        harness,
        {"subject_id": str(scope.subject)},
        auth=harness.second_student,
    )
    assert second_response.status_code == 200, second_response.text
    second_body = second_response.json()
    second_items = {item["question_id"]: item for item in second_body["items"]}
    assert str(scope.questions["a1_basic_und"]) in second_items
    assert str(scope.questions["other_private_a1"]) in second_items
    assert second_items[str(scope.questions["other_private_a1"])]["source"] == "personal"
    assert str(scope.questions["personal_a2_basic"]) not in second_items
    assert str(scope.questions["a2_basic_und"]) not in second_items
    assert second_body["report"]["pool"] == {
        "available": 10,
        "shared": 9,
        "personal": 1,
        "excluded_recent": 1,
    }


@pytest.mark.asyncio
async def test_mastery_driven_uses_learning_data_and_prerequisite_boost(
    workbook_api: WorkbookApiHarness,
) -> None:
    harness = workbook_api
    scope = harness.scope
    now = datetime.now(UTC)
    async with harness.app.state.session_factory() as session:
        await _add_answer_for_question(
            session,
            user_id=scope.first_user,
            subject_id=scope.subject,
            question_id=scope.questions["b1_basic_und"],
            created_at=now - timedelta(days=3),
            is_correct=False,
            attribution=_attribution(
                current_kp_id=scope.kp_b1,
                bloom_level="understand",
                conclusion="self_weak",
                reason="较早的当前考点薄弱归因。",
            ),
        )
        await _add_answer_for_question(
            session,
            user_id=scope.first_user,
            subject_id=scope.subject,
            question_id=scope.questions["b1_basic_und"],
            created_at=now - timedelta(days=1),
            is_correct=False,
            attribution=_attribution(
                current_kp_id=scope.kp_b1,
                bloom_level="understand",
                conclusion="prerequisite_weak",
                suspect_kp_id=scope.kp_a1,
                reason="最近一条归因显示前驱 for 循环薄弱。",
            ),
        )
        session.add(
            KnowledgeRelationRecord(
                id=uuid4(),
                subject_id=scope.subject,
                prerequisite_id=scope.kp_a1,
                knowledge_point_id=scope.kp_b1,
                strength=Decimal("0.50"),
                created_by=scope.first_user,
                created_at=now,
            )
        )
        await session.commit()

    response = await _preview(
        harness,
        {
            "subject_id": str(scope.subject),
            "strategy": "mastery_driven",
            "total_count": 5,
            "chapter_ids": [str(scope.chapter_b)],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    report = body["report"]
    allocations = _allocation_map(report)
    assert set(allocations) == {str(scope.kp_a1), str(scope.kp_b1)}
    assert allocations[str(scope.kp_a1)]["in_scope"] is False
    assert allocations[str(scope.kp_a1)]["prerequisite_boosted"] is True
    assert allocations[str(scope.kp_b1)]["in_scope"] is True
    assert allocations[str(scope.kp_b1)]["prerequisite_boosted"] is False
    expected_a1_weight = round(((1 - ((0.85 + 0.30) / 2)) ** 1.5) * 1.5, 4)
    expected_b1_weight = round((1 - 0.50) ** 1.5 * (1 + 0.5 * 1.0), 4)
    assert allocations[str(scope.kp_a1)]["weight"] == pytest.approx(
        expected_a1_weight, abs=1e-4
    )
    assert allocations[str(scope.kp_b1)]["weight"] == pytest.approx(
        expected_b1_weight, abs=1e-4
    )
    assert allocations[str(scope.kp_a1)]["quota"] == 2
    assert allocations[str(scope.kp_b1)]["quota"] == 3
    assert allocations[str(scope.kp_a1)]["actual"] == 3
    assert allocations[str(scope.kp_b1)]["actual"] == 2
    assert allocations[str(scope.kp_b1)]["gap"] == 1
    assert report["pool"] == {
        "available": 7,
        "shared": 7,
        "personal": 0,
        "excluded_recent": 1,
    }
    assert report["difficulty"]["target"] == {
        "basic": 3,
        "intermediate": 2,
        "advanced": 0,
    }
    assert report["difficulty"]["actual"] == {
        "basic": 3,
        "intermediate": 2,
        "advanced": 0,
    }
    assert report["difficulty"]["satisfied"] is True
    assert report["warnings"] == []
    assert report["bloom_substitutions"] == []
    items = body["items"]
    assert len(items) == 5
    assert [item["knowledge_point_id"] for item in items] == [
        str(scope.kp_a1),
        str(scope.kp_a1),
        str(scope.kp_a1),
        str(scope.kp_b1),
        str(scope.kp_b1),
    ]


@pytest.mark.asyncio
async def test_random_strategy_is_seeded_and_does_not_enforce_difficulty(
    workbook_api: WorkbookApiHarness,
) -> None:
    harness = workbook_api
    scope = harness.scope
    request_body = {
        "subject_id": str(scope.subject),
        "strategy": "random",
        "total_count": 5,
    }
    first = await _preview(harness, request_body)
    second = await _preview(harness, request_body)
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    first_body = first.json()
    second_body = second.json()
    assert [item["question_id"] for item in first_body["items"]] == [
        item["question_id"] for item in second_body["items"]
    ]
    assert first_body["strategy"] == "random"
    report = first_body["report"]
    assert report["strategy"] == "random"
    assert report["difficulty"]["enforced"] is False
    assert report["difficulty"]["target"] is None
    assert report["difficulty"]["satisfied"] is None
    assert sum(report["difficulty"]["actual"].values()) == 5
    assert report["warnings"] == []
    assert all(
        allocation["weight"] == 1.0 for allocation in report["kp_allocations"]
    )

    shortfall = await _preview(
        harness,
        {
            "subject_id": str(scope.subject),
            "strategy": "random",
            "total_count": 5,
            "chapter_ids": [str(scope.chapter_b)],
        },
    )
    assert shortfall.status_code == 200, shortfall.text
    shortfall_report = shortfall.json()["report"]
    assert shortfall_report["actual_count"] == 3
    assert shortfall_report["shortfall"] == 2
    assert shortfall_report["difficulty"]["enforced"] is False
    assert shortfall_report["warnings"] == [
        "题量缺口：目标 5 题，当前题库只能组出 3 题。"
    ]

    created = await _confirm(
        harness,
        {
            **request_body,
            "question_ids": [
                item["question_id"] for item in first_body["items"]
            ],
        },
        key="workbook-random-confirm-0001",
    )
    assert created.status_code == 201, created.text
    created_body = created.json()
    assert created_body["report"] == report
    async with harness.app.state.session_factory() as session:
        exercise = await session.get(
            ExerciseRecord, UUID(created_body["exercise_id"])
        )
        assert exercise is not None
        params = exercise.params_snapshot
        assert params["strategy"] == "random"
        seed = params["selection_seed"]
        assert isinstance(seed, int) and not isinstance(seed, bool)
        assert params["report"] == created_body["report"]
        assert exercise.offline_mode is True


@pytest.mark.asyncio
async def test_confirm_creates_workbook_exercise_and_submit_flow(
    workbook_api: WorkbookApiHarness,
) -> None:
    harness = workbook_api
    scope = harness.scope
    preview = await _preview(
        harness,
        {
            "subject_id": str(scope.subject),
            "strategy": "mastery_driven",
            "total_count": 10,
        },
    )
    assert preview.status_code == 200, preview.text
    preview_body = preview.json()
    preview_items = preview_body["items"]
    assert len(preview_items) == 10
    question_order = [item["question_id"] for item in preview_items]

    response = await _confirm(
        harness,
        {
            "subject_id": str(scope.subject),
            "strategy": "mastery_driven",
            "total_count": 10,
            "question_ids": question_order,
        },
        key="workbook-confirm-create-0001",
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == {
        "exercise_id",
        "source",
        "total_count",
        "item_count",
        "offline_mode",
        "report",
    }
    assert body["source"] == "workbook"
    assert body["total_count"] == 10
    assert body["item_count"] == 10
    assert body["offline_mode"] is True
    assert body["report"] == preview_body["report"]
    exercise_id = UUID(body["exercise_id"])

    async with harness.app.state.session_factory() as session:
        exercise = await session.get(ExerciseRecord, exercise_id)
        assert exercise is not None
        assert exercise.user_id == scope.first_user
        assert exercise.subject_id == scope.subject
        assert exercise.source == "workbook"
        assert exercise.status == "ongoing"
        assert exercise.total_count == 10
        assert exercise.kp_scope_hash is None
        assert exercise.offline_mode is True
        assert exercise.correct_count is None
        assert exercise.submitted_at is None
        params = exercise.params_snapshot
        assert set(params) == {
            "source",
            "strategy",
            "constraints",
            "report",
            "selection_seed",
            "generated_at",
        }
        assert params["source"] == "workbook"
        assert params["strategy"] == "mastery_driven"
        assert params["selection_seed"] is None
        assert params["constraints"] == {
            "subject_id": str(scope.subject),
            "total_count": 10,
            "chapter_ids": [],
            "knowledge_point_ids": [],
        }
        assert params["report"] == body["report"]
        datetime.fromisoformat(str(params["generated_at"]))
        assert params["generated_at"].endswith("+00:00")

        item_rows = list(
            await session.scalars(
                select(ExerciseItemRecord)
                .where(ExerciseItemRecord.exercise_id == exercise_id)
                .order_by(ExerciseItemRecord.seq)
            )
        )
        assert [row.seq for row in item_rows] == list(range(1, 11))
        assert [str(row.question_id) for row in item_rows] == question_order
        for row, preview_item in zip(item_rows, preview_items, strict=True):
            snapshot = row.snapshot
            assert set(snapshot) == {
                "type",
                "stem",
                "options",
                "answer",
                "analysis",
                "error_cause_hint",
                "difficulty",
                "bloom_level",
                "self_assessed_difficulty",
                "knowledge_point_codes",
                "primary_knowledge_point_code",
                "subject_code",
                "quality_score",
                "quality_detail",
                "source_model",
                "disclaimer",
            }
            assert snapshot["type"] == preview_item["type"]
            assert snapshot["stem"] == preview_item["stem"]
            assert snapshot["options"] == preview_item["options"]
            assert snapshot["difficulty"] == preview_item["difficulty"]
            assert snapshot["bloom_level"] == preview_item["bloom_level"]
            assert snapshot["analysis"] == "解析说明"
            assert snapshot["subject_code"] == "python"
            assert snapshot["disclaimer"] == "AI 生成，仅供练习参考"
            assert snapshot["quality_score"] == 4.0
            assert snapshot["quality_detail"] == {"total": 4.0}
            assert snapshot["source_model"] == "deepseek-flash"
            assert snapshot["primary_knowledge_point_code"] in snapshot["knowledge_point_codes"]
            assert snapshot["knowledge_point_codes"][0] == snapshot["primary_knowledge_point_code"]

        first_question_id = item_rows[0].question_id
        await session.execute(
            update(QuestionRecord)
            .where(QuestionRecord.id == first_question_id)
            .values(stem="已被修改的题干", answer={"correct_keys": ["B"]})
        )
        await session.commit()

    detail = await harness.client.get(
        f"/api/v1/exercises/{exercise_id}",
        headers=harness.first_student,
    )
    assert detail.status_code == 200, detail.text
    detail_body = detail.json()
    assert detail_body["id"] == str(exercise_id)
    assert detail_body["source"] == "workbook"
    assert detail_body["status"] == "ongoing"
    assert detail_body["total_count"] == 10
    assert detail_body["item_count"] == 10
    detail_items = detail_body["items"]
    assert len(detail_items) == 10
    assert detail_items[0]["stem"] == preview_items[0]["stem"]
    assert detail_items[0]["stem"] != "已被修改的题干"
    assert detail_items[0]["disclaimer"] == "AI 生成，仅供练习参考"
    assert detail_items[0]["knowledge_point_codes"][0] == detail_items[0][
        "primary_knowledge_point_code"
    ]

    history = await harness.client.get(
        "/api/v1/exercises",
        headers=harness.first_student,
        params={"status": "ongoing"},
    )
    assert history.status_code == 200, history.text
    history_items = history.json()["items"]
    history_item = next(
        item for item in history_items if item["id"] == str(exercise_id)
    )
    assert history_item["source"] == "workbook"
    assert history_item["status"] == "ongoing"
    assert history_item["item_count"] == 10
    assert history_item["correct_count"] is None

    reference_item_ids = {
        item["id"]
        for item in detail_items
        if item["type"] in {"short_answer", "coding"}
    }
    assert len(reference_item_ids) >= 1
    submit_payload = {
        "answers": [
            {
                "item_id": item["id"],
                "answer": (
                    {
                        "keys": [],
                        "judge_value": None,
                        "blanks": [],
                        "text": "可自动组卷的参考评分题作答内容。",
                    }
                    if item["id"] in reference_item_ids
                    else {"keys": ["A"]}
                ),
            }
            for item in detail_items
        ]
    }
    submit = await harness.client.post(
        f"/api/v1/exercises/{exercise_id}/submit",
        headers=_headers(harness.first_student, "workbook-submit-0001"),
        json=submit_payload,
    )
    assert submit.status_code == 200, submit.text
    submit_body = submit.json()
    expected_correct = 10 - len(reference_item_ids)
    assert submit_body["correct_count"] == expected_correct
    assert submit_body["total"] == 10
    assert submit_body["reference_pending"] == len(reference_item_ids)
    assert submit_body["reference_failed"] == 0
    assert all(
        item["is_correct"]
        for item in submit_body["items"]
        if item["item_id"] not in reference_item_ids
    )
    assert all(
        item["reference_grade"]["status"] == "pending"
        and item["is_correct"] is False
        for item in submit_body["items"]
        if item["item_id"] in reference_item_ids
    )
    assert len(submit_body["mastery_changes"]) > 0

    submitted_history = await harness.client.get(
        "/api/v1/exercises",
        headers=harness.first_student,
        params={"status": "submitted"},
    )
    assert submitted_history.status_code == 200, submitted_history.text
    submitted_item = next(
        item
        for item in submitted_history.json()["items"]
        if item["id"] == str(exercise_id)
    )
    assert submitted_item["source"] == "workbook"
    assert submitted_item["status"] == "submitted"
    assert submitted_item["correct_count"] == expected_correct
    async with harness.app.state.session_factory() as session:
        answer_count = int(
            await session.scalar(
                select(func.count())
                .select_from(AnswerRecord)
                .where(AnswerRecord.exercise_item_id.in_([item["id"] for item in detail_items]))
            )
            or 0
        )
        assert answer_count == 10


@pytest.mark.asyncio
async def test_confirm_idempotency_replay_conflict_and_expiry(
    workbook_api: WorkbookApiHarness,
) -> None:
    harness = workbook_api
    scope = harness.scope
    preview = await _preview(
        harness,
        {
            "subject_id": str(scope.subject),
            "total_count": 5,
        },
    )
    assert preview.status_code == 200, preview.text
    question_ids = [item["question_id"] for item in preview.json()["items"]]
    body: dict[str, object] = {
        "subject_id": str(scope.subject),
        "strategy": "mastery_driven",
        "total_count": 5,
        "question_ids": question_ids,
    }

    missing = await _confirm(harness, body, key=None)
    assert missing.status_code == 400
    assert missing.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"
    short = await _confirm(harness, body, key="short")
    assert short.status_code == 400
    assert short.json()["code"] == "IDEMPOTENCY_KEY_INVALID"
    invalid_chars = await _confirm(harness, body, key="invalid key with spaces!")
    assert invalid_chars.status_code == 400
    assert invalid_chars.json()["code"] == "IDEMPOTENCY_KEY_INVALID"

    key = "workbook-confirm-idempotency-01"
    first = await _confirm(harness, body, key=key)
    assert first.status_code == 201, first.text
    first_body = first.json()
    exercise_id = UUID(first_body["exercise_id"])
    replay = await _confirm(harness, body, key=key)
    assert replay.status_code == 201, replay.text
    assert replay.json() == first_body
    async with harness.app.state.session_factory() as session:
        exercise_count = int(
            await session.scalar(
                select(func.count()).select_from(ExerciseRecord)
            )
            or 0
        )
        idempotency_count = int(
            await session.scalar(
                select(func.count()).select_from(IdempotencyRecord)
            )
            or 0
        )
        assert exercise_count == 1
        assert idempotency_count == 1
        record = await session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.user_id == scope.first_user,
                IdempotencyRecord.operation == "workbook.create",
                IdempotencyRecord.idempotency_key == key,
            )
        )
        assert record is not None
        assert record.resource_type == "exercise"
        assert record.resource_id == exercise_id

    conflict = await _confirm(
        harness,
        {**body, "question_ids": list(reversed(question_ids))},
        key=key,
    )
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"
    async with harness.app.state.session_factory() as session:
        assert int(
            await session.scalar(
                select(func.count()).select_from(ExerciseRecord)
            )
            or 0
        ) == 1

    async with harness.app.state.session_factory() as session:
        record = await session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.user_id == scope.first_user,
                IdempotencyRecord.operation == "workbook.create",
                IdempotencyRecord.idempotency_key == key,
            )
        )
        assert record is not None
        record.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await session.commit()

    expired_request = {**body, "total_count": 6}
    rebuilt = await _confirm(harness, expired_request, key=key)
    assert rebuilt.status_code == 201, rebuilt.text
    rebuilt_body = rebuilt.json()
    rebuilt_id = UUID(rebuilt_body["exercise_id"])
    assert rebuilt_id != exercise_id
    async with harness.app.state.session_factory() as session:
        exercises = list(
            await session.scalars(select(ExerciseRecord).order_by(ExerciseRecord.id))
        )
        assert len(exercises) == 2
        record = await session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.user_id == scope.first_user,
                IdempotencyRecord.operation == "workbook.create",
                IdempotencyRecord.idempotency_key == key,
            )
        )
        assert record is not None
        assert record.resource_id == rebuilt_id
        assert record.request_hash == (
            await session.scalar(
                select(IdempotencyRecord.request_hash).where(
                    IdempotencyRecord.id == record.id
                )
            )
        )
        assert record.expires_at > datetime.now(UTC)
        count = int(
            await session.scalar(
                select(func.count())
                .select_from(IdempotencyRecord)
                .where(
                    IdempotencyRecord.user_id == scope.first_user,
                    IdempotencyRecord.operation == "workbook.create",
                    IdempotencyRecord.idempotency_key == key,
                )
            )
            or 0
        )
        assert count == 1

    # 同一幂等键按用户隔离：另一名学生使用相同键不会复用他人练习。
    shared_preview = await _preview(
        harness,
        {"subject_id": str(scope.subject), "total_count": 5},
        auth=harness.second_student,
    )
    assert shared_preview.status_code == 200, shared_preview.text
    shared_ids = [
        item["question_id"]
        for item in shared_preview.json()["items"]
        if item["source"] == "shared"
    ][:1]
    second = await _confirm(
        harness,
        {
            "subject_id": str(scope.subject),
            "strategy": "mastery_driven",
            "total_count": 5,
            "question_ids": shared_ids,
        },
        key=key,
        auth=harness.second_student,
    )
    assert second.status_code == 201, second.text
    assert second.json()["exercise_id"] != str(rebuilt_id)


@pytest.mark.asyncio
async def test_confirm_validation_errors_unavailable_and_selection_invalid(
    workbook_api: WorkbookApiHarness,
) -> None:
    harness = workbook_api
    scope = harness.scope
    preview = await _preview(
        harness,
        {"subject_id": str(scope.subject), "total_count": 5},
    )
    assert preview.status_code == 200, preview.text
    selected_ids = [item["question_id"] for item in preview.json()["items"]]
    assert len(selected_ids) == 5
    body: dict[str, object] = {
        "subject_id": str(scope.subject),
        "strategy": "mastery_driven",
        "total_count": 5,
        "question_ids": selected_ids,
    }

    empty = await _confirm(
        harness,
        {**body, "question_ids": []},
        key="workbook-invalid-0001",
    )
    assert empty.status_code == 422
    assert empty.json()["code"] == "VALIDATION_ERROR"
    too_many_list = await _confirm(
        harness,
        {
            **body,
            "question_ids": [str(uuid4()) for _ in range(31)],
        },
        key="workbook-invalid-0002",
    )
    assert too_many_list.status_code == 422
    assert too_many_list.json()["code"] == "VALIDATION_ERROR"
    bad_total = await _confirm(
        harness,
        {**body, "total_count": 4},
        key="workbook-invalid-0003",
    )
    assert bad_total.status_code == 422
    assert bad_total.json()["code"] == "VALIDATION_ERROR"

    over_total = await _confirm(
        harness,
        {
            **body,
            "question_ids": [*selected_ids, str(scope.questions["a1_adv_und"])],
        },
        key="workbook-invalid-0004",
    )
    assert over_total.status_code == 422, over_total.text
    assert over_total.json()["code"] == "PAPER_SELECTION_INVALID"

    duplicate = await _confirm(
        harness,
        {**body, "question_ids": [selected_ids[0], selected_ids[0]]},
        key="workbook-invalid-0005",
    )
    assert duplicate.status_code == 422, duplicate.text
    assert duplicate.json()["code"] == "PAPER_SELECTION_INVALID"

    async with harness.app.state.session_factory() as session:
        duplicate_stem = f"重复题干 {uuid4()}"
        duplicate_ids = []
        for _ in range(2):
            duplicate_ids.append(
                await _add_question(
                    session,
                    question_id=uuid4(),
                    subject_id=scope.subject,
                    owner_id=scope.second_user,
                    primary_kp_id=scope.kp_a1,
                    stem=duplicate_stem,
                )
            )
        await session.commit()
    duplicate_content = await _confirm(
        harness,
        {
            **body,
            "question_ids": [str(value) for value in duplicate_ids],
        },
        key="workbook-invalid-0006",
    )
    assert duplicate_content.status_code == 422, duplicate_content.text
    assert duplicate_content.json()["code"] == "PAPER_SELECTION_INVALID"

    missing_id = uuid4()
    unavailable = await _confirm(
        harness,
        {**body, "question_ids": [selected_ids[0], str(missing_id)]},
        key="workbook-invalid-0007",
    )
    assert unavailable.status_code == 409, unavailable.text
    assert unavailable.json()["code"] == "PAPER_QUESTION_UNAVAILABLE"
    assert unavailable.json()["details"] == {
        "question_ids": [str(missing_id)]
    }

    outside_scope_preview = await _preview(
        harness,
        {
            "subject_id": str(scope.subject),
            "total_count": 5,
            "chapter_ids": [str(scope.chapter_b)],
        },
    )
    assert outside_scope_preview.status_code == 200, outside_scope_preview.text
    outside_scope = await _confirm(
        harness,
        {
            "subject_id": str(scope.subject),
            "strategy": "mastery_driven",
            "total_count": 5,
            "chapter_ids": [str(scope.chapter_b)],
            "question_ids": [str(scope.questions["a1_basic_und"])],
        },
        key="workbook-invalid-0008",
    )
    assert outside_scope.status_code == 409, outside_scope.text
    assert outside_scope.json()["code"] == "PAPER_QUESTION_UNAVAILABLE"
    assert outside_scope.json()["details"] == {
        "question_ids": [str(scope.questions["a1_basic_und"])]
    }

    other_private = await _confirm(
        harness,
        {
            **body,
            "question_ids": [str(scope.questions["other_private_a1"])],
        },
        key="workbook-invalid-0009",
    )
    assert other_private.status_code == 409, other_private.text
    assert other_private.json()["details"] == {
        "question_ids": [str(scope.questions["other_private_a1"])]
    }

    async with harness.app.state.session_factory() as session:
        await session.execute(
            update(QuestionRecord)
            .where(QuestionRecord.id == scope.questions["a1_basic_und"])
            .values(status="suspended")
        )
        await session.commit()
    suspended = await _confirm(
        harness,
        {**body, "question_ids": [str(scope.questions["a1_basic_und"])]},
        key="workbook-invalid-0010",
    )
    assert suspended.status_code == 409, suspended.text
    assert suspended.json()["code"] == "PAPER_QUESTION_UNAVAILABLE"
    assert suspended.json()["details"] == {
        "question_ids": [str(scope.questions["a1_basic_und"])]
    }

    unauth = await _confirm(harness, body, key="workbook-invalid-0011", auth={})
    assert unauth.status_code == 401


@pytest.mark.asyncio
async def test_confirm_allows_recently_answered_and_partial_selection(
    workbook_api: WorkbookApiHarness,
) -> None:
    harness = workbook_api
    scope = harness.scope
    now = datetime.now(UTC)
    async with harness.app.state.session_factory() as session:
        await _add_answer_for_question(
            session,
            user_id=scope.first_user,
            subject_id=scope.subject,
            question_id=scope.questions["a1_basic_und"],
            created_at=now - timedelta(days=3),
            is_correct=False,
        )
        await session.commit()

    preview = await _preview(
        harness,
        {"subject_id": str(scope.subject), "total_count": 5},
    )
    assert preview.status_code == 200, preview.text
    preview_body = preview.json()
    assert str(scope.questions["a1_basic_und"]) not in {
        item["question_id"] for item in preview_body["items"]
    }
    assert preview_body["report"]["pool"]["excluded_recent"] == 1

    response = await _confirm(
        harness,
        {
            "subject_id": str(scope.subject),
            "strategy": "mastery_driven",
            "total_count": 5,
            "question_ids": [str(scope.questions["a1_basic_und"])],
        },
        key="workbook-partial-recent-0001",
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["total_count"] == 1
    assert body["item_count"] == 1
    report = body["report"]
    assert report["target_count"] == 5
    assert report["actual_count"] == 1
    assert report["shortfall"] == 4
    assert report["pool"] == {
        "available": 10,
        "shared": 9,
        "personal": 1,
        "excluded_recent": 1,
    }
    assert report["warnings"][0] == "题量缺口：目标 5 题，当前题库只能组出 1 题。"
    async with harness.app.state.session_factory() as session:
        exercise = await session.get(
            ExerciseRecord, UUID(body["exercise_id"])
        )
        assert exercise is not None
        assert exercise.total_count == 1
        items = list(
            await session.scalars(
                select(ExerciseItemRecord).where(
                    ExerciseItemRecord.exercise_id == exercise.id
                )
            )
        )
        assert len(items) == 1
        assert items[0].question_id == scope.questions["a1_basic_und"]
        assert items[0].seq == 1


@pytest.mark.asyncio
async def test_preview_difficulty_gradient_enforces_ratio_and_ignores_mastery(
    workbook_api: WorkbookApiHarness,
) -> None:
    harness = workbook_api
    scope = harness.scope
    preview = await _preview(
        harness,
        {
            "subject_id": str(scope.subject),
            "strategy": "difficulty_gradient",
            "total_count": 10,
        },
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["strategy"] == "difficulty_gradient"
    assert len(body["items"]) == 10
    report = body["report"]
    assert report["difficulty"] == {
        "enforced": True,
        "target": {"basic": 6, "intermediate": 3, "advanced": 1},
        "actual": {"basic": 6, "intermediate": 3, "advanced": 1},
        "satisfied": True,
    }
    assert report["warnings"] == []
    allocations = {
        item["knowledge_point_id"]: item for item in report["kp_allocations"]
    }
    point_ids = (scope.kp_a1, scope.kp_a2, scope.kp_b1)
    assert [allocations[str(kp_id)]["quota"] for kp_id in point_ids] == [4, 3, 3]
    assert {
        allocations[str(kp_id)]["weight"] for kp_id in point_ids
    } == {1.0}
    assert {
        allocations[str(kp_id)]["prerequisite_boosted"] for kp_id in point_ids
    } == {False}


@pytest.mark.asyncio
async def test_confirm_preserves_submitted_order_as_item_seq(
    workbook_api: WorkbookApiHarness,
) -> None:
    harness = workbook_api
    scope = harness.scope
    preview = await _preview(
        harness,
        {"subject_id": str(scope.subject), "total_count": 5},
    )
    assert preview.status_code == 200, preview.text
    ordered = [item["question_id"] for item in preview.json()["items"]]
    assert len(ordered) == 5
    submitted = list(reversed(ordered))

    response = await _confirm(
        harness,
        {
            "subject_id": str(scope.subject),
            "strategy": "mastery_driven",
            "total_count": 5,
            "question_ids": submitted,
        },
        key="workbook-submit-order-0001",
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["item_count"] == 5
    async with harness.app.state.session_factory() as session:
        items = list(
            await session.scalars(
                select(ExerciseItemRecord)
                .where(
                    ExerciseItemRecord.exercise_id == UUID(body["exercise_id"])
                )
                .order_by(ExerciseItemRecord.seq)
            )
        )
    assert [row.seq for row in items] == [1, 2, 3, 4, 5]
    assert [str(row.question_id) for row in items] == submitted


@pytest.mark.asyncio
async def test_preview_empty_pool_returns_gap_report(
    workbook_api: WorkbookApiHarness,
) -> None:
    harness = workbook_api
    subject_empty = uuid4()
    chapter_subject_empty = uuid4()
    point_empty = uuid4()
    async with harness.app.state.session_factory() as session:
        session.add(
            SubjectRecord(
                id=subject_empty,
                code="empty-course",
                name="空题库课程",
                description=None,
                sort_order=3,
                is_active=True,
            )
        )
        await session.flush()
        session.add(
            ChapterRecord(
                id=chapter_subject_empty,
                subject_id=subject_empty,
                code="only-chapter",
                name="唯一章节",
                description=None,
                sort_order=0,
                is_active=True,
            )
        )
        await session.flush()
        session.add(
            _kp(
                point_empty,
                subject=subject_empty,
                chapter=chapter_subject_empty,
                code="empty.point",
                name="空考点",
                bloom_levels=["understand"],
                sort_order=0,
            )
        )
        await session.commit()

    response = await _preview(harness, {"subject_id": str(subject_empty)})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["items"] == []
    report = body["report"]
    assert report["target_count"] == 15
    assert report["actual_count"] == 0
    assert report["shortfall"] == 15
    assert report["offline_mode"] is True
    assert report["pool"] == {
        "available": 0,
        "shared": 0,
        "personal": 0,
        "excluded_recent": 0,
    }
    assert report["uncovered_kps"] == [
        {
            "knowledge_point_id": str(point_empty),
            "kp_code": "empty.point",
            "kp_name": "空考点",
        }
    ]
    assert report["difficulty"]["actual"] == {
        "basic": 0,
        "intermediate": 0,
        "advanced": 0,
    }
    assert report["difficulty"]["satisfied"] is False
    assert report["warnings"] == [
        "题量缺口：目标 15 题，当前题库只能组出 0 题。",
        "考点覆盖缺口：1 个所选考点没有可用题目。",
        "难度配比未达标：基础 0 题（目标 9 题）、提高 0 题（目标 4 题）、综合 0 题（目标 2 题）。",
    ]


@pytest.mark.asyncio
async def test_load_paper_data_query_count_is_constant(
    workbook_api: WorkbookApiHarness,
) -> None:
    harness = workbook_api
    scope = harness.scope
    now = datetime.now(UTC)
    engine = harness.app.state.engine
    statements: list[str] = []

    def before_cursor_execute(
        _connection,
        _cursor,
        statement,
        _parameters,
        _context,
        _executemany,
    ) -> None:
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", before_cursor_execute)
    command = PaperRequest(
        subject_id=scope.subject,
        strategy=PaperStrategy.MASTERY_DRIVEN,
        total_count=15,
        chapter_ids=(),
        knowledge_point_ids=(),
    )
    try:
        async with harness.app.state.session_factory() as session:
            many = await load_paper_data(
                session,
                user_id=scope.first_user,
                command=command,
                now=now,
            )
        many_queries = list(statements)
        assert len(many.points) == 3
        assert len(many.candidates) == 11
        assert len(many_queries) == 10

        async with harness.app.state.session_factory() as session:
            await session.execute(
                update(KnowledgePointRecord)
                .where(
                    KnowledgePointRecord.id.in_(
                        [scope.kp_a2, scope.kp_b1]
                    )
                )
                .values(is_active=False)
            )
            await session.commit()

        statements.clear()
        async with harness.app.state.session_factory() as session:
            single = await load_paper_data(
                session,
                user_id=scope.first_user,
                command=command,
                now=now,
            )
        single_queries = list(statements)
    finally:
        event.remove(
            engine.sync_engine,
            "before_cursor_execute",
            before_cursor_execute,
        )

    assert [point.kp_id for point in single.points] == [scope.kp_a1]
    assert len(single.candidates) == 5
    assert len(single_queries) == len(many_queries) == 10


@pytest.mark.asyncio
async def test_concurrent_same_key_creates_one_exercise(
    workbook_api: WorkbookApiHarness,
) -> None:
    harness = workbook_api
    scope = harness.scope
    preview = await _preview(
        harness,
        {"subject_id": str(scope.subject), "total_count": 5},
    )
    assert preview.status_code == 200, preview.text
    question_ids = [item["question_id"] for item in preview.json()["items"]]
    body: dict[str, object] = {
        "subject_id": str(scope.subject),
        "strategy": "mastery_driven",
        "total_count": 5,
        "question_ids": question_ids,
    }
    key = "workbook-concurrent-key-0001"
    first, second = await asyncio.gather(
        _confirm(harness, body, key=key),
        _confirm(harness, body, key=key),
    )
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert first.json() == second.json()
    async with harness.app.state.session_factory() as session:
        exercise_count = int(
            await session.scalar(
                select(func.count()).select_from(ExerciseRecord)
            )
            or 0
        )
        item_count = int(
            await session.scalar(
                select(func.count()).select_from(ExerciseItemRecord)
            )
            or 0
        )
        record_count = int(
            await session.scalar(
                select(func.count()).select_from(IdempotencyRecord)
            )
            or 0
        )
        assert exercise_count == 1
        assert item_count == 5
        assert record_count == 1
