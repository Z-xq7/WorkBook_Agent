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
from sqlalchemy import func, select, update

from app.core.config import Settings
from app.core.security import PasswordHasher
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.db import UserRecord
from app.infrastructure.generation_models import GenerationTaskRecord, IdempotencyRecord
from app.infrastructure.knowledge_models import (
    AuditLogRecord,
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
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "workbook manual api integration password"
SHARED_STEM = "重复题干哈希用于去重测试"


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
class ManualScope:
    first_user: UUID
    second_user: UUID
    subject: UUID
    subject_disabled: UUID
    chapter_one: UUID
    chapter_two: UUID
    kp1: UUID
    kp2: UUID
    kp3: UUID
    questions: dict[str, UUID]


@dataclass(frozen=True)
class ManualHarness:
    client: httpx.AsyncClient
    app: object
    scope: ManualScope
    first: dict[str, str]
    second: dict[str, str]


def _point(
    kp_id: UUID,
    *,
    subject: UUID,
    chapter: UUID,
    code: str,
    name: str,
    sort_order: int,
) -> KnowledgePointRecord:
    return KnowledgePointRecord(
        id=kp_id,
        subject_id=subject,
        chapter_id=chapter,
        code=code,
        name=name,
        description=None,
        reference_difficulty="basic",
        bloom_levels=["remember", "understand"],
        sort_order=sort_order,
        is_active=True,
    )


async def _add_question(
    session,
    *,
    question_id: UUID,
    subject_id: UUID,
    owner_id: UUID,
    primary_kp_id: UUID,
    question_type: str = "single_choice",
    difficulty: str = "basic",
    bloom_level: str = "understand",
    status: str = "active",
    visibility: str = "public",
    stem: str | None = None,
    stem_hash: str | None = None,
    quality_score: Decimal = Decimal("4.00"),
    created_at: datetime | None = None,
    embedding: list[float] | None = None,
) -> UUID:
    text = stem or f"手动组卷测试题目 {question_id.hex[:8]}"
    options = (
        []
        if question_type in {"fill_blank", "short_answer", "coding"}
        else [
            {"key": "A", "text": "选项 A"},
            {"key": "B", "text": "选项 B"},
            {"key": "C", "text": "选项 C"},
            {"key": "D", "text": "选项 D"},
        ]
    )
    answer: dict[str, object] = {
        "correct_keys": ["A"],
        "blank_answers": [],
        "judge_value": None,
        "reference_points": ["要点一", "要点二", "要点三"],
    }
    if question_type in {"short_answer", "coding"}:
        answer["reference_answer"] = "参考答案内容"
    now = datetime.now(UTC)
    session.add(
        QuestionRecord(
            id=question_id,
            parent_question_id=None,
            subject_id=subject_id,
            type=question_type,
            stem=text,
            normalized_stem_hash=stem_hash
            or hashlib.sha256(text.encode("utf-8")).hexdigest(),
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
            quality_detail={"total": float(quality_score)},
            status=status,
            version=1,
            embedding=embedding,
            embedding_model="fake-embedding" if embedding is not None else None,
            embedding_dimension=1024 if embedding is not None else None,
            is_deleted=False,
            created_by=owner_id,
            created_at=created_at or now,
            updated_at=created_at or now,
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
    await session.flush()
    return question_id


async def _mark_recently_answered(
    session,
    *,
    user_id: UUID,
    subject_id: UUID,
    question_id: UUID,
    now: datetime,
) -> None:
    exercise_id, item_id = uuid4(), uuid4()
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
            id=item_id,
            exercise_id=exercise_id,
            question_id=question_id,
            snapshot={},
            seq=1,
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
            is_correct=True,
            score=Decimal("1"),
            error_cause=None,
            difficulty="basic",
            bloom_level="understand",
            attribution=None,
            is_review=False,
            duration_ms=None,
            created_at=now,
        )
    )
    await session.flush()


@pytest.fixture
async def manual_api(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[ManualHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={"database_url": test_database_url}
    )
    app = create_app(settings)
    first_user, second_user = uuid4(), uuid4()
    subject, subject_disabled = uuid4(), uuid4()
    chapter_one, chapter_two = uuid4(), uuid4()
    kp1, kp2, kp3 = uuid4(), uuid4(), uuid4()
    password_hash = PasswordHasher().hash(PASSWORD)
    now = datetime.now(UTC)
    questions: dict[str, UUID] = {}
    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=first_user,
                    login="manual-api-0@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                UserRecord(
                    id=second_user,
                    login="manual-api-1@example.com",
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
                    id=subject_disabled,
                    code="disabled-course",
                    name="停用课程",
                    description=None,
                    sort_order=1,
                    is_active=False,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                ChapterRecord(
                    id=chapter_one,
                    subject_id=subject,
                    code="loops",
                    name="循环结构",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
                ChapterRecord(
                    id=chapter_two,
                    subject_id=subject,
                    code="functions",
                    name="函数",
                    description=None,
                    sort_order=1,
                    is_active=True,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                _point(
                    kp1,
                    subject=subject,
                    chapter=chapter_one,
                    code="loops.for",
                    name="for 循环",
                    sort_order=0,
                ),
                _point(
                    kp2,
                    subject=subject,
                    chapter=chapter_one,
                    code="loops.while",
                    name="while 循环",
                    sort_order=1,
                ),
                _point(
                    kp3,
                    subject=subject,
                    chapter=chapter_two,
                    code="func.arg",
                    name="函数参数",
                    sort_order=0,
                ),
            ]
        )
        await session.flush()

        async def add(key: str, **kwargs: object) -> None:
            question_id = uuid4()
            questions[key] = await _add_question(
                session,
                question_id=question_id,
                subject_id=kwargs.pop("subject_id", subject),  # type: ignore[arg-type]
                owner_id=kwargs.pop("owner_id", second_user),  # type: ignore[arg-type]
                primary_kp_id=kwargs.pop("primary_kp_id"),  # type: ignore[arg-type]
                **kwargs,  # type: ignore[arg-type]
            )

        await add("k1_a", primary_kp_id=kp1, stem="for 循环基础题 A")
        await add("k1_b", primary_kp_id=kp1, stem="for 循环基础题 B")
        await add("k1_c", primary_kp_id=kp1, stem="for 循环已答题 C")
        await add(
            "k1_judge",
            primary_kp_id=kp1,
            question_type="judge",
            stem="for 循环判断题 D",
        )
        await add("k2_a", primary_kp_id=kp2, stem="while 循环基础题 A")
        await add("k2_b", primary_kp_id=kp2, stem="while 循环基础题 B")
        await add(
            "k2_judge",
            primary_kp_id=kp2,
            question_type="judge",
            stem="while 循环判断题 C",
        )
        await add("k3_a", primary_kp_id=kp3, stem="函数参数基础题 A")
        await add(
            "personal",
            primary_kp_id=kp1,
            owner_id=first_user,
            status="auto_passed",
            visibility="private",
            stem="我的私有题 for 循环",
        )
        await add(
            "other_private",
            primary_kp_id=kp1,
            owner_id=second_user,
            status="auto_passed",
            visibility="private",
            stem="他人私有题 for 循环",
        )
        await add(
            "dup_1",
            primary_kp_id=kp1,
            stem=SHARED_STEM,
            stem_hash=hashlib.sha256(SHARED_STEM.encode("utf-8")).hexdigest(),
        )
        await add(
            "dup_2",
            primary_kp_id=kp1,
            stem=SHARED_STEM,
            stem_hash=hashlib.sha256(SHARED_STEM.encode("utf-8")).hexdigest(),
        )
        await add(
            "short_answer",
            primary_kp_id=kp1,
            question_type="short_answer",
            stem="简答题可进入候选",
        )
        await add(
            "suspended",
            primary_kp_id=kp1,
            status="suspended",
            stem="停用题不应进入候选",
        )
        await _mark_recently_answered(
            session,
            user_id=first_user,
            subject_id=subject,
            question_id=questions["k1_c"],
            now=now,
        )
        await session.commit()

    scope = ManualScope(
        first_user=first_user,
        second_user=second_user,
        subject=subject,
        subject_disabled=subject_disabled,
        chapter_one=chapter_one,
        chapter_two=chapter_two,
        kp1=kp1,
        kp2=kp2,
        kp3=kp3,
        questions=questions,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        first = await _sign_in(client, "manual-api-0@example.com")
        second = await _sign_in(client, "manual-api-1@example.com")
        yield ManualHarness(
            client=client,
            app=app,
            scope=scope,
            first=first,
            second=second,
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


def _body(
    scope: ManualScope,
    *,
    total_count: int = 5,
    question_ids: list[UUID] | None = None,
    scope_ids: dict[str, object] | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "subject_id": str(scope.subject),
        "strategy": "mastery_driven",
        "total_count": total_count,
        "chapter_ids": [],
        "knowledge_point_ids": [],
    }
    if scope_ids is not None:
        payload.update(scope_ids)
    if question_ids is not None:
        payload["question_ids"] = [str(value) for value in question_ids]
    return payload


async def _preview(
    harness: ManualHarness,
    payload: dict[str, object],
    *,
    auth: dict[str, str] | None = None,
) -> httpx.Response:
    return await harness.client.post(
        "/api/v1/exercises/preview",
        headers=_headers(harness.first if auth is None else auth),
        json=payload,
    )


async def _candidates(
    harness: ManualHarness,
    payload: dict[str, object],
    *,
    auth: dict[str, str] | None = None,
) -> httpx.Response:
    return await harness.client.post(
        "/api/v1/exercises/candidates",
        headers=_headers(harness.first if auth is None else auth),
        json=payload,
    )


async def _confirm(
    harness: ManualHarness,
    payload: dict[str, object],
    *,
    key: str,
    auth: dict[str, str] | None = None,
) -> httpx.Response:
    return await harness.client.post(
        "/api/v1/exercises",
        headers=_headers(harness.first if auth is None else auth, key),
        json=payload,
    )


async def _supplement(
    harness: ManualHarness,
    exercise_id: UUID,
    *,
    key: str | None,
    auth: dict[str, str] | None = None,
) -> httpx.Response:
    return await harness.client.post(
        f"/api/v1/exercises/{exercise_id}/supplement",
        headers=_headers(harness.first if auth is None else auth, key),
    )


async def _create_gap_exercise(
    harness: ManualHarness,
    *,
    key: str,
    total_count: int = 6,
    question_keys: tuple[str, ...] = ("k1_a", "k1_b", "k2_a"),
    scope_ids: dict[str, object] | None = None,
) -> dict[str, object]:
    scope = harness.scope
    payload = _body(
        scope,
        total_count=total_count,
        question_ids=[scope.questions[item] for item in question_keys],
        scope_ids=scope_ids
        if scope_ids is not None
        else {"chapter_ids": [str(scope.chapter_one)]},
    )
    response = await _confirm(harness, payload, key=key)
    assert response.status_code == 201, response.text
    return response.json()


async def _table_counts(harness: ManualHarness) -> dict[str, int]:
    models = {
        "questions": QuestionRecord,
        "question_kp": QuestionKnowledgePointRecord,
        "exercises": ExerciseRecord,
        "exercise_items": ExerciseItemRecord,
        "answer_records": AnswerRecord,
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


async def test_selection_preview_reorders_and_recomputes_report(
    manual_api: ManualHarness,
) -> None:
    harness = manual_api
    scope = harness.scope
    auto = await _preview(
        harness,
        _body(scope, total_count=6, scope_ids={"chapter_ids": [str(scope.chapter_one)]}),
    )
    assert auto.status_code == 200, auto.text
    auto_report = auto.json()["report"]

    counts_before = await _table_counts(harness)
    desired = [scope.questions["k2_a"], scope.questions["k1_a"], scope.questions["k1_judge"]]
    response = await _preview(
        harness,
        _body(
            scope,
            total_count=6,
            question_ids=desired,
            scope_ids={"chapter_ids": [str(scope.chapter_one)]},
        ),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert [item["question_id"] for item in body["items"]] == [
        str(value) for value in desired
    ]
    assert [item["seq"] for item in body["items"]] == [1, 2, 3]
    assert body["items"][0]["knowledge_point_code"] == "loops.while"
    assert body["items"][0]["source"] == "shared"
    assert "answer" not in body["items"][0]
    assert "analysis" not in body["items"][0]

    report = body["report"]
    assert report["target_count"] == 6
    assert report["actual_count"] == 3
    assert report["shortfall"] == 3
    assert report["offline_mode"] is True
    assert any("题量缺口：目标 6 题" in item for item in report["warnings"])
    assert sum(report["difficulty"]["actual"].values()) == 3
    assert [item["quota"] for item in report["kp_allocations"]] == [
        item["quota"] for item in auto_report["kp_allocations"]
    ]
    assert [item["weight"] for item in report["kp_allocations"]] == [
        item["weight"] for item in auto_report["kp_allocations"]
    ]
    assert report["difficulty"]["target"] == auto_report["difficulty"]["target"]
    assert report["dedup_skipped"] == 0
    assert await _table_counts(harness) == counts_before

    recent = await _preview(
        harness,
        _body(
            scope,
            total_count=5,
            question_ids=[scope.questions["k1_c"]],
            scope_ids={"knowledge_point_ids": [str(scope.kp1)]},
        ),
    )
    assert recent.status_code == 200, recent.text
    assert recent.json()["items"][0]["question_id"] == str(scope.questions["k1_c"])


async def test_selection_preview_validations(manual_api: ManualHarness) -> None:
    harness = manual_api
    scope = harness.scope
    base = _body(scope, total_count=5, scope_ids={"chapter_ids": [str(scope.chapter_one)]})

    empty = await _preview(harness, {**base, "question_ids": []})
    assert empty.status_code == 422
    assert empty.json()["code"] == "VALIDATION_ERROR"

    too_many_request = await _preview(
        harness,
        {
            **base,
            "question_ids": [str(uuid4()) for _ in range(31)],
        },
    )
    assert too_many_request.status_code == 422
    assert too_many_request.json()["code"] == "VALIDATION_ERROR"

    selected_six = [
        scope.questions[key]
        for key in ("k1_a", "k1_b", "k2_a", "k2_b", "k1_judge", "k2_judge")
    ]
    over = await _preview(harness, {**base, "question_ids": [str(v) for v in selected_six]})
    assert over.status_code == 422
    assert over.json()["code"] == "PAPER_SELECTION_INVALID"

    duplicated = await _preview(
        harness,
        {
            **base,
            "question_ids": [
                str(scope.questions["k1_a"]),
                str(scope.questions["k1_a"]),
            ],
        },
    )
    assert duplicated.status_code == 422
    assert duplicated.json()["code"] == "PAPER_SELECTION_INVALID"

    hash_duplicated = await _preview(
        harness,
        {
            **base,
            "question_ids": [
                str(scope.questions["dup_1"]),
                str(scope.questions["dup_2"]),
            ],
        },
    )
    assert hash_duplicated.status_code == 422
    assert hash_duplicated.json()["code"] == "PAPER_SELECTION_INVALID"

    other_private = await _preview(
        harness,
        {**base, "question_ids": [str(scope.questions["other_private"])]},
    )
    assert other_private.status_code == 409
    assert other_private.json()["code"] == "PAPER_QUESTION_UNAVAILABLE"
    assert other_private.json()["details"]["question_ids"] == [
        str(scope.questions["other_private"])
    ]

    suspended = await _preview(
        harness,
        {**base, "question_ids": [str(scope.questions["suspended"])]},
    )
    assert suspended.status_code == 409
    assert suspended.json()["code"] == "PAPER_QUESTION_UNAVAILABLE"
    assert suspended.json()["details"]["question_ids"] == [
        str(scope.questions["suspended"])
    ]

    out_of_scope = await _preview(
        harness,
        {
            **_body(
                scope,
                total_count=5,
                scope_ids={"knowledge_point_ids": [str(scope.kp1)]},
            ),
            "question_ids": [str(scope.questions["k2_a"])],
        },
    )
    assert out_of_scope.status_code == 409
    assert out_of_scope.json()["code"] == "PAPER_QUESTION_UNAVAILABLE"


async def test_candidates_pool_sorting_and_pagination(
    manual_api: ManualHarness,
) -> None:
    harness = manual_api
    scope = harness.scope
    payload = _body(
        scope,
        total_count=6,
        scope_ids={"chapter_ids": [str(scope.chapter_one)]},
        question_ids=[],
    )
    first_page = await _candidates(harness, {**payload, "page": 1, "size": 3})
    assert first_page.status_code == 200, first_page.text
    body = first_page.json()
    # 共享 9 题（k1_a/k1_b/k1_judge/k2_a/k2_b/k2_judge/dup_1/dup_2/简答）+ 个人私有 1 题；
    # 已排除 k1_c（近 30 天已答）、停用、他人私有
    assert body["total"] == 10
    assert body["page"] == 1
    assert body["size"] == 3
    assert len(body["items"]) == 3
    assert all(item["knowledge_point_code"] == "loops.for" for item in body["items"])
    assert "seq" not in body["items"][0]
    assert "answer" not in body["items"][0]

    seen: set[str] = set()
    for page in range(1, 5):
        response = await _candidates(harness, {**payload, "page": page, "size": 3})
        assert response.status_code == 200
        for item in response.json()["items"]:
            assert item["question_id"] not in seen
            seen.add(item["question_id"])
    expected = {
        str(scope.questions[key])
        for key in (
            "k1_a",
            "k1_b",
            "k1_judge",
            "k2_a",
            "k2_b",
            "k2_judge",
            "dup_1",
            "dup_2",
            "short_answer",
            "personal",
        )
    }
    assert seen == expected
    assert str(scope.questions["k1_c"]) not in seen
    assert str(scope.questions["other_private"]) not in seen
    assert str(scope.questions["suspended"]) not in seen

    beyond = await _candidates(harness, {**payload, "page": 9, "size": 3})
    assert beyond.status_code == 200
    assert beyond.json()["items"] == []
    assert beyond.json()["total"] == 10


async def test_candidates_exclusions_filters_and_validation(
    manual_api: ManualHarness,
) -> None:
    harness = manual_api
    scope = harness.scope
    base = _body(
        scope,
        total_count=6,
        scope_ids={"chapter_ids": [str(scope.chapter_one)]},
        question_ids=[],
    )
    excluded = await _candidates(
        harness,
        {
            **base,
            "question_ids": [
                str(scope.questions["k1_a"]),
                str(scope.questions["dup_1"]),
            ],
        },
    )
    assert excluded.status_code == 200
    ids = {item["question_id"] for item in excluded.json()["items"]}
    assert str(scope.questions["k1_a"]) not in ids
    assert str(scope.questions["dup_1"]) not in ids
    assert str(scope.questions["dup_2"]) not in ids
    assert excluded.json()["total"] == 7

    by_kp = await _candidates(harness, {**base, "knowledge_point_id": str(scope.kp2)})
    assert by_kp.status_code == 200
    assert {item["knowledge_point_id"] for item in by_kp.json()["items"]} == {
        str(scope.kp2)
    }
    assert by_kp.json()["total"] == 3

    by_type = await _candidates(harness, {**base, "type": "judge"})
    assert by_type.status_code == 200
    assert {item["type"] for item in by_type.json()["items"]} == {"judge"}
    assert by_type.json()["total"] == 2

    by_difficulty = await _candidates(harness, {**base, "difficulty": "advanced"})
    assert by_difficulty.status_code == 200
    assert by_difficulty.json()["total"] == 0

    by_keyword = await _candidates(
        harness, {**base, "keyword": "  WHILE 循环 "}
    )
    assert by_keyword.status_code == 200
    assert by_keyword.json()["total"] == 3
    assert all("while 循环" in item["stem"] for item in by_keyword.json()["items"])

    blank_keyword = await _candidates(harness, {**base, "keyword": "   "})
    assert blank_keyword.status_code == 200
    assert blank_keyword.json()["total"] == 10

    for bad in (
        {"type": "essay"},
        {"page": 0},
        {"size": 51},
        {"keyword": "字" * 101},
        {"question_ids": [str(uuid4()) for _ in range(31)]},
    ):
        response = await _candidates(harness, {**base, **bad})
        assert response.status_code == 422, bad
        assert response.json()["code"] == "VALIDATION_ERROR"

    second_view = await _candidates(harness, base, auth=harness.second)
    assert second_view.status_code == 200
    second_ids = {item["question_id"] for item in second_view.json()["items"]}
    assert str(scope.questions["personal"]) not in second_ids
    assert str(scope.questions["other_private"]) in second_ids
    assert str(scope.questions["k1_c"]) in second_ids

    disabled = await _candidates(
        harness,
        {
            **_body(scope, total_count=5),
            "subject_id": str(scope.subject_disabled),
        },
    )
    assert disabled.status_code == 404
    assert disabled.json()["code"] == "SUBJECT_NOT_FOUND"

    bad_range = await _candidates(
        harness,
        {**_body(scope, total_count=5), "chapter_ids": [str(uuid4())]},
    )
    assert bad_range.status_code == 422
    assert bad_range.json()["code"] == "PAPER_SCOPE_INVALID"

    unauthorized = await harness.client.post(
        "/api/v1/exercises/candidates",
        json=base,
    )
    assert unauthorized.status_code == 401


async def test_supplement_plan_task_row_and_audit(
    manual_api: ManualHarness,
) -> None:
    harness = manual_api
    scope = harness.scope
    created = await _create_gap_exercise(harness, key="gap-exercise-0001")
    exercise_id = UUID(str(created["exercise_id"]))
    report = created["report"]
    assert report["target_count"] == 6
    assert report["actual_count"] == 3
    assert report["shortfall"] == 3
    gaps = {
        item["kp_code"]: item["gap"]
        for item in report["kp_allocations"]
        if item["gap"] > 0
    }
    assert gaps == {"loops.while": 2, "loops.for": 1}

    response = await _supplement(
        harness, exercise_id, key="supplement-key-0001"
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["exercise_id"] == str(exercise_id)
    assert body["requested_count"] == 3
    assert body["status"] == "pending"
    assert body["queued"] is False
    assert body["queue_position"] is None
    assert [(item["kp_code"], item["count"]) for item in body["knowledge_points"]] == [
        ("loops.while", 2),
        ("loops.for", 1),
    ]
    assert sum(item["count"] for item in body["knowledge_points"]) == 3
    assert body["difficulty"] == "intermediate"
    assert body["question_counts"] == {
        "single_choice": 1,
        "multiple_choice": 1,
        "judge": 1,
    }

    async with harness.app.state.session_factory() as session:
        task_id = UUID(body["task_id"])
        task = await session.get(GenerationTaskRecord, task_id)
        assert task is not None
        assert task.task_type == "generate"
        assert task.task_group == "generation"
        assert task.status == "pending"
        assert task.model == "deepseek-flash"
        assert task.params["exercise_id"] == str(exercise_id)
        assert task.params["supplement_exercise_id"] == str(exercise_id)
        assert task.params["subject_id"] == str(scope.subject)
        assert task.params["knowledge_point_ids"] == [
            str(scope.kp2),
            str(scope.kp1),
            str(scope.kp2),
        ]
        assert task.params["question_counts"] == body["question_counts"]
        assert task.params["question_type_sequence"] == [
            "single_choice",
            "multiple_choice",
            "judge",
        ]
        assert task.params["difficulty"] == "intermediate"
        assert task.params["difficulty_mode"] == "fixed"
        assert task.params["bloom_levels"] == [
            "remember",
            "understand",
            "apply",
            "analyze",
        ]
        assert task.progress["target"] == 3
        assert task.progress["succeeded"] == 0

        record = await session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.user_id == scope.first_user,
                IdempotencyRecord.operation == "exercise.supplement",
                IdempotencyRecord.idempotency_key == "supplement-key-0001",
            )
        )
        assert record is not None
        assert record.resource_type == "generation_task"
        assert record.resource_id == task_id
        assert record.response_snapshot["task_id"] == str(task_id)

        audit = await session.scalar(
            select(AuditLogRecord).where(
                AuditLogRecord.action == "workbook_supplement_created",
                AuditLogRecord.target_id == task_id,
            )
        )
        assert audit is not None
        assert audit.actor_id == scope.first_user
        assert audit.after["exercise_id"] == str(exercise_id)
        assert audit.after["requested_count"] == 3

    detail = await harness.client.get(
        f"/api/v1/exercises/{exercise_id}", headers=harness.first
    )
    assert detail.status_code == 200
    workbook = detail.json()["workbook"]
    assert workbook["target_count"] == 6
    assert workbook["shortfall"] == 3
    assert workbook["active_supplement"]["task_id"] == body["task_id"]
    assert workbook["active_supplement"]["status"] == "pending"
    assert workbook["active_supplement"]["requested"] == 3
    assert workbook["last_supplement"] is None


async def test_supplement_idempotency_replay_conflict_and_expiry(
    manual_api: ManualHarness,
) -> None:
    harness = manual_api
    scope = harness.scope
    created = await _create_gap_exercise(harness, key="gap-exercise-0002")
    exercise_id = UUID(str(created["exercise_id"]))
    key = "supplement-key-0002"
    first = await _supplement(harness, exercise_id, key=key)
    assert first.status_code == 202, first.text
    replay = await _supplement(harness, exercise_id, key=key)
    assert replay.status_code == 202, replay.text
    assert replay.json() == first.json()

    async with harness.app.state.session_factory() as session:
        task_count = int(
            await session.scalar(
                select(func.count())
                .select_from(GenerationTaskRecord)
                .where(
                    GenerationTaskRecord.params["supplement_exercise_id"].astext
                    == str(exercise_id)
                )
            )
            or 0
        )
        assert task_count == 1

    other = await _create_gap_exercise(
        harness,
        key="gap-exercise-0003",
        question_keys=("k3_a",),
        scope_ids={"knowledge_point_ids": [str(scope.kp3)]},
    )
    other_id = UUID(str(other["exercise_id"]))
    conflict = await _supplement(harness, other_id, key=key)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    # 过期后同键重建：先结束活动任务再令幂等记录过期
    async with harness.app.state.session_factory() as session:
        await session.execute(
            update(GenerationTaskRecord)
            .where(GenerationTaskRecord.id == UUID(first.json()["task_id"]))
            .values(status="failed", finished_at=datetime.now(UTC))
        )
        await session.execute(
            update(IdempotencyRecord)
            .where(
                IdempotencyRecord.user_id == scope.first_user,
                IdempotencyRecord.operation == "exercise.supplement",
                IdempotencyRecord.idempotency_key == key,
            )
            .values(expires_at=datetime.now(UTC) - timedelta(hours=1))
        )
        await session.commit()
    rebuilt = await _supplement(harness, exercise_id, key=key)
    assert rebuilt.status_code == 202, rebuilt.text
    assert rebuilt.json()["task_id"] != first.json()["task_id"]
    async with harness.app.state.session_factory() as session:
        record = await session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.user_id == scope.first_user,
                IdempotencyRecord.operation == "exercise.supplement",
                IdempotencyRecord.idempotency_key == key,
            )
        )
        assert record is not None
        assert record.resource_id == UUID(rebuilt.json()["task_id"])


async def test_supplement_validation_and_state_errors(
    manual_api: ManualHarness,
) -> None:
    harness = manual_api
    scope = harness.scope
    created = await _create_gap_exercise(harness, key="gap-exercise-0004")
    exercise_id = UUID(str(created["exercise_id"]))

    missing_key = await _supplement(harness, exercise_id, key=None)
    assert missing_key.status_code == 400
    assert missing_key.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"

    invalid_key = await _supplement(harness, exercise_id, key="short")
    assert invalid_key.status_code == 400
    assert invalid_key.json()["code"] == "IDEMPOTENCY_KEY_INVALID"

    other_user = await _supplement(
        harness, exercise_id, key="supplement-key-0004", auth=harness.second
    )
    assert other_user.status_code == 404
    assert other_user.json()["code"] == "EXERCISE_NOT_FOUND"

    missing = await _supplement(
        harness, uuid4(), key="supplement-key-0005"
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "EXERCISE_NOT_FOUND"

    no_gap = await _confirm(
        harness,
        _body(
            scope,
            total_count=5,
            question_ids=[
                scope.questions["k1_a"],
                scope.questions["k1_b"],
                scope.questions["k1_judge"],
                scope.questions["personal"],
                scope.questions["dup_1"],
            ],
            scope_ids={"knowledge_point_ids": [str(scope.kp1)]},
        ),
        key="full-exercise-0001",
    )
    assert no_gap.status_code == 201, no_gap.text
    not_needed = await _supplement(
        harness,
        UUID(str(no_gap.json()["exercise_id"])),
        key="supplement-key-0006",
    )
    assert not_needed.status_code == 409
    assert not_needed.json()["code"] == "SUPPLEMENT_NOT_NEEDED"

    # 非 workbook 来源与已提交状态
    now = datetime.now(UTC)
    other_exercise = uuid4()
    submitted_workbook = uuid4()
    broken_workbook = uuid4()
    invalid_target_workbook = uuid4()
    missing_target_workbook = uuid4()
    async with harness.app.state.session_factory() as session:
        session.add_all(
            [
                ExerciseRecord(
                    id=other_exercise,
                    user_id=scope.first_user,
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
                ),
                ExerciseRecord(
                    id=submitted_workbook,
                    user_id=scope.first_user,
                    subject_id=scope.subject,
                    source="workbook",
                    params_snapshot={
                        "constraints": {"total_count": 6},
                        "report": created["report"],
                    },
                    status="submitted",
                    total_count=3,
                    kp_scope_hash=None,
                    correct_count=3,
                    started_at=now,
                    submitted_at=now,
                    offline_mode=True,
                    created_at=now,
                    updated_at=now,
                ),
                ExerciseRecord(
                    id=broken_workbook,
                    user_id=scope.first_user,
                    subject_id=scope.subject,
                    source="workbook",
                    params_snapshot={},
                    status="ongoing",
                    total_count=1,
                    kp_scope_hash=None,
                    correct_count=None,
                    started_at=now,
                    submitted_at=None,
                    offline_mode=True,
                    created_at=now,
                    updated_at=now,
                ),
                ExerciseRecord(
                    id=invalid_target_workbook,
                    user_id=scope.first_user,
                    subject_id=scope.subject,
                    source="workbook",
                    params_snapshot={
                        "constraints": {"total_count": 100},
                        "report": created["report"],
                    },
                    status="ongoing",
                    total_count=1,
                    kp_scope_hash=None,
                    correct_count=None,
                    started_at=now,
                    submitted_at=None,
                    offline_mode=True,
                    created_at=now,
                    updated_at=now,
                ),
                ExerciseRecord(
                    id=missing_target_workbook,
                    user_id=scope.first_user,
                    subject_id=scope.subject,
                    source="workbook",
                    params_snapshot={
                        "constraints": {},
                        "report": created["report"],
                    },
                    status="ongoing",
                    total_count=1,
                    kp_scope_hash=None,
                    correct_count=None,
                    started_at=now,
                    submitted_at=None,
                    offline_mode=True,
                    created_at=now,
                    updated_at=now,
                ),
            ]
        )
        await session.commit()

    for bad_id, expected in (
        (other_exercise, "SUPPLEMENT_UNAVAILABLE"),
        (submitted_workbook, "SUPPLEMENT_UNAVAILABLE"),
        (broken_workbook, "SUPPLEMENT_UNAVAILABLE"),
        (invalid_target_workbook, "SUPPLEMENT_UNAVAILABLE"),
        (missing_target_workbook, "SUPPLEMENT_UNAVAILABLE"),
    ):
        response = await _supplement(
            harness, bad_id, key=f"supplement-key-{bad_id.hex[:12]}"
        )
        assert response.status_code == 409, (bad_id, response.text)
        assert response.json()["code"] == expected

    # 目标考点停用后不可补题
    kp3_exercise = UUID(str(
        (
            await _create_gap_exercise(
                harness,
                key="gap-exercise-0005",
                total_count=5,
                question_keys=("k3_a",),
                scope_ids={"knowledge_point_ids": [str(scope.kp3)]},
            )
        )["exercise_id"]
    ))
    async with harness.app.state.session_factory() as session:
        await session.execute(
            update(KnowledgePointRecord)
            .where(KnowledgePointRecord.id == scope.kp3)
            .values(is_active=False)
        )
        await session.commit()
    disabled_kp = await _supplement(
        harness, kp3_exercise, key="supplement-key-kp3-disabled"
    )
    assert disabled_kp.status_code == 409
    assert disabled_kp.json()["code"] == "SUPPLEMENT_UNAVAILABLE"


async def test_supplement_conflicts_and_queue_position(
    manual_api: ManualHarness,
) -> None:
    harness = manual_api
    scope = harness.scope
    created = await _create_gap_exercise(harness, key="gap-exercise-0006")
    exercise_id = UUID(str(created["exercise_id"]))
    other = await _create_gap_exercise(
        harness,
        key="gap-exercise-0007",
        total_count=5,
        question_keys=("k3_a",),
        scope_ids={"knowledge_point_ids": [str(scope.kp3)]},
    )
    other_id = UUID(str(other["exercise_id"]))
    first = await _supplement(harness, exercise_id, key="supplement-key-0007")
    assert first.status_code == 202, first.text

    same_exercise = await _supplement(
        harness, exercise_id, key="supplement-key-0008"
    )
    assert same_exercise.status_code == 409
    assert same_exercise.json()["code"] == "SUPPLEMENT_IN_PROGRESS"

    other_exercise = await _supplement(
        harness, other_id, key="supplement-key-0009"
    )
    assert other_exercise.status_code == 409
    assert other_exercise.json()["code"] == "GENERATION_ACTIVE_SCOPE_EXISTS"

    # 结束活动任务后模拟全局并发已满，补题任务进入排队
    async with harness.app.state.session_factory() as session:
        await session.execute(
            update(GenerationTaskRecord)
            .where(GenerationTaskRecord.id == UUID(first.json()["task_id"]))
            .values(status="succeeded", finished_at=datetime.now(UTC))
        )
        session.add(
            GenerationTaskRecord(
                id=uuid4(),
                user_id=scope.second_user,
                task_type="generate",
                task_group="generation",
                status="running",
                params={"subject_id": str(scope.subject), "exercise_id": str(uuid4())},
                progress={"target": 5, "succeeded": 0, "failed": 0},
                result=None,
                error_code=None,
                error_message=None,
                idempotency_key=None,
                model="deepseek-flash",
                tokens_in=0,
                tokens_out=0,
                cached_tokens_in=0,
                cost_yuan=Decimal("0"),
                attempts=1,
                worker_id="busy-worker",
                heartbeat_at=datetime.now(UTC),
                timeout_at=datetime.now(UTC) + timedelta(minutes=5),
                created_at=datetime.now(UTC),
                started_at=datetime.now(UTC),
                finished_at=None,
            )
        )
        await session.commit()
    harness.app.state.settings = harness.app.state.settings.model_copy(
        update={"llm_global_task_concurrency": 1}
    )
    queued = await _supplement(
        harness, exercise_id, key="supplement-key-0010"
    )
    assert queued.status_code == 202, queued.text
    body = queued.json()
    assert body["queued"] is True
    assert body["queue_position"] == 1


async def test_supplement_concurrency_same_and_different_keys(
    manual_api: ManualHarness,
) -> None:
    harness = manual_api
    scope = harness.scope
    created = await _create_gap_exercise(harness, key="gap-exercise-0008")
    exercise_id = UUID(str(created["exercise_id"]))
    same_responses = await asyncio.gather(
        _supplement(harness, exercise_id, key="concurrent-same-key-001"),
        _supplement(harness, exercise_id, key="concurrent-same-key-001"),
        _supplement(harness, exercise_id, key="concurrent-same-key-001"),
    )
    assert {response.status_code for response in same_responses} == {202}
    task_ids = {response.json()["task_id"] for response in same_responses}
    assert len(task_ids) == 1
    async with harness.app.state.session_factory() as session:
        count = int(
            await session.scalar(
                select(func.count())
                .select_from(GenerationTaskRecord)
                .where(
                    GenerationTaskRecord.params["supplement_exercise_id"].astext
                    == str(exercise_id)
                )
            )
            or 0
        )
        assert count == 1
        await session.execute(
            update(GenerationTaskRecord)
            .where(GenerationTaskRecord.id == UUID(next(iter(task_ids))))
            .values(status="succeeded", finished_at=datetime.now(UTC))
        )
        await session.commit()

    other = await _create_gap_exercise(
        harness,
        key="gap-exercise-0009",
        total_count=5,
        question_keys=("k3_a",),
        scope_ids={"knowledge_point_ids": [str(scope.kp3)]},
    )
    other_id = UUID(str(other["exercise_id"]))
    different_responses = await asyncio.gather(
        _supplement(harness, other_id, key="concurrent-diff-key-001"),
        _supplement(harness, other_id, key="concurrent-diff-key-002"),
    )
    assert sorted(response.status_code for response in different_responses) == [202, 409]
    async with harness.app.state.session_factory() as session:
        count = int(
            await session.scalar(
                select(func.count())
                .select_from(GenerationTaskRecord)
                .where(
                    GenerationTaskRecord.params["supplement_exercise_id"].astext
                    == str(other_id)
                )
            )
            or 0
        )
        assert count == 1


async def test_exercise_detail_workbook_block_and_submit_guards(
    manual_api: ManualHarness,
) -> None:
    harness = manual_api
    scope = harness.scope
    created = await _create_gap_exercise(harness, key="gap-exercise-0010")
    exercise_id = UUID(str(created["exercise_id"]))
    supplement = await _supplement(
        harness, exercise_id, key="supplement-key-0011"
    )
    assert supplement.status_code == 202, supplement.text
    task_id = UUID(supplement.json()["task_id"])

    detail = await harness.client.get(
        f"/api/v1/exercises/{exercise_id}", headers=harness.first
    )
    assert detail.status_code == 200
    body = detail.json()
    assert body["workbook"]["shortfall"] == 3
    assert body["workbook"]["active_supplement"]["task_id"] == str(task_id)

    item_id = detail.json()["items"][0]["id"]
    draft = await harness.client.post(
        f"/api/v1/exercises/{exercise_id}/draft",
        headers=harness.first,
        json={
            "item_id": item_id,
            "answer": {
                "keys": ["A"],
                "judge_value": None,
                "blanks": [],
                "text": None,
            },
            "marked_for_review": True,
            "duration_ms": 1200,
        },
    )
    assert draft.status_code == 200, draft.text

    submit = await harness.client.post(
        f"/api/v1/exercises/{exercise_id}/submit",
        headers=_headers(harness.first, "submit-blocked-0001"),
        json={"answers": []},
    )
    assert submit.status_code == 409
    assert submit.json()["code"] == "EXERCISE_STATE_INVALID"
    assert "补题任务进行中" in submit.json()["message"]

    abandon = await harness.client.post(
        f"/api/v1/exercises/{exercise_id}/abandon",
        headers=harness.first,
    )
    assert abandon.status_code == 409
    assert abandon.json()["code"] == "EXERCISE_STATE_INVALID"
    assert "补题任务进行中" in abandon.json()["message"]

    # 补题完成收尾：追加一条补题记录与一道题条，活动任务消失
    async with harness.app.state.session_factory() as session:
        await session.execute(
            update(GenerationTaskRecord)
            .where(GenerationTaskRecord.id == task_id)
            .values(
                status="partially_succeeded",
                finished_at=datetime.now(UTC),
                progress={
                    "stage": "persisting",
                    "target": 3,
                    "succeeded": 1,
                    "failed": 2,
                },
                error_code=None,
                error_message="成功 1/3 题，其余题目未通过质量校验",
            )
        )
        exercise = await session.get(ExerciseRecord, exercise_id)
        assert exercise is not None
        params = dict(exercise.params_snapshot)
        params["supplements"] = [
            {
                "task_id": str(task_id),
                "requested": 3,
                "succeeded": 1,
                "failed": 2,
                "status": "partially_succeeded",
                "error_code": None,
                "error_message": "成功 1/3 题，其余题目未通过质量校验",
                "finished_at": datetime.now(UTC).isoformat(),
            }
        ]
        exercise.params_snapshot = params
        existing_items = list(
            await session.scalars(
                select(ExerciseItemRecord)
                .where(ExerciseItemRecord.exercise_id == exercise_id)
                .order_by(ExerciseItemRecord.seq)
            )
        )
        template_snapshot = dict(existing_items[0].snapshot)
        session.add(
            ExerciseItemRecord(
                id=uuid4(),
                exercise_id=exercise_id,
                question_id=scope.questions["personal"],
                snapshot=template_snapshot,
                seq=existing_items[-1].seq + 1,
                answer=None,
                is_correct=None,
                error_cause=None,
                duration_ms=None,
            )
        )
        await session.commit()

    after = await harness.client.get(
        f"/api/v1/exercises/{exercise_id}", headers=harness.first
    )
    assert after.status_code == 200
    workbook = after.json()["workbook"]
    assert workbook["shortfall"] == 2
    assert workbook["active_supplement"] is None
    assert workbook["last_supplement"]["task_id"] == str(task_id)
    assert workbook["last_supplement"]["status"] == "partially_succeeded"
    assert workbook["last_supplement"]["succeeded"] == 1
    assert workbook["last_supplement"]["failed"] == 2

    # 补题终态后放弃/提交守卫解除
    abandoned = await harness.client.post(
        f"/api/v1/exercises/{exercise_id}/abandon",
        headers=harness.first,
    )
    assert abandoned.status_code == 200
    assert abandoned.json()["status"] == "abandoned"
    assert abandoned.json()["workbook"]["active_supplement"] is None

    plain = await _insert_non_workbook_exercise(harness)
    non_workbook = await harness.client.get(
        f"/api/v1/exercises/{plain}",
        headers=harness.first,
    )
    assert non_workbook.status_code == 200
    assert non_workbook.json()["workbook"] is None


async def _insert_non_workbook_exercise(harness: ManualHarness) -> UUID:
    """插入一条非 workbook 练习并返回 ID，用于校验详情 workbook 为空。"""

    now = datetime.now(UTC)
    exercise_id = uuid4()
    async with harness.app.state.session_factory() as session:
        session.add(
            ExerciseRecord(
                id=exercise_id,
                user_id=harness.scope.first_user,
                subject_id=harness.scope.subject,
                source="generation",
                params_snapshot={},
                status="ongoing",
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
        await session.commit()
    return exercise_id


async def test_selection_preview_rejects_cosine_similar_questions(
    manual_api: ManualHarness,
) -> None:
    harness = manual_api
    scope = harness.scope
    first_id, second_id = uuid4(), uuid4()
    async with harness.app.state.session_factory() as session:
        await _add_question(
            session,
            question_id=first_id,
            subject_id=scope.subject,
            owner_id=scope.second_user,
            primary_kp_id=scope.kp1,
            stem="相似向量题一",
            embedding=[1.0, *([0.0] * 1023)],
        )
        await _add_question(
            session,
            question_id=second_id,
            subject_id=scope.subject,
            owner_id=scope.second_user,
            primary_kp_id=scope.kp1,
            stem="相似向量题二",
            embedding=[0.9, 0.4359, *([0.0] * 1022)],
        )
        await session.commit()

    response = await _preview(
        harness,
        _body(
            scope,
            total_count=5,
            question_ids=[first_id, second_id],
            scope_ids={"knowledge_point_ids": [str(scope.kp1)]},
        ),
    )
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "PAPER_SELECTION_INVALID"


async def test_candidates_sorting_is_deterministic(
    manual_api: ManualHarness,
) -> None:
    harness = manual_api
    scope = harness.scope
    base_time = datetime(2026, 12, 20, 0, 0, tzinfo=UTC)
    names = (
        "排序控制-提高后置",
        "排序控制-同质量较旧",
        "排序控制-同质量较新",
        "排序控制-质量较低",
    )
    ids: dict[str, UUID] = {name: uuid4() for name in names}
    async with harness.app.state.session_factory() as session:
        await _add_question(
            session,
            question_id=ids[names[0]],
            subject_id=scope.subject,
            owner_id=scope.second_user,
            primary_kp_id=scope.kp1,
            stem=names[0],
            difficulty="advanced",
            quality_score=Decimal("5.00"),
            created_at=base_time + timedelta(hours=3),
        )
        await _add_question(
            session,
            question_id=ids[names[1]],
            subject_id=scope.subject,
            owner_id=scope.second_user,
            primary_kp_id=scope.kp1,
            stem=names[1],
            quality_score=Decimal("4.00"),
            created_at=base_time + timedelta(hours=1),
        )
        await _add_question(
            session,
            question_id=ids[names[2]],
            subject_id=scope.subject,
            owner_id=scope.second_user,
            primary_kp_id=scope.kp1,
            stem=names[2],
            quality_score=Decimal("4.00"),
            created_at=base_time + timedelta(hours=2),
        )
        await _add_question(
            session,
            question_id=ids[names[3]],
            subject_id=scope.subject,
            owner_id=scope.second_user,
            primary_kp_id=scope.kp1,
            stem=names[3],
            quality_score=Decimal("3.00"),
            created_at=base_time + timedelta(hours=4),
        )
        await session.commit()

    payload = _body(
        scope,
        total_count=5,
        question_ids=[],
        scope_ids={"chapter_ids": [str(scope.chapter_one)]},
    )
    response = await _candidates(
        harness, {**payload, "keyword": "排序控制", "page": 1, "size": 20}
    )
    assert response.status_code == 200, response.text
    assert [item["question_id"] for item in response.json()["items"]] == [
        str(ids[names[2]]),
        str(ids[names[1]]),
        str(ids[names[3]]),
        str(ids[names[0]]),
    ]
