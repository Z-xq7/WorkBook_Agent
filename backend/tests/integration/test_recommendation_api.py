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
from app.infrastructure.mastery_models import MasteryHistoryRecord, MasteryRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.recommendation_store import SqlAlchemyRecommendationStore
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "recommendation api integration password"
MIXED_COUNTS = {
    "single_choice": 3,
    "multiple_choice": 2,
    "judge": 1,
    "fill_blank": 1,
    "code_fill": 1,
    "short_answer": 1,
    "coding": 1,
}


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
class RecommendationScope:
    first_user: UUID
    second_user: UUID
    subject: UUID
    subject_other: UUID
    subject_disabled: UUID
    chapter: UUID
    chapter_disabled: UUID
    kp_basic: UUID
    kp_for: UUID
    kp_consolidate: UUID
    kp_stable: UUID
    kp_inactive: UUID
    kp_inactive_chapter: UUID
    kp_other: UUID
    kp_disabled_subject: UUID


@dataclass(frozen=True)
class RecommendationApiHarness:
    client: httpx.AsyncClient
    app: object
    scope: RecommendationScope
    first_student: dict[str, str]
    second_student: dict[str, str]


def attribution_payload(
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


def add_mastery(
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


async def add_answer(
    session,
    *,
    user_id: UUID,
    subject_id: UUID,
    knowledge_point_ids: tuple[UUID, ...],
    created_at: datetime,
    is_correct: bool,
    bloom_level: str = "understand",
    attribution: dict[str, object] | None = None,
    seq: int = 1,
) -> None:
    question_id = uuid4()
    exercise_id = uuid4()
    stem = f"推荐集成测试题目 {question_id.hex[:8]}"
    session.add(
        QuestionRecord(
            id=question_id,
            subject_id=subject_id,
            type="single_choice",
            stem=stem,
            normalized_stem_hash=hashlib.sha256(stem.encode("utf-8")).hexdigest(),
            options=[{"key": "A", "text": "选项 A"}],
            answer={"correct": ["A"]},
            analysis="解析",
            error_cause_hint="",
            difficulty="basic",
            bloom_level=bloom_level,
            self_assessed_difficulty="basic",
            payload={},
            owner_id=user_id,
            visibility="private",
            source="ai",
            status="auto_passed",
            version=1,
            is_deleted=False,
            created_at=created_at,
            updated_at=created_at,
        )
    )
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
    item_id = uuid4()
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
    for index, kp_id in enumerate(knowledge_point_ids):
        session.add(
            QuestionKnowledgePointRecord(
                question_id=question_id,
                knowledge_point_id=kp_id,
                subject_id=subject_id,
                is_primary=index == 0,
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
            difficulty="basic",
            bloom_level=bloom_level,
            attribution=attribution,
            is_review=False,
            duration_ms=None,
            created_at=created_at,
        )
    )
    await session.flush()


@pytest.fixture
async def recommendation_api(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[RecommendationApiHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(update={"database_url": test_database_url})
    app = create_app(settings)
    first_user, second_user = uuid4(), uuid4()
    subject = uuid4()
    subject_other = uuid4()
    subject_disabled = uuid4()
    chapter = uuid4()
    chapter_disabled = uuid4()
    chapter_other = uuid4()
    chapter_disabled_subject = uuid4()
    kp_basic, kp_for, kp_consolidate = uuid4(), uuid4(), uuid4()
    kp_stable, kp_inactive, kp_inactive_chapter = uuid4(), uuid4(), uuid4()
    kp_other, kp_disabled_subject = uuid4(), uuid4()
    password_hash = PasswordHasher().hash(PASSWORD)
    now = datetime.now(UTC)
    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=first_user,
                    login="recommendation-api-0@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                UserRecord(
                    id=second_user,
                    login="recommendation-api-1@example.com",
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
                    id=chapter,
                    subject_id=subject,
                    code="loops",
                    name="循环结构",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
                ChapterRecord(
                    id=chapter_disabled,
                    subject_id=subject,
                    code="disabled-chapter",
                    name="已停用章节",
                    description=None,
                    sort_order=1,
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
                    kp_basic,
                    subject=subject,
                    chapter=chapter,
                    code="loops.basic",
                    name="循环基础",
                    bloom_levels=["remember", "understand"],
                    sort_order=0,
                ),
                _kp(
                    kp_for,
                    subject=subject,
                    chapter=chapter,
                    code="loops.for",
                    name="for 循环",
                    bloom_levels=["understand"],
                    sort_order=1,
                ),
                _kp(
                    kp_consolidate,
                    subject=subject,
                    chapter=chapter,
                    code="loops.condition",
                    name="条件判断",
                    bloom_levels=["remember", "understand"],
                    sort_order=2,
                ),
                _kp(
                    kp_stable,
                    subject=subject,
                    chapter=chapter,
                    code="loops.stable",
                    name="变量赋值",
                    bloom_levels=["understand"],
                    sort_order=3,
                ),
                _kp(
                    kp_inactive,
                    subject=subject,
                    chapter=chapter,
                    code="loops.old",
                    name="已停用考点",
                    bloom_levels=["understand"],
                    sort_order=4,
                    is_active=False,
                ),
                _kp(
                    kp_inactive_chapter,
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

        add_mastery(
            session,
            user_id=first_user,
            knowledge_point_id=kp_basic,
            bloom_level="remember",
            value=0.25,
        )
        add_mastery(
            session,
            user_id=first_user,
            knowledge_point_id=kp_basic,
            bloom_level="understand",
            value=0.25,
        )
        add_mastery(
            session,
            user_id=first_user,
            knowledge_point_id=kp_for,
            bloom_level="understand",
            value=0.28,
        )
        add_mastery(
            session,
            user_id=first_user,
            knowledge_point_id=kp_consolidate,
            bloom_level="remember",
            value=0.70,
        )
        add_mastery(
            session,
            user_id=first_user,
            knowledge_point_id=kp_consolidate,
            bloom_level="understand",
            value=0.80,
        )
        add_mastery(
            session,
            user_id=first_user,
            knowledge_point_id=kp_stable,
            bloom_level="understand",
            value=0.85,
        )
        add_mastery(
            session,
            user_id=first_user,
            knowledge_point_id=kp_inactive,
            bloom_level="understand",
            value=0.10,
        )
        add_mastery(
            session,
            user_id=first_user,
            knowledge_point_id=kp_inactive_chapter,
            bloom_level="understand",
            value=0.20,
        )
        add_mastery(
            session,
            user_id=first_user,
            knowledge_point_id=kp_other,
            bloom_level="understand",
            value=0.599,
        )

        attribution_prerequisite = attribution_payload(
            current_kp_id=kp_for,
            bloom_level="understand",
            conclusion="prerequisite_weak",
            suspect_kp_id=kp_basic,
            reason="当前考点掌握度为 28%，前驱「循环基础」仅 25%，建议先补前驱。",
        )
        await add_answer(
            session,
            user_id=first_user,
            subject_id=subject,
            knowledge_point_ids=(kp_for,),
            created_at=now - timedelta(days=10),
            is_correct=False,
            attribution=attribution_payload(
                current_kp_id=kp_for,
                bloom_level="understand",
                conclusion="self_weak",
                reason="旧归因不应被采用。",
            ),
        )
        await add_answer(
            session,
            user_id=first_user,
            subject_id=subject,
            knowledge_point_ids=(kp_for,),
            created_at=now - timedelta(days=7),
            is_correct=True,
        )
        await add_answer(
            session,
            user_id=first_user,
            subject_id=subject,
            knowledge_point_ids=(kp_for,),
            created_at=now - timedelta(days=5),
            is_correct=False,
        )
        await add_answer(
            session,
            user_id=first_user,
            subject_id=subject,
            knowledge_point_ids=(kp_for,),
            created_at=now - timedelta(days=3),
            is_correct=True,
            attribution=attribution_payload(
                current_kp_id=kp_for,
                bloom_level="understand",
                conclusion="self_weak",
                reason="较旧的同层归因。",
            ),
        )
        await add_answer(
            session,
            user_id=first_user,
            subject_id=subject,
            knowledge_point_ids=(kp_for,),
            created_at=now - timedelta(days=1),
            is_correct=False,
            attribution=attribution_prerequisite,
        )
        for days_ago, correct in ((8, False), (6, True), (4, False), (3, True), (2, False)):
            await add_answer(
                session,
                user_id=first_user,
                subject_id=subject,
                knowledge_point_ids=(kp_consolidate,),
                created_at=now - timedelta(days=days_ago),
                is_correct=correct,
                bloom_level="remember",
            )
        for index in range(5):
            await add_answer(
                session,
                user_id=first_user,
                subject_id=subject_other,
                knowledge_point_ids=(kp_other,),
                created_at=now - timedelta(days=5 - index),
                is_correct=True,
            )
        await session.commit()
    scope = RecommendationScope(
        first_user=first_user,
        second_user=second_user,
        subject=subject,
        subject_other=subject_other,
        subject_disabled=subject_disabled,
        chapter=chapter,
        chapter_disabled=chapter_disabled,
        kp_basic=kp_basic,
        kp_for=kp_for,
        kp_consolidate=kp_consolidate,
        kp_stable=kp_stable,
        kp_inactive=kp_inactive,
        kp_inactive_chapter=kp_inactive_chapter,
        kp_other=kp_other,
        kp_disabled_subject=kp_disabled_subject,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        first = await sign_in(client, "recommendation-api-0@example.com")
        second = await sign_in(client, "recommendation-api-1@example.com")
        yield RecommendationApiHarness(
            client=client,
            app=app,
            scope=scope,
            first_student=first,
            second_student=second,
        )
    await app.state.engine.dispose()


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


async def sign_in(client: httpx.AsyncClient, login: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def start_headers(auth: dict[str, str], key: str | None) -> dict[str, str]:
    headers = dict(auth)
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


async def start_recommendation(
    harness: RecommendationApiHarness,
    kp_id: UUID | str,
    *,
    key: str | None,
    path: str = "prerequisite",
    auth: dict[str, str] | None = None,
    body: dict[str, object] | None = None,
) -> httpx.Response:
    return await harness.client.post(
        f"/api/v1/recommendations/{kp_id}/start",
        headers=start_headers(auth or harness.first_student, key),
        json={"path": path} if body is None else body,
    )


async def get_recommendations(
    harness: RecommendationApiHarness,
    *,
    subject_id: UUID | str | None = None,
    auth: dict[str, str] | None = None,
) -> httpx.Response:
    params = {} if subject_id is None else {"subject_id": str(subject_id)}
    return await harness.client.get(
        "/api/v1/recommendations",
        headers=auth or harness.first_student,
        params=params,
    )


def path_by_name(item: dict[str, object], name: str) -> dict[str, object]:
    paths = item["paths"]
    assert isinstance(paths, list)
    return next(path for path in paths if path["path"] == name)


async def finish_active_tasks(harness: RecommendationApiHarness) -> None:
    async with harness.app.state.session_factory() as session:
        tasks = list(
            await session.scalars(
                select(GenerationTaskRecord).where(
                    GenerationTaskRecord.status.in_(["pending", "running"])
                )
            )
        )
        for task in tasks:
            task.status = "succeeded"
        exercises = list(
            await session.scalars(
                select(ExerciseRecord).where(ExerciseRecord.status.in_(["preparing", "ongoing"]))
            )
        )
        for exercise in exercises:
            exercise.status = "submitted"
        await session.commit()


async def table_counts(harness: RecommendationApiHarness) -> dict[str, int]:
    async with harness.app.state.session_factory() as session:
        return {
            "masteries": int(
                await session.scalar(select(func.count()).select_from(MasteryRecord)) or 0
            ),
            "mastery_history": int(
                await session.scalar(select(func.count()).select_from(MasteryHistoryRecord)) or 0
            ),
            "answer_records": int(
                await session.scalar(select(func.count()).select_from(AnswerRecord)) or 0
            ),
            "exercises": int(
                await session.scalar(select(func.count()).select_from(ExerciseRecord)) or 0
            ),
            "generation_tasks": int(
                await session.scalar(select(func.count()).select_from(GenerationTaskRecord)) or 0
            ),
            "idempotency_records": int(
                await session.scalar(select(func.count()).select_from(IdempotencyRecord)) or 0
            ),
            "audit_logs": int(
                await session.scalar(select(func.count()).select_from(AuditLogRecord)) or 0
            ),
        }


@pytest.mark.asyncio
async def test_query_returns_top_three_paths_reasons_and_is_read_only(
    recommendation_api: RecommendationApiHarness,
) -> None:
    harness = recommendation_api
    scope = harness.scope
    unauth = await harness.client.get("/api/v1/recommendations")
    assert unauth.status_code == 401

    before = await table_counts(harness)
    response = await get_recommendations(harness)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"generated_at", "items"}
    datetime.fromisoformat(body["generated_at"])
    items = body["items"]
    assert [item["kp_id"] for item in items] == [
        str(scope.kp_for),
        str(scope.kp_basic),
        str(scope.kp_consolidate),
    ]
    assert set(items[0]) == {
        "kp_id",
        "kp_code",
        "kp_name",
        "subject_id",
        "subject_name",
        "chapter_id",
        "chapter_name",
        "bloom_level",
        "mastery",
        "overall",
        "recent_accuracy",
        "recent_sample_count",
        "score",
        "recommended_path",
        "reason",
        "paths",
    }
    for item in items:
        for option in item["paths"]:
            assert set(option) == {
                "path",
                "applicable",
                "recommended",
                "reason",
                "scope_kp_id",
                "scope_kp_name",
                "bloom_level",
                "count",
            }

    first = items[0]
    assert first["kp_code"] == "loops.for"
    assert first["kp_name"] == "for 循环"
    assert first["subject_id"] == str(scope.subject)
    assert first["subject_name"] == "Python 程序设计"
    assert first["chapter_id"] == str(scope.chapter)
    assert first["chapter_name"] == "循环结构"
    assert first["bloom_level"] == "understand"
    assert first["mastery"] == 0.28
    assert first["overall"] == 0.28
    assert first["recent_accuracy"] == 0.4
    assert first["recent_sample_count"] == 5
    assert first["score"] == 0.615
    assert first["recommended_path"] == "prerequisite"
    first_reason = "当前考点掌握度为 28%，前驱「循环基础」仅 25%，建议先补前驱。"
    assert first["reason"] == first_reason
    first_paths = first["paths"]
    assert [option["path"] for option in first_paths] == [
        "prerequisite",
        "current",
        "consolidate",
    ]
    assert first_paths[0] == {
        "path": "prerequisite",
        "applicable": True,
        "recommended": True,
        "reason": first_reason,
        "scope_kp_id": str(scope.kp_basic),
        "scope_kp_name": "循环基础",
        "bloom_level": "understand",
        "count": 10,
    }
    assert first_paths[1] == {
        "path": "current",
        "applicable": True,
        "recommended": False,
        "reason": "「for 循环」理解层掌握度 0.28，低于 0.60 干预阈值，建议集中攻当前考点。",
        "scope_kp_id": str(scope.kp_for),
        "scope_kp_name": "for 循环",
        "bloom_level": "understand",
        "count": 10,
    }
    assert first_paths[2] == {
        "path": "consolidate",
        "applicable": False,
        "recommended": False,
        "reason": "「for 循环」理解层掌握度 0.28 低于 0.60，应先补强再巩固。",
        "scope_kp_id": str(scope.kp_for),
        "scope_kp_name": "for 循环",
        "bloom_level": "understand",
        "count": 10,
    }

    second = items[1]
    assert second["kp_id"] == str(scope.kp_basic)
    assert second["kp_name"] == "循环基础"
    assert second["bloom_level"] == "remember"
    assert second["mastery"] == 0.25
    assert second["overall"] == 0.25
    assert second["recent_accuracy"] is None
    assert second["recent_sample_count"] == 0
    assert second["score"] == 0.55
    assert second["recommended_path"] == "current"
    assert second["reason"] == (
        "「循环基础」记忆层掌握度 0.25，低于 0.60 干预阈值，建议集中攻当前考点。"
    )
    second_prerequisite = path_by_name(second, "prerequisite")
    assert second_prerequisite["applicable"] is False
    assert second_prerequisite["recommended"] is False
    assert second_prerequisite["reason"] == "暂未发现同层前驱归因证据，不需要先补前驱。"
    assert second_prerequisite["scope_kp_id"] is None
    assert second_prerequisite["scope_kp_name"] is None
    assert second_prerequisite["bloom_level"] is None
    assert second_prerequisite["count"] == 10
    assert path_by_name(second, "current")["applicable"] is True
    assert path_by_name(second, "current")["recommended"] is True
    assert path_by_name(second, "consolidate")["applicable"] is False

    third = items[2]
    assert third["kp_id"] == str(scope.kp_consolidate)
    assert third["bloom_level"] == "remember"
    assert third["mastery"] == 0.70
    assert third["overall"] == 0.75
    assert third["recent_accuracy"] == 0.4
    assert third["recent_sample_count"] == 5
    assert third["score"] == 0.337
    assert third["recommended_path"] == "consolidate"
    assert third["reason"] == (
        "「条件判断」记忆层掌握度 0.70 已不低于 0.60，"
        "但近 14 天正确率仅 40%（5 次作答），建议巩固。"
    )
    third_current = path_by_name(third, "current")
    assert third_current["applicable"] is False
    assert third_current["reason"] == (
        "「条件判断」记忆层掌握度 0.70，不低于 0.60 干预阈值，无需集中攻当前考点。"
    )
    third_consolidate = path_by_name(third, "consolidate")
    assert third_consolidate["applicable"] is True
    assert third_consolidate["recommended"] is True
    assert third_consolidate["scope_kp_id"] == str(scope.kp_consolidate)
    assert third_consolidate["bloom_level"] == "remember"
    assert third_consolidate["count"] == 10

    after = await table_counts(harness)
    assert after == before

    filtered = await get_recommendations(harness, subject_id=scope.subject)
    assert [item["kp_id"] for item in filtered.json()["items"]] == [
        str(scope.kp_for),
        str(scope.kp_basic),
        str(scope.kp_consolidate),
    ]
    other_only = await get_recommendations(harness, subject_id=scope.subject_other)
    assert [item["kp_id"] for item in other_only.json()["items"]] == [str(scope.kp_other)]
    other_item = other_only.json()["items"][0]
    assert other_item["subject_name"] == "数据结构"
    assert other_item["recent_accuracy"] == 1.0
    assert other_item["score"] == 0.244
    assert other_item["recommended_path"] == "current"
    missing = await get_recommendations(harness, subject_id=uuid4())
    assert missing.status_code == 200
    assert missing.json()["items"] == []
    disabled = await get_recommendations(harness, subject_id=scope.subject_disabled)
    assert disabled.status_code == 200
    assert disabled.json()["items"] == []

    other_user = await get_recommendations(harness, auth=harness.second_student)
    assert other_user.status_code == 200
    other_items = other_user.json()["items"]
    assert len(other_items) == 3
    assert all(
        item["recent_accuracy"] is None
        and item["recent_sample_count"] == 0
        and all(
            option["applicable"] is False
            for option in item["paths"]
            if option["path"] == "prerequisite"
        )
        and all(
            option["reason"] == "暂未发现同层前驱归因证据，不需要先补前驱。"
            for option in item["paths"]
            if option["path"] == "prerequisite"
        )
        for item in other_items
    )


@pytest.mark.asyncio
async def test_latest_same_level_attribution_is_selected(
    recommendation_api: RecommendationApiHarness,
) -> None:
    harness = recommendation_api
    scope = harness.scope
    now = datetime.now(UTC)
    async with harness.app.state.session_factory() as session:
        # 更新但不同认知层次的归因不应取代目标层次（理解层）
        await add_answer(
            session,
            user_id=scope.first_user,
            subject_id=scope.subject,
            knowledge_point_ids=(scope.kp_for,),
            created_at=now - timedelta(hours=12),
            is_correct=True,
            bloom_level="apply",
            attribution=attribution_payload(
                current_kp_id=scope.kp_for,
                bloom_level="apply",
                conclusion="prerequisite_weak",
                suspect_kp_id=scope.kp_basic,
                reason="不同认知层次归因不应被采用。",
            ),
        )
        # 其他考点的归因不应串到当前考点
        await add_answer(
            session,
            user_id=scope.first_user,
            subject_id=scope.subject,
            knowledge_point_ids=(scope.kp_for,),
            created_at=now - timedelta(hours=10),
            is_correct=True,
            attribution=attribution_payload(
                current_kp_id=scope.kp_consolidate,
                bloom_level="understand",
                conclusion="self_weak",
                reason="其他考点归因不应被采用。",
            ),
        )
        # 更新的无归因记录不应抹掉已有归因
        await add_answer(
            session,
            user_id=scope.first_user,
            subject_id=scope.subject,
            knowledge_point_ids=(scope.kp_for,),
            created_at=now - timedelta(hours=8),
            is_correct=True,
            attribution=None,
        )
        # 同一时间戳按 exercise_items.seq 降序取最近一条
        same_time = now - timedelta(hours=6)
        await add_answer(
            session,
            user_id=scope.first_user,
            subject_id=scope.subject,
            knowledge_point_ids=(scope.kp_for,),
            created_at=same_time,
            is_correct=True,
            attribution=attribution_payload(
                current_kp_id=scope.kp_for,
                bloom_level="understand",
                conclusion="prerequisite_weak",
                suspect_kp_id=scope.kp_basic,
                reason="同时间低序号归因。",
            ),
            seq=1,
        )
        await add_answer(
            session,
            user_id=scope.first_user,
            subject_id=scope.subject,
            knowledge_point_ids=(scope.kp_for,),
            created_at=same_time,
            is_correct=True,
            attribution=attribution_payload(
                current_kp_id=scope.kp_for,
                bloom_level="understand",
                conclusion="prerequisite_weak",
                suspect_kp_id=scope.kp_basic,
                reason="同时间高序号归因。",
            ),
            seq=2,
        )
        await session.commit()

    response = await get_recommendations(harness)
    assert response.status_code == 200
    items = response.json()["items"]
    target = next(item for item in items if item["kp_id"] == str(scope.kp_for))
    assert target["recent_sample_count"] == 10
    assert target["recommended_path"] == "prerequisite"
    assert target["reason"] == "同时间高序号归因。"
    prerequisite = path_by_name(target, "prerequisite")
    assert prerequisite["applicable"] is True
    assert prerequisite["scope_kp_id"] == str(scope.kp_basic)
    assert prerequisite["bloom_level"] == "understand"


@pytest.mark.asyncio
async def test_query_count_is_constant_regardless_of_point_count(
    recommendation_api: RecommendationApiHarness,
) -> None:
    harness = recommendation_api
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
    try:
        async with harness.app.state.session_factory() as session:
            store = SqlAlchemyRecommendationStore(session)
            many = await store.load_points(
                user_id=scope.first_user,
                subject_id=None,
                now=now,
            )
        many_queries = list(statements)
        assert len(many) == 5

        async with harness.app.state.session_factory() as session:
            for point_id in (
                scope.kp_basic,
                scope.kp_consolidate,
                scope.kp_stable,
                scope.kp_inactive_chapter,
                scope.kp_other,
            ):
                await session.execute(
                    update(KnowledgePointRecord)
                    .where(KnowledgePointRecord.id == point_id)
                    .values(is_active=False)
                )
            await session.commit()

        statements.clear()
        async with harness.app.state.session_factory() as session:
            store = SqlAlchemyRecommendationStore(session)
            single = await store.load_points(
                user_id=scope.first_user,
                subject_id=None,
                now=now,
            )
        single_queries = list(statements)
    finally:
        event.remove(
            engine.sync_engine,
            "before_cursor_execute",
            before_cursor_execute,
        )

    assert [point.kp_id for point in single] == [scope.kp_for]
    assert len(single) == 1
    assert len(single_queries) == len(many_queries) == 5


@pytest.mark.asyncio
async def test_start_prerequisite_creates_mixed_ten_question_recommendation_task(
    recommendation_api: RecommendationApiHarness,
) -> None:
    harness = recommendation_api
    scope = harness.scope
    key = "recommendation-start-0001"
    response = await start_recommendation(
        harness,
        scope.kp_for,
        key=key,
    )
    assert response.status_code == 202, response.text
    created = response.json()
    assert set(created) == {
        "task_id",
        "exercise_id",
        "status",
        "queued",
        "queue_position",
    }
    assert created["status"] == "pending"
    assert created["queued"] is False
    assert created["queue_position"] is None
    task_id = UUID(created["task_id"])
    exercise_id = UUID(created["exercise_id"])

    async with harness.app.state.session_factory() as session:
        task = await session.get(GenerationTaskRecord, task_id)
        exercise = await session.get(ExerciseRecord, exercise_id)
        assert task is not None and exercise is not None
        assert task.user_id == scope.first_user
        assert task.task_type == "generate"
        assert task.task_group == "generation"
        assert task.status == "pending"
        assert task.model == "deepseek-flash"
        assert task.idempotency_key == key
        assert task.progress == {
            "stage": "retrieving",
            "target": 10,
            "succeeded": 0,
            "failed": 0,
            "details": [],
        }
        params = task.params
        assert params["subject_id"] == str(scope.subject)
        assert params["knowledge_point_ids"] == [str(scope.kp_basic)]
        assert params["primary_knowledge_point_id"] == str(scope.kp_basic)
        assert params["question_counts"] == MIXED_COUNTS
        assert params["difficulty"] == "basic"
        assert params["difficulty_mode"] == "auto"
        assert params["bloom_levels"] == ["understand"]
        assert params["recommendation_context"] == {
            "target_kp_id": str(scope.kp_for),
            "path": "prerequisite",
            "scope_kp_id": str(scope.kp_basic),
        }
        assert params["exercise_id"] == str(exercise_id)

        expected_scope_hash = hashlib.sha256(str(scope.kp_basic).encode("utf-8")).hexdigest()
        assert exercise.user_id == scope.first_user
        assert exercise.subject_id == scope.subject
        assert exercise.source == "recommendation"
        assert exercise.status == "preparing"
        assert exercise.total_count == 10
        assert exercise.kp_scope_hash == expected_scope_hash
        assert exercise.correct_count is None
        assert exercise.params_snapshot["question_counts"] == MIXED_COUNTS
        assert exercise.params_snapshot["knowledge_point_ids"] == [str(scope.kp_basic)]
        assert exercise.params_snapshot["bloom_levels"] == ["understand"]
        assert exercise.params_snapshot["difficulty"] == "basic"
        assert exercise.params_snapshot["difficulty_mode"] == "auto"
        assert exercise.params_snapshot["recommendation_context"] == {
            "target_kp_id": str(scope.kp_for),
            "path": "prerequisite",
            "scope_kp_id": str(scope.kp_basic),
        }
        assert "exercise_id" not in exercise.params_snapshot

        idempotency = await session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.user_id == scope.first_user,
                IdempotencyRecord.operation == "recommendation.create",
                IdempotencyRecord.idempotency_key == key,
            )
        )
        assert idempotency is not None
        assert idempotency.resource_type == "generation_task"
        assert idempotency.resource_id == task_id
        assert len(idempotency.request_hash) == 64
        assert idempotency.expires_at - idempotency.created_at == timedelta(hours=24)
        assert idempotency.response_snapshot == {
            "task_id": str(task_id),
            "exercise_id": str(exercise_id),
        }

        audit = await session.scalar(
            select(AuditLogRecord).where(
                AuditLogRecord.action == "recommendation_task_created",
                AuditLogRecord.target_id == task_id,
            )
        )
        assert audit is not None
        assert audit.actor_id == scope.first_user
        assert audit.target_type == "generation_task"
        assert audit.before is None
        assert audit.after == {
            "status": "pending",
            "exercise_id": str(exercise_id),
            "target_count": 10,
        }


@pytest.mark.asyncio
async def test_start_current_and_consolidate_use_resolved_scope_and_bloom(
    recommendation_api: RecommendationApiHarness,
) -> None:
    harness = recommendation_api
    scope = harness.scope
    current_response = await start_recommendation(
        harness,
        scope.kp_for,
        key="recommendation-current-0001",
        path="current",
    )
    assert current_response.status_code == 202, current_response.text
    await finish_active_tasks(harness)

    consolidate_response = await start_recommendation(
        harness,
        scope.kp_consolidate,
        key="recommendation-consolidate-0001",
        path="consolidate",
    )
    assert consolidate_response.status_code == 202, consolidate_response.text

    async with harness.app.state.session_factory() as session:
        current_task = await session.get(
            GenerationTaskRecord, UUID(current_response.json()["task_id"])
        )
        consolidate_task = await session.get(
            GenerationTaskRecord, UUID(consolidate_response.json()["task_id"])
        )
        assert current_task is not None and consolidate_task is not None
        assert current_task.params["knowledge_point_ids"] == [str(scope.kp_for)]
        assert current_task.params["bloom_levels"] == ["understand"]
        assert current_task.params["question_counts"] == MIXED_COUNTS
        assert current_task.params["difficulty"] == "basic"
        assert current_task.params["difficulty_mode"] == "auto"
        assert current_task.params["recommendation_context"] == {
            "target_kp_id": str(scope.kp_for),
            "path": "current",
            "scope_kp_id": str(scope.kp_for),
        }
        current_exercise = await session.get(
            ExerciseRecord, UUID(current_response.json()["exercise_id"])
        )
        assert current_exercise is not None
        assert current_exercise.source == "recommendation"
        assert current_exercise.total_count == 10
        assert (
            current_exercise.kp_scope_hash
            == hashlib.sha256(str(scope.kp_for).encode("utf-8")).hexdigest()
        )

        assert consolidate_task.params["knowledge_point_ids"] == [str(scope.kp_consolidate)]
        assert consolidate_task.params["bloom_levels"] == ["remember"]
        assert consolidate_task.params["question_counts"] == MIXED_COUNTS
        assert consolidate_task.params["recommendation_context"] == {
            "target_kp_id": str(scope.kp_consolidate),
            "path": "consolidate",
            "scope_kp_id": str(scope.kp_consolidate),
        }
        consolidate_exercise = await session.get(
            ExerciseRecord, UUID(consolidate_response.json()["exercise_id"])
        )
        assert consolidate_exercise is not None
        assert consolidate_exercise.source == "recommendation"
        assert consolidate_exercise.total_count == 10
        assert (
            consolidate_exercise.kp_scope_hash
            == hashlib.sha256(str(scope.kp_consolidate).encode("utf-8")).hexdigest()
        )


@pytest.mark.asyncio
async def test_start_prerequisite_falls_back_to_earliest_allowed_bloom(
    recommendation_api: RecommendationApiHarness,
) -> None:
    harness = recommendation_api
    scope = harness.scope
    prev_only = uuid4()
    target = uuid4()
    now = datetime.now(UTC)
    async with harness.app.state.session_factory() as session:
        session.add_all(
            [
                _kp(
                    prev_only,
                    subject=scope.subject,
                    chapter=scope.chapter,
                    code="loops.prev-only",
                    name="前驱仅记忆层",
                    bloom_levels=["remember"],
                    sort_order=5,
                ),
                _kp(
                    target,
                    subject=scope.subject,
                    chapter=scope.chapter,
                    code="loops.target-two",
                    name="结构化循环",
                    bloom_levels=["understand"],
                    sort_order=6,
                ),
            ]
        )
        await session.flush()
        add_mastery(
            session,
            user_id=scope.first_user,
            knowledge_point_id=prev_only,
            bloom_level="remember",
            value=0.20,
        )
        add_mastery(
            session,
            user_id=scope.first_user,
            knowledge_point_id=target,
            bloom_level="understand",
            value=0.20,
        )
        await add_answer(
            session,
            user_id=scope.first_user,
            subject_id=scope.subject,
            knowledge_point_ids=(target,),
            created_at=now - timedelta(days=2),
            is_correct=False,
            attribution=attribution_payload(
                current_kp_id=target,
                bloom_level="understand",
                conclusion="prerequisite_weak",
                suspect_kp_id=prev_only,
                reason="前驱仅允许记忆层，先补前驱。",
            ),
        )
        await session.commit()

    response = await start_recommendation(
        harness,
        target,
        key="recommendation-fallback-0001",
        path="prerequisite",
    )
    assert response.status_code == 202, response.text
    async with harness.app.state.session_factory() as session:
        task = await session.get(GenerationTaskRecord, UUID(response.json()["task_id"]))
        assert task is not None
        assert task.params["knowledge_point_ids"] == [str(prev_only)]
        assert task.params["bloom_levels"] == ["remember"]
        assert task.params["recommendation_context"] == {
            "target_kp_id": str(target),
            "path": "prerequisite",
            "scope_kp_id": str(prev_only),
        }
        exercise = await session.get(ExerciseRecord, UUID(response.json()["exercise_id"]))
        assert exercise is not None
        assert exercise.kp_scope_hash == hashlib.sha256(str(prev_only).encode("utf-8")).hexdigest()


@pytest.mark.asyncio
async def test_start_idempotency_replay_conflict_and_revalidation(
    recommendation_api: RecommendationApiHarness,
) -> None:
    harness = recommendation_api
    scope = harness.scope
    key = "recommendation-replay-0001"
    first = await start_recommendation(harness, scope.kp_for, key=key)
    assert first.status_code == 202, first.text
    created = first.json()

    replay = await start_recommendation(harness, scope.kp_for, key=key)
    assert replay.status_code == 202
    assert replay.json() == created

    conflict = await start_recommendation(
        harness,
        scope.kp_for,
        key=key,
        path="current",
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    async with harness.app.state.session_factory() as session:
        await session.execute(
            update(AnswerRecord)
            .where(
                AnswerRecord.user_id == scope.first_user,
                AnswerRecord.attribution["current_kp_id"].astext == str(scope.kp_for),
            )
            .values(attribution=None)
        )
        await session.commit()

    replay_after_change = await start_recommendation(
        harness,
        scope.kp_for,
        key=key,
    )
    assert replay_after_change.status_code == 202
    assert replay_after_change.json() == created

    new_key_prerequisite = await start_recommendation(
        harness,
        scope.kp_for,
        key="recommendation-replay-0002",
        path="prerequisite",
    )
    assert new_key_prerequisite.status_code == 409
    assert new_key_prerequisite.json()["code"] == "RECOMMENDATION_PATH_UNAVAILABLE"

    await finish_active_tasks(harness)
    new_key_current = await start_recommendation(
        harness,
        scope.kp_for,
        key="recommendation-replay-0003",
        path="current",
    )
    assert new_key_current.status_code == 202, new_key_current.text
    assert new_key_current.json()["task_id"] != created["task_id"]
    async with harness.app.state.session_factory() as session:
        tasks = list(
            await session.scalars(
                select(GenerationTaskRecord).where(GenerationTaskRecord.user_id == scope.first_user)
            )
        )
        assert len(tasks) == 2
        new_task = await session.get(GenerationTaskRecord, UUID(new_key_current.json()["task_id"]))
        assert new_task is not None
        assert new_task.params["recommendation_context"]["path"] == "current"
        assert new_task.params["knowledge_point_ids"] == [str(scope.kp_for)]


@pytest.mark.asyncio
async def test_start_validation_not_found_and_path_errors(
    recommendation_api: RecommendationApiHarness,
) -> None:
    harness = recommendation_api
    scope = harness.scope
    baseline = await table_counts(harness)
    missing_key = await start_recommendation(
        harness,
        scope.kp_for,
        key=None,
    )
    assert missing_key.status_code == 400
    assert missing_key.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"

    invalid_key = await start_recommendation(
        harness,
        scope.kp_for,
        key="short",
    )
    assert invalid_key.status_code == 400
    assert invalid_key.json()["code"] == "IDEMPOTENCY_KEY_INVALID"

    for bad_key in ("a" * 65, "recommendation key 0001", "recommendation/key/0001"):
        malformed_key = await start_recommendation(
            harness,
            scope.kp_for,
            key=bad_key,
        )
        assert malformed_key.status_code == 400
        assert malformed_key.json()["code"] == "IDEMPOTENCY_KEY_INVALID"

    invalid_path = await start_recommendation(
        harness,
        scope.kp_for,
        key="recommendation-error-0001",
        body={"path": "unknown"},
    )
    assert invalid_path.status_code == 422
    assert invalid_path.json()["code"] == "VALIDATION_ERROR"

    extra_field = await start_recommendation(
        harness,
        scope.kp_for,
        key="recommendation-error-0002",
        body={"path": "current", "count": 10},
    )
    assert extra_field.status_code == 422
    assert extra_field.json()["code"] == "VALIDATION_ERROR"

    missing_path = await start_recommendation(
        harness,
        scope.kp_for,
        key="recommendation-error-0003",
        body={},
    )
    assert missing_path.status_code == 422
    assert missing_path.json()["code"] == "VALIDATION_ERROR"

    for index, kp_id in enumerate(
        (
            uuid4(),
            scope.kp_inactive,
            scope.kp_inactive_chapter,
            scope.kp_disabled_subject,
        )
    ):
        response = await start_recommendation(
            harness,
            kp_id,
            key=f"recommendation-not-found-{index:04d}",
        )
        assert response.status_code == 404
        assert response.json()["code"] == "KNOWLEDGE_POINT_NOT_FOUND"

    inapplicable = (
        (scope.kp_basic, "prerequisite"),
        (scope.kp_consolidate, "current"),
        (scope.kp_for, "consolidate"),
        # 考点与路径均可用但不在当前 Top 3 内，同样按路径不可用拒绝
        (scope.kp_other, "current"),
    )
    for index, (kp_id, path) in enumerate(inapplicable):
        response = await start_recommendation(
            harness,
            kp_id,
            key=f"recommendation-unavailable-{index:04d}",
            path=path,
        )
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "RECOMMENDATION_PATH_UNAVAILABLE"

    cross_user = await start_recommendation(
        harness,
        scope.kp_for,
        key="recommendation-cross-user-0001",
        path="prerequisite",
        auth=harness.second_student,
    )
    assert cross_user.status_code == 409
    assert cross_user.json()["code"] == "RECOMMENDATION_PATH_UNAVAILABLE"

    assert await table_counts(harness) == baseline


@pytest.mark.asyncio
async def test_task_group_and_scope_conflicts_are_shared_with_generation(
    recommendation_api: RecommendationApiHarness,
) -> None:
    harness = recommendation_api
    scope = harness.scope

    async def create_normal(key: str, kp_id: UUID) -> httpx.Response:
        return await harness.client.post(
            "/api/v1/generation-tasks",
            headers={
                **harness.first_student,
                "Idempotency-Key": key,
            },
            json={
                "subject_id": str(scope.subject),
                "knowledge_point_ids": [str(kp_id)],
                "question_counts": {"single_choice": 5},
                "difficulty": "auto",
                "bloom_levels": [],
            },
        )

    normal = await create_normal("generation-block-0001", scope.kp_stable)
    assert normal.status_code == 202, normal.text
    blocked = await start_recommendation(
        harness,
        scope.kp_for,
        key="recommendation-block-0001",
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "GENERATION_ACTIVE_SCOPE_EXISTS"
    assert blocked.json()["message"] == "已有进行中的生成任务"
    assert blocked.json()["details"] == {
        "existing_exercise_id": normal.json()["exercise_id"],
        "existing_task_id": normal.json()["task_id"],
    }
    await finish_active_tasks(harness)

    same_scope_normal = await create_normal("generation-block-0002", scope.kp_basic)
    assert same_scope_normal.status_code == 202, same_scope_normal.text
    same_scope_blocked = await start_recommendation(
        harness,
        scope.kp_for,
        key="recommendation-block-0002",
    )
    assert same_scope_blocked.status_code == 409
    assert same_scope_blocked.json()["code"] == "GENERATION_ACTIVE_SCOPE_EXISTS"
    assert same_scope_blocked.json()["message"] == "该考点范围已有进行中的练习"
    assert same_scope_blocked.json()["details"] == {
        "existing_exercise_id": same_scope_normal.json()["exercise_id"],
        "existing_task_id": same_scope_normal.json()["task_id"],
    }
    await finish_active_tasks(harness)

    recommendation = await start_recommendation(
        harness,
        scope.kp_for,
        key="recommendation-block-0003",
    )
    assert recommendation.status_code == 202, recommendation.text
    blocked_normal = await create_normal("generation-block-0003", scope.kp_basic)
    assert blocked_normal.status_code == 409
    assert blocked_normal.json()["code"] == "GENERATION_ACTIVE_SCOPE_EXISTS"
    assert blocked_normal.json()["message"] == "该考点范围已有进行中的练习"
    assert blocked_normal.json()["details"] == {
        "existing_exercise_id": recommendation.json()["exercise_id"],
        "existing_task_id": recommendation.json()["task_id"],
    }
    blocked_other_scope = await create_normal("generation-block-0004", scope.kp_stable)
    assert blocked_other_scope.status_code == 409
    assert blocked_other_scope.json()["code"] == "GENERATION_ACTIVE_SCOPE_EXISTS"
    assert blocked_other_scope.json()["message"] == "已有进行中的生成任务"


@pytest.mark.asyncio
async def test_concurrent_same_key_recommendation_creates_one_task(
    recommendation_api: RecommendationApiHarness,
) -> None:
    harness = recommendation_api
    scope = harness.scope
    key = "recommendation-concurrent-0001"
    headers = start_headers(harness.first_student, key)
    responses = await asyncio.gather(
        harness.client.post(
            f"/api/v1/recommendations/{scope.kp_for}/start",
            headers=headers,
            json={"path": "prerequisite"},
        ),
        harness.client.post(
            f"/api/v1/recommendations/{scope.kp_for}/start",
            headers=headers,
            json={"path": "prerequisite"},
        ),
    )
    assert [response.status_code for response in responses] == [202, 202]
    bodies = [response.json() for response in responses]
    assert bodies[0]["task_id"] == bodies[1]["task_id"]
    assert bodies[0]["exercise_id"] == bodies[1]["exercise_id"]
    async with harness.app.state.session_factory() as session:
        tasks = list(
            await session.scalars(
                select(GenerationTaskRecord).where(GenerationTaskRecord.user_id == scope.first_user)
            )
        )
        assert len(tasks) == 1
        exercises = list(
            await session.scalars(
                select(ExerciseRecord).where(
                    ExerciseRecord.user_id == scope.first_user,
                    ExerciseRecord.source == "recommendation",
                )
            )
        )
        assert len(exercises) == 1
        idempotency = list(
            await session.scalars(
                select(IdempotencyRecord).where(IdempotencyRecord.user_id == scope.first_user)
            )
        )
        assert len(idempotency) == 1
