"""题目反馈与复核闭环 HTTP 集成测试。"""

from __future__ import annotations

import asyncio
import hashlib
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.core.security import PasswordHasher
from app.domain.questions import normalize_question_stem
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.db import UserRecord
from app.infrastructure.knowledge_models import (
    AuditLogRecord,
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.question_feedback_models import QuestionFeedbackRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.wrong_review_models import (
    ReviewPlanRecord,
    WrongQuestionRecord,
)
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "feedback integration password"
ENCRYPTION_KEY = "feedback-integration-encryption-key-32b"
SUSPEND_THRESHOLD = 3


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
class FeedbackScope:
    users: dict[str, UUID]
    subject: UUID
    other_subject: UUID
    kps: dict[str, UUID]
    kp_other: UUID
    questions: dict[str, UUID]
    exercises: dict[str, UUID]


@dataclass(frozen=True)
class FeedbackHarness:
    client: httpx.AsyncClient
    app: object
    scope: FeedbackScope
    admin_auth: dict[str, str]
    student_auth: dict[str, dict[str, str]]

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


def _question_fields(stem: str) -> dict[str, object]:
    return {
        "type": "single_choice",
        "stem": stem,
        "normalized_stem_hash": hashlib.sha256(stem.encode("utf-8")).hexdigest(),
        "options": _options(),
        "answer": {"correct_keys": ["A"]},
        "analysis": "循环结构解析",
        "error_cause_hint": "概念理解",
        "difficulty": "basic",
        "bloom_level": "understand",
        "self_assessed_difficulty": "basic",
        "payload": {},
        "source": "ai",
        "source_model": "deepseek-flash",
        "quality_score": Decimal("4.50"),
        "quality_detail": {},
        "version": 1,
        "embedding": None,
        "embedding_model": None,
        "embedding_dimension": None,
        "is_deleted": False,
    }


async def _sign_in(client: httpx.AsyncClient, login: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
async def feedback_api(
    empty_test_database: None,
    test_database_url: str,
    tmp_path: Path,
) -> AsyncIterator[FeedbackHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={
            "database_url": test_database_url,
            "storage_root": tmp_path / "storage",
            "llm_provider": "deterministic_fake",
            "embedding_provider": "deterministic_fake",
            "model_settings_encryption_key": None,
            "jwt_secret": ENCRYPTION_KEY,
            "question_feedback_suspend_threshold": SUSPEND_THRESHOLD,
        }
    )
    app = create_app(settings)
    users = {
        "admin": uuid4(),
        "s1": uuid4(),
        "s2": uuid4(),
        "s3": uuid4(),
        "s4": uuid4(),
    }
    subject = uuid4()
    other_subject = uuid4()
    chapter = uuid4()
    kps = {
        "primary": uuid4(),
        "alt": uuid4(),
        "apply_only": uuid4(),
        "inactive": uuid4(),
        "linked": uuid4(),
    }
    kp_other = uuid4()
    other_chapter = uuid4()
    questions = {
        "active": uuid4(),
        "private": uuid4(),
        "discarded": uuid4(),
        "generating": uuid4(),
        "suspended_one": uuid4(),
        "suspended_two": uuid4(),
        "orphan": uuid4(),
    }
    exercises = {
        "ongoing_one": uuid4(),
        "abandoned_one": uuid4(),
        "ongoing_two": uuid4(),
        "ongoing_three": uuid4(),
        "ongoing_four": uuid4(),
    }
    now = datetime.now(UTC)
    password_hash = PasswordHasher().hash(PASSWORD)
    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=users["admin"],
                    login="feedback-admin@example.com",
                    password_hash=password_hash,
                    role="admin",
                    status="active",
                ),
                *[
                    UserRecord(
                        id=users[key],
                        login=f"feedback-{key}@example.com",
                        password_hash=password_hash,
                        role="student",
                        status="active",
                    )
                    for key in ("s1", "s2", "s3", "s4")
                ],
            ]
        )
        await session.flush()
        session.add_all(
            [
                SubjectRecord(
                    id=subject,
                    code="feedback-python",
                    name="反馈测试课程",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
                SubjectRecord(
                    id=other_subject,
                    code="feedback-other",
                    name="其他课程",
                    description=None,
                    sort_order=0,
                    is_active=True,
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
                    id=other_chapter,
                    subject_id=other_subject,
                    code="basics",
                    name="基础",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                KnowledgePointRecord(
                    id=kps["primary"],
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
                    id=kps["alt"],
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
                KnowledgePointRecord(
                    id=kps["apply_only"],
                    subject_id=subject,
                    chapter_id=chapter,
                    code="loops.apply",
                    name="循环应用",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["apply"],
                    sort_order=2,
                    is_active=True,
                ),
                KnowledgePointRecord(
                    id=kps["inactive"],
                    subject_id=subject,
                    chapter_id=chapter,
                    code="loops.old",
                    name="停用考点",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand"],
                    sort_order=3,
                    is_active=False,
                ),
                KnowledgePointRecord(
                    id=kps["linked"],
                    subject_id=subject,
                    chapter_id=chapter,
                    code="loops.nested",
                    name="循环嵌套",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand", "apply"],
                    sort_order=4,
                    is_active=True,
                ),
                KnowledgePointRecord(
                    id=kp_other,
                    subject_id=other_subject,
                    chapter_id=other_chapter,
                    code="other.kp",
                    name="其他考点",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand"],
                    sort_order=0,
                    is_active=True,
                ),
            ]
        )
        await session.flush()
        statuses = {
            "active": ("active", "public", None, None),
            "private": ("auto_passed", "private", None, None),
            "discarded": ("discarded", "private", None, None),
            "generating": ("generating", "private", None, None),
            "suspended_one": (
                "suspended",
                "private",
                "active",
                "public",
            ),
            "suspended_two": (
                "suspended",
                "private",
                "active",
                "public",
            ),
            "orphan": ("active", "public", None, None),
        }
        for key, question_id in questions.items():
            status, visibility, previous_status, previous_visibility = statuses[key]
            session.add(
                QuestionRecord(
                    id=question_id,
                    subject_id=subject,
                    status=status,
                    visibility=visibility,
                    previous_status=previous_status,
                    previous_visibility=previous_visibility,
                    owner_id=users["admin"],
                    created_by=users["admin"],
                    created_at=now,
                    updated_at=now,
                    **_question_fields(f"反馈测试题 {key}"),
                )
            )
        await session.flush()
        for question_id in questions.values():
            session.add(
                QuestionKnowledgePointRecord(
                    question_id=question_id,
                    knowledge_point_id=kps["primary"],
                    subject_id=subject,
                    is_primary=True,
                )
            )
        exercise_defs = [
            (
                "ongoing_one",
                "s1",
                "ongoing",
                ["active", "private", "discarded", "generating", "suspended_one"],
            ),
            ("abandoned_one", "s1", "abandoned", ["active"]),
            ("ongoing_two", "s2", "ongoing", ["active", "private", "suspended_two"]),
            ("ongoing_three", "s3", "ongoing", ["active", "private"]),
            ("ongoing_four", "s4", "ongoing", ["active", "private"]),
        ]
        for exercise_key, owner_key, status, question_keys in exercise_defs:
            exercise_id = exercises[exercise_key]
            session.add(
                ExerciseRecord(
                    id=exercise_id,
                    user_id=users[owner_key],
                    subject_id=subject,
                    source="generation",
                    params_snapshot={},
                    status=status,
                    total_count=len(question_keys),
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
            for seq, question_key in enumerate(question_keys, start=1):
                session.add(
                    ExerciseItemRecord(
                        id=uuid4(),
                        exercise_id=exercise_id,
                        question_id=questions[question_key],
                        snapshot={"type": "single_choice", "stem": f"快照 {question_key}"},
                        seq=seq,
                        answer=None,
                        is_correct=None,
                        error_cause=None,
                        duration_ms=None,
                    )
                )
        await session.commit()
    scope = FeedbackScope(
        users=users,
        subject=subject,
        other_subject=other_subject,
        kps=kps,
        kp_other=kp_other,
        questions=questions,
        exercises=exercises,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        admin_auth = await _sign_in(client, "feedback-admin@example.com")
        student_auth = {
            key: await _sign_in(client, f"feedback-{key}@example.com")
            for key in ("s1", "s2", "s3", "s4")
        }
        yield FeedbackHarness(
            client=client,
            app=app,
            scope=scope,
            admin_auth=admin_auth,
            student_auth=student_auth,
        )
    await app.state.engine.dispose()


async def _submit(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    *,
    question_id: UUID,
    exercise_id: UUID,
    feedback_type: str = "wrong_answer",
    description: str | None = None,
) -> httpx.Response:
    payload: dict[str, object] = {
        "exercise_id": str(exercise_id),
        "feedback_type": feedback_type,
    }
    if description is not None:
        payload["description"] = description
    return await client.post(
        f"/api/v1/questions/{question_id}/feedback",
        headers=auth,
        json=payload,
    )


async def _my_list(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    **params: object,
) -> httpx.Response:
    return await client.get(
        "/api/v1/me/feedbacks", headers=auth, params=params
    )


async def _admin_list(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    question_id: UUID,
) -> httpx.Response:
    return await client.get(
        f"/api/v1/admin/questions/{question_id}/feedbacks", headers=auth
    )


async def _resolve(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    feedback_id: UUID,
    payload: dict[str, object],
) -> httpx.Response:
    return await client.post(
        f"/api/v1/admin/feedbacks/{feedback_id}/resolve",
        headers=auth,
        json=payload,
    )


async def _revision_queue(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    *,
    queue: str = "revision",
) -> httpx.Response:
    return await client.get(
        "/api/v1/admin/review-queue",
        headers=auth,
        params={"queue": queue, "size": 50},
    )


def _valid_patch() -> dict[str, object]:
    return {
        "stem": "修订后的题干：break 的作用是什么？",
        "options": _options(),
        "answer": {"correct_keys": ["B"]},
        "analysis": "修订后的解析：break 结束循环。",
        "error_cause_hint": "概念理解",
        "difficulty": "intermediate",
        "bloom_level": "apply",
        "self_assessed_difficulty": "intermediate",
    }


async def _count_rows(
    harness: FeedbackHarness,
    model: type,
    *conditions: object,
) -> int:
    async with harness.sessions() as session:
        from sqlalchemy import func

        return int(
            await session.scalar(
                select(func.count()).select_from(model).where(*conditions)
            )
            or 0
        )


@pytest.mark.asyncio
async def test_feedback_submission_validation_and_idempotency(
    feedback_api: FeedbackHarness,
) -> None:
    harness = feedback_api
    scope = harness.scope
    s1 = harness.student_auth["s1"]
    question_id = scope.questions["active"]
    exercise_id = scope.exercises["ongoing_one"]

    unauth = await harness.client.post(
        f"/api/v1/questions/{question_id}/feedback",
        json={"exercise_id": str(exercise_id), "feedback_type": "wrong_answer"},
    )
    assert unauth.status_code == 401

    foreign = await _submit(
        harness.client,
        harness.student_auth["s2"],
        question_id=question_id,
        exercise_id=exercise_id,
    )
    assert foreign.status_code == 404
    assert foreign.json()["code"] == "EXERCISE_NOT_FOUND"

    unknown_question = await _submit(
        harness.client,
        harness.student_auth["s2"],
        question_id=scope.questions["orphan"],
        exercise_id=scope.exercises["ongoing_two"],
    )
    assert unknown_question.status_code == 404
    assert unknown_question.json()["code"] == "FEEDBACK_QUESTION_NOT_FOUND"

    for payload in (
        {"exercise_id": str(exercise_id), "feedback_type": "unknown"},
        {"exercise_id": str(exercise_id), "feedback_type": "other"},
        {"exercise_id": str(exercise_id), "feedback_type": "other", "description": "   "},
        {
            "exercise_id": str(exercise_id),
            "feedback_type": "wrong_answer",
            "description": "字" * 501,
        },
        {
            "exercise_id": str(exercise_id),
            "feedback_type": "wrong_answer",
            "extra": 1,
        },
    ):
        response = await harness.client.post(
            f"/api/v1/questions/{question_id}/feedback",
            headers=s1,
            json=payload,
        )
        assert response.status_code == 422, payload
        assert response.json()["code"] == "VALIDATION_ERROR"

    for key in ("discarded", "generating"):
        blocked = await _submit(
            harness.client,
            s1,
            question_id=scope.questions[key],
            exercise_id=exercise_id,
        )
        assert blocked.status_code == 409
        assert blocked.json()["code"] == "FEEDBACK_NOT_AVAILABLE"

    created = await _submit(
        harness.client,
        s1,
        question_id=question_id,
        exercise_id=exercise_id,
        feedback_type="other",
        description="  其他补充说明  ",
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["feedback_type"] == "other"
    assert body["feedback_type_label"] == "其他"
    assert body["description"] == "其他补充说明"
    assert body["status"] == "pending"
    assert body["status_label"] == "待处理"
    assert body["already_submitted"] is False
    assert body["auto_suspended"] is False
    assert body["exercise_id"] == str(exercise_id)

    duplicate = await _submit(
        harness.client,
        s1,
        question_id=question_id,
        exercise_id=exercise_id,
        feedback_type="other",
        description="重复提交",
    )
    assert duplicate.status_code == 200
    duplicate_body = duplicate.json()
    assert duplicate_body["id"] == body["id"]
    assert duplicate_body["already_submitted"] is True
    assert duplicate_body["description"] == "其他补充说明"
    assert duplicate_body["auto_suspended"] is False
    assert (
        await _count_rows(
            harness,
            QuestionFeedbackRecord,
            QuestionFeedbackRecord.question_id == question_id,
            QuestionFeedbackRecord.feedback_type == "other",
        )
        == 1
    )

    # 不同学生与废弃练习均可提交；描述留空非 other 可省略
    s2_created = await _submit(
        harness.client,
        harness.student_auth["s2"],
        question_id=question_id,
        exercise_id=scope.exercises["ongoing_two"],
    )
    assert s2_created.status_code == 201
    assert s2_created.json()["description"] is None
    abandoned_created = await _submit(
        harness.client,
        s1,
        question_id=question_id,
        exercise_id=scope.exercises["abandoned_one"],
        feedback_type="ambiguous_stem",
    )
    assert abandoned_created.status_code == 201
    assert abandoned_created.json()["exercise_id"] == str(
        scope.exercises["abandoned_one"]
    )


@pytest.mark.asyncio
async def test_feedback_auto_suspend_threshold_audit_and_queue(
    feedback_api: FeedbackHarness,
) -> None:
    harness = feedback_api
    scope = harness.scope
    question_id = scope.questions["active"]

    first = await _submit(
        harness.client,
        harness.student_auth["s1"],
        question_id=question_id,
        exercise_id=scope.exercises["ongoing_one"],
    )
    second = await _submit(
        harness.client,
        harness.student_auth["s2"],
        question_id=question_id,
        exercise_id=scope.exercises["ongoing_two"],
    )
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["auto_suspended"] is False
    assert second.json()["auto_suspended"] is False
    assert (
        await _count_rows(
            harness,
            QuestionFeedbackRecord,
            QuestionFeedbackRecord.question_id == question_id,
        )
        == 2
    )

    # 有 pending 反馈的 active 题进入复核池，待公共化队列口径不变
    revision = await _revision_queue(harness.client, harness.admin_auth)
    assert revision.status_code == 200
    revision_body = revision.json()
    revision_items = {item["id"]: item for item in revision_body["items"]}
    assert str(question_id) in revision_items
    assert revision_items[str(question_id)]["feedback_count"] == 2
    assert revision_body["counts"]["revision"] == 3  # active + 两个 suspended
    pending = await _revision_queue(
        harness.client, harness.admin_auth, queue="pending"
    )
    pending_items = {item["id"] for item in pending.json()["items"]}
    assert str(question_id) not in pending_items
    assert str(scope.questions["private"]) in pending_items

    third = await _submit(
        harness.client,
        harness.student_auth["s3"],
        question_id=question_id,
        exercise_id=scope.exercises["ongoing_three"],
    )
    assert third.status_code == 201, third.text
    assert third.json()["auto_suspended"] is True

    async with harness.sessions() as session:
        record = await session.get(QuestionRecord, question_id)
        assert record is not None
        assert record.status == "suspended"
        assert record.visibility == "private"
        assert record.previous_status == "active"
        assert record.previous_visibility == "public"
        assert record.version == 2
        audits = list(
            await session.scalars(
                select(AuditLogRecord).where(
                    AuditLogRecord.action == "question.feedback_suspend",
                    AuditLogRecord.target_id == question_id,
                )
            )
        )
        assert len(audits) == 1
        assert audits[0].actor_id is None
        assert audits[0].target_type == "question"
        assert audits[0].after is not None
        assert audits[0].after["feedback_count"] == 3
        assert audits[0].after["threshold"] == SUSPEND_THRESHOLD
        assert audits[0].before == {
            "status": "active",
            "visibility": "public",
            "version": 1,
        }

    # 同学生重复提交不计次，也不重复触发停用
    duplicate = await _submit(
        harness.client,
        harness.student_auth["s3"],
        question_id=question_id,
        exercise_id=scope.exercises["ongoing_three"],
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["already_submitted"] is True
    assert duplicate.json()["auto_suspended"] is False

    revision_after = await _revision_queue(harness.client, harness.admin_auth)
    items_after = {
        item["id"]: item for item in revision_after.json()["items"]
    }
    assert items_after[str(question_id)]["status"] == "suspended"
    assert items_after[str(question_id)]["feedback_count"] == 3


@pytest.mark.asyncio
async def test_rejected_feedback_not_counted_and_private_origin(
    feedback_api: FeedbackHarness,
) -> None:
    harness = feedback_api
    scope = harness.scope
    question_id = scope.questions["private"]

    first = await _submit(
        harness.client,
        harness.student_auth["s1"],
        question_id=question_id,
        exercise_id=scope.exercises["ongoing_one"],
        feedback_type="wrong_answer",
    )
    assert first.status_code == 201
    rejected = await _resolve(
        harness.client,
        harness.admin_auth,
        UUID(first.json()["id"]),
        {"action": "reject", "note": "不成立"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"

    for key in ("s2", "s3"):
        response = await _submit(
            harness.client,
            harness.student_auth[key],
            question_id=question_id,
            exercise_id=scope.exercises[f"ongoing_{'two' if key == 's2' else 'three'}"],
            feedback_type="wrong_answer",
        )
        assert response.status_code == 201
        assert response.json()["auto_suspended"] is False
        async with harness.sessions() as session:
            record = await session.get(QuestionRecord, question_id)
            assert record is not None and record.status == "auto_passed"

    # 不采纳的一条不计入；s2+s3=2 未达阈值；s4 达到 3 触发停用
    fourth = await _submit(
        harness.client,
        harness.student_auth["s4"],
        question_id=question_id,
        exercise_id=scope.exercises["ongoing_four"],
        feedback_type="wrong_answer",
    )
    assert fourth.status_code == 201, fourth.text
    assert fourth.json()["auto_suspended"] is True
    async with harness.sessions() as session:
        record = await session.get(QuestionRecord, question_id)
        assert record is not None
        assert record.status == "suspended"
        assert record.visibility == "private"
        assert record.previous_status == "auto_passed"
        assert record.previous_visibility == "private"
        assert record.version == 2


@pytest.mark.asyncio
async def test_my_feedback_list_unread_and_read(
    feedback_api: FeedbackHarness,
) -> None:
    harness = feedback_api
    scope = harness.scope
    s1 = harness.student_auth["s1"]
    s2 = harness.student_auth["s2"]
    active = scope.questions["active"]
    private = scope.questions["private"]

    first = await _submit(
        harness.client,
        s1,
        question_id=active,
        exercise_id=scope.exercises["ongoing_one"],
        feedback_type="wrong_answer",
        description="答案不对",
    )
    second = await _submit(
        harness.client,
        s1,
        question_id=active,
        exercise_id=scope.exercises["ongoing_one"],
        feedback_type="ambiguous_stem",
    )
    third = await _submit(
        harness.client,
        s1,
        question_id=private,
        exercise_id=scope.exercises["ongoing_one"],
        feedback_type="duplicate",
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert third.status_code == 201
    other = await _submit(
        harness.client,
        s2,
        question_id=active,
        exercise_id=scope.exercises["ongoing_two"],
    )
    assert other.status_code == 201

    listed = await _my_list(harness.client, s1)
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 3
    assert body["unread_count"] == 0
    assert all(item["unread"] is False for item in body["items"])
    assert all(item["status"] == "pending" for item in body["items"])

    filtered_question = await _my_list(
        harness.client, s1, question_id=str(active)
    )
    assert filtered_question.json()["total"] == 2
    filtered_exercise = await _my_list(
        harness.client, s1, question_id=str(private)
    )
    assert filtered_exercise.json()["total"] == 1

    paged = await _my_list(harness.client, s1, page=1, size=1)
    assert paged.json()["total"] == 3
    assert len(paged.json()["items"]) == 1

    pending_read = await harness.client.post(
        f"/api/v1/me/feedbacks/{first.json()['id']}/read", headers=s1
    )
    assert pending_read.status_code == 409
    assert pending_read.json()["code"] == "FEEDBACK_NOT_RESOLVED"

    rejected = await _resolve(
        harness.client,
        harness.admin_auth,
        UUID(first.json()["id"]),
        {"action": "reject", "note": "已核对"},
    )
    assert rejected.status_code == 200

    after_reject = await _my_list(harness.client, s1)
    assert after_reject.json()["unread_count"] == 1
    unread_only = await _my_list(harness.client, s1, unread_only="true")
    assert unread_only.json()["total"] == 1
    unread_item = unread_only.json()["items"][0]
    assert unread_item["id"] == first.json()["id"]
    assert unread_item["unread"] is True
    assert unread_item["resolution_label"] is None
    assert unread_item["resolution_note"] == "已核对"
    assert unread_item["question_stem_preview"].startswith("反馈测试题 active")

    foreign_read = await harness.client.post(
        f"/api/v1/me/feedbacks/{first.json()['id']}/read", headers=s2
    )
    assert foreign_read.status_code == 404
    assert foreign_read.json()["code"] == "FEEDBACK_NOT_FOUND"

    marked = await harness.client.post(
        f"/api/v1/me/feedbacks/{first.json()['id']}/read", headers=s1
    )
    assert marked.status_code == 200
    read_at = marked.json()["read_at"]
    repeated = await harness.client.post(
        f"/api/v1/me/feedbacks/{first.json()['id']}/read", headers=s1
    )
    assert repeated.status_code == 200
    assert repeated.json()["read_at"] == read_at
    assert (await _my_list(harness.client, s1)).json()["unread_count"] == 0

    await _resolve(
        harness.client,
        harness.admin_auth,
        UUID(second.json()["id"]),
        {"action": "reject", "note": "重复处理说明"},
    )
    assert (await _my_list(harness.client, s1)).json()["unread_count"] == 1
    read_all = await harness.client.post(
        "/api/v1/me/feedbacks/read-all", headers=s1
    )
    assert read_all.status_code == 200
    assert read_all.json()["updated"] == 1
    again = await harness.client.post(
        "/api/v1/me/feedbacks/read-all", headers=s1
    )
    assert again.json()["updated"] == 0
    assert (await _my_list(harness.client, s1)).json()["unread_count"] == 0


@pytest.mark.asyncio
async def test_admin_list_feedback_summary_and_permissions(
    feedback_api: FeedbackHarness,
) -> None:
    harness = feedback_api
    scope = harness.scope
    question_id = scope.questions["active"]
    exercise_by_student = {
        "s1": scope.exercises["ongoing_one"],
        "s2": scope.exercises["ongoing_two"],
        "s3": scope.exercises["ongoing_three"],
    }
    for key, feedback_type, description in (
        ("s1", "wrong_answer", "答案应选 B"),
        ("s2", "wrong_answer", "答案有误"),
        ("s3", "other", "题干缺条件"),
    ):
        response = await _submit(
            harness.client,
            harness.student_auth[key],
            question_id=question_id,
            exercise_id=exercise_by_student[key],
            feedback_type=feedback_type,
            description=description,
        )
        assert response.status_code == 201, response.text

    forbidden = await _admin_list(
        harness.client, harness.student_auth["s1"], question_id
    )
    assert forbidden.status_code == 403

    response = await _admin_list(
        harness.client, harness.admin_auth, question_id
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["question_id"] == str(question_id)
    assert len(body["items"]) == 3
    assert {item["student"]["login"] for item in body["items"]} == {
        "feedback-s1@example.com",
        "feedback-s2@example.com",
        "feedback-s3@example.com",
    }
    assert all(item["status"] == "pending" for item in body["items"])
    assert all(item["resolution_label"] is None for item in body["items"])
    assert all(item["resolved_by_login"] is None for item in body["items"])
    summary = body["summary"]
    assert summary["pending"] == 3
    assert summary["adopted"] == 0
    assert summary["rejected"] == 0
    by_type = {item["feedback_type"]: item for item in summary["by_type"]}
    assert by_type["wrong_answer"]["pending"] == 2
    assert by_type["other"]["pending"] == 1
    assert by_type["duplicate"]["pending"] == 0

    missing = await _admin_list(
        harness.client, harness.admin_auth, uuid4()
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "QUESTION_NOT_FOUND"


@pytest.mark.asyncio
async def test_admin_reject_and_already_resolved(
    feedback_api: FeedbackHarness,
) -> None:
    harness = feedback_api
    scope = harness.scope
    question_id = scope.questions["active"]
    created = await _submit(
        harness.client,
        harness.student_auth["s1"],
        question_id=question_id,
        exercise_id=scope.exercises["ongoing_one"],
        feedback_type="wrong_answer",
        description="答案不对",
    )
    feedback_id = UUID(created.json()["id"])

    forbidden = await _resolve(
        harness.client,
        harness.student_auth["s1"],
        feedback_id,
        {"action": "reject"},
    )
    assert forbidden.status_code == 403

    bad_payload = await _resolve(
        harness.client,
        harness.admin_auth,
        feedback_id,
        {"action": "reject", "version": 1},
    )
    assert bad_payload.status_code == 422
    assert bad_payload.json()["code"] == "VALIDATION_ERROR"

    resolved = await _resolve(
        harness.client,
        harness.admin_auth,
        feedback_id,
        {"action": "reject", "note": "  证据不足  "},
    )
    assert resolved.status_code == 200, resolved.text
    body = resolved.json()
    assert body["status"] == "rejected"
    assert body["status_label"] == "不采纳"
    assert body["resolution_kind"] is None
    assert body["resolution_label"] is None
    assert body["resolution_note"] == "证据不足"
    assert body["question_version"] == 1
    assert body["question_status"] == "active"
    assert body["question_visibility"] == "public"
    assert body["pending_count"] == 0

    async with harness.sessions() as session:
        question = await session.get(QuestionRecord, question_id)
        assert question is not None and question.version == 1
        assert question.status == "active"
        audits = list(
            await session.scalars(
                select(AuditLogRecord).where(
                    AuditLogRecord.action == "feedback.reject",
                    AuditLogRecord.target_id == feedback_id,
                )
            )
        )
        assert len(audits) == 1
        assert audits[0].actor_id == scope.users["admin"]
        assert audits[0].target_type == "question_feedback"

    listed = await _admin_list(
        harness.client, harness.admin_auth, question_id
    )
    item = listed.json()["items"][0]
    assert item["status"] == "rejected"
    assert item["resolved_by_login"] == "feedback-admin@example.com"

    repeat = await _resolve(
        harness.client,
        harness.admin_auth,
        feedback_id,
        {"action": "reject", "note": "再次处理"},
    )
    assert repeat.status_code == 409
    assert repeat.json()["code"] == "FEEDBACK_ALREADY_RESOLVED"

    missing = await _resolve(
        harness.client,
        harness.admin_auth,
        uuid4(),
        {"action": "reject"},
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "FEEDBACK_NOT_FOUND"


@pytest.mark.asyncio
async def test_admin_adopt_edit_updates_question_and_audit(
    feedback_api: FeedbackHarness,
) -> None:
    harness = feedback_api
    scope = harness.scope
    question_id = scope.questions["active"]
    created = await _submit(
        harness.client,
        harness.student_auth["s1"],
        question_id=question_id,
        exercise_id=scope.exercises["ongoing_one"],
        feedback_type="wrong_answer",
        description="答案应为 B",
    )
    feedback_id = UUID(created.json()["id"])
    patch = _valid_patch()

    missing_patch = await _resolve(
        harness.client,
        harness.admin_auth,
        feedback_id,
        {"action": "adopt_edit", "version": 1},
    )
    assert missing_patch.status_code == 422
    assert missing_patch.json()["code"] == "VALIDATION_ERROR"

    invalid_patch = await _resolve(
        harness.client,
        harness.admin_auth,
        feedback_id,
        {"action": "adopt_edit", "version": 1, "patch": {"stem": "只有题干"}},
    )
    assert invalid_patch.status_code == 422
    assert invalid_patch.json()["code"] == "REVIEW_PATCH_INVALID"

    conflict = await _resolve(
        harness.client,
        harness.admin_auth,
        feedback_id,
        {"action": "adopt_edit", "version": 9, "patch": patch},
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "REVIEW_CONFLICT"
    assert conflict.json()["details"]["current_version"] == 1

    bloom_invalid = await _resolve(
        harness.client,
        harness.admin_auth,
        feedback_id,
        {
            "action": "adopt_edit",
            "version": 1,
            "patch": {**patch, "bloom_level": "remember"},
        },
    )
    assert bloom_invalid.status_code == 422
    assert bloom_invalid.json()["code"] == "QUESTION_VALIDATION_FAILED"

    async with harness.sessions() as session, session.begin():
        question = await session.get(QuestionRecord, question_id)
        assert question is not None
        question.embedding = [0.0] * 1024
        question.embedding_model = "old-embedding"
        question.embedding_dimension = 1024

    resolved = await _resolve(
        harness.client,
        harness.admin_auth,
        feedback_id,
        {
            "action": "adopt_edit",
            "version": 1,
            "patch": patch,
            "note": " 已按反馈修改 ",
        },
    )
    assert resolved.status_code == 200, resolved.text
    body = resolved.json()
    assert body["status"] == "adopted"
    assert body["status_label"] == "已采纳"
    assert body["resolution_kind"] == "question_edit"
    assert body["resolution_label"] == "已修改题目"
    assert body["resolution_note"] == "已按反馈修改"
    assert body["question_version"] == 2
    assert body["question_status"] == "active"
    assert body["question_visibility"] == "public"
    assert body["pending_count"] == 0

    async with harness.sessions() as session:
        question = await session.get(QuestionRecord, question_id)
        assert question is not None
        assert question.stem == patch["stem"]
        assert question.answer["correct_keys"] == ["B"]
        assert question.analysis == patch["analysis"]
        assert question.difficulty == "intermediate"
        assert question.bloom_level == "apply"
        assert question.self_assessed_difficulty == "intermediate"
        assert question.version == 2
        assert question.status == "active"
        assert question.visibility == "public"
        assert question.embedding is None
        assert question.embedding_model is None
        assert question.embedding_dimension is None
        assert question.normalized_stem_hash == hashlib.sha256(
            normalize_question_stem(str(patch["stem"])).encode("utf-8")
        ).hexdigest()
        actions = set(
            await session.scalars(
                select(AuditLogRecord.action).where(
                    AuditLogRecord.action.in_(
                        ["feedback.adopt_question", "question.feedback_edit"]
                    )
                )
            )
        )
        assert actions == {"feedback.adopt_question", "question.feedback_edit"}
        question_audit = await session.scalar(
            select(AuditLogRecord).where(
                AuditLogRecord.action == "question.feedback_edit",
                AuditLogRecord.target_id == question_id,
            )
        )
        assert question_audit is not None
        assert question_audit.after is not None
        assert question_audit.after["feedback_id"] == str(feedback_id)

    listed = await _admin_list(
        harness.client, harness.admin_auth, question_id
    )
    item = listed.json()["items"][0]
    assert item["status"] == "adopted"
    assert item["resolution_label"] == "已修改题目"
    assert item["resolved_by_login"] == "feedback-admin@example.com"
    assert listed.json()["summary"]["adopted"] == 1

    # 学生端出现未读处理结果
    mine = await _my_list(harness.client, harness.student_auth["s1"])
    assert mine.json()["unread_count"] == 1


@pytest.mark.asyncio
async def test_admin_adopt_knowledge_updates_links_and_validation(
    feedback_api: FeedbackHarness,
) -> None:
    harness = feedback_api
    scope = harness.scope
    question_id = scope.questions["active"]
    kps = scope.kps
    created = await _submit(
        harness.client,
        harness.student_auth["s1"],
        question_id=question_id,
        exercise_id=scope.exercises["ongoing_one"],
        feedback_type="wrong_knowledge_point",
        description="主考点应为循环嵌套",
    )
    feedback_id = UUID(created.json()["id"])

    missing_kp = uuid4()
    invalid_patches = [
        (
            {
                "primary_knowledge_point_id": str(kps["alt"]),
                "knowledge_point_ids": [],
            },
            "至少选择一个考点",
        ),
        (
            {
                "primary_knowledge_point_id": str(kps["primary"]),
                "knowledge_point_ids": [str(kps["alt"])],
            },
            "主考点必须包含",
        ),
        (
            {
                "primary_knowledge_point_id": str(kps["primary"]),
                "knowledge_point_ids": [str(kps["primary"]), str(kps["primary"])],
            },
            "不能重复",
        ),
        (
            {
                "primary_knowledge_point_id": str(missing_kp),
                "knowledge_point_ids": [str(missing_kp)],
            },
            "所选考点不存在",
        ),
        (
            {
                "primary_knowledge_point_id": str(scope.kp_other),
                "knowledge_point_ids": [str(scope.kp_other)],
            },
            "不属于当前课程",
        ),
        (
            {
                "primary_knowledge_point_id": str(kps["inactive"]),
                "knowledge_point_ids": [str(kps["inactive"])],
            },
            "已停用",
        ),
        (
            {
                "primary_knowledge_point_id": str(kps["apply_only"]),
                "knowledge_point_ids": [str(kps["apply_only"])],
            },
            "不支持题目当前认知层次",
        ),
    ]
    for knowledge_patch, expected in invalid_patches:
        response = await _resolve(
            harness.client,
            harness.admin_auth,
            feedback_id,
            {
                "action": "adopt_knowledge",
                "version": 1,
                "knowledge_patch": knowledge_patch,
            },
        )
        assert response.status_code == 422, (knowledge_patch, response.text)
        assert response.json()["code"] == "FEEDBACK_KNOWLEDGE_INVALID"
        assert expected in response.json()["message"]

    missing_patch = await _resolve(
        harness.client,
        harness.admin_auth,
        feedback_id,
        {"action": "adopt_knowledge", "version": 1},
    )
    assert missing_patch.status_code == 422
    assert missing_patch.json()["code"] == "VALIDATION_ERROR"

    conflict = await _resolve(
        harness.client,
        harness.admin_auth,
        feedback_id,
        {
            "action": "adopt_knowledge",
            "version": 5,
            "knowledge_patch": {
                "primary_knowledge_point_id": str(kps["alt"]),
                "knowledge_point_ids": [str(kps["alt"])],
            },
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "REVIEW_CONFLICT"

    too_many = [
        str(uuid4()) for _ in range(5)
    ] + [str(uuid4())]
    too_many_response = await _resolve(
        harness.client,
        harness.admin_auth,
        feedback_id,
        {
            "action": "adopt_knowledge",
            "version": 1,
            "knowledge_patch": {
                "primary_knowledge_point_id": too_many[0],
                "knowledge_point_ids": too_many,
            },
        },
    )
    assert too_many_response.status_code == 422
    assert "不能超过 5 个" in too_many_response.json()["message"]

    valid = {
        "primary_knowledge_point_id": str(kps["alt"]),
        "knowledge_point_ids": [
            str(kps["alt"]),
            str(kps["linked"]),
            str(kps["primary"]),
        ],
    }
    resolved = await _resolve(
        harness.client,
        harness.admin_auth,
        feedback_id,
        {
            "action": "adopt_knowledge",
            "version": 1,
            "knowledge_patch": valid,
            "note": "已修正考点归属",
        },
    )
    assert resolved.status_code == 200, resolved.text
    body = resolved.json()
    assert body["status"] == "adopted"
    assert body["resolution_kind"] == "knowledge_edit"
    assert body["resolution_label"] == "已调整考点"
    assert body["question_version"] == 2
    assert body["question_status"] == "active"
    assert body["pending_count"] == 0

    async with harness.sessions() as session:
        question = await session.get(QuestionRecord, question_id)
        assert question is not None
        assert question.version == 2
        assert question.status == "active"
        relations = list(
            await session.scalars(
                select(QuestionKnowledgePointRecord)
                .where(QuestionKnowledgePointRecord.question_id == question_id)
                .order_by(QuestionKnowledgePointRecord.knowledge_point_id)
            )
        )
        assert {row.knowledge_point_id for row in relations} == {
            kps["alt"],
            kps["linked"],
            kps["primary"],
        }
        assert [
            row.knowledge_point_id for row in relations if row.is_primary
        ] == [kps["alt"]]
        assert all(row.subject_id == scope.subject for row in relations)
        item = await session.scalar(
            select(ExerciseItemRecord).where(
                ExerciseItemRecord.exercise_id == scope.exercises["ongoing_one"],
                ExerciseItemRecord.question_id == question_id,
            )
        )
        assert item is not None
        assert item.snapshot == {
            "type": "single_choice",
            "stem": "快照 active",
        }
        audit = await session.scalar(
            select(AuditLogRecord).where(
                AuditLogRecord.action == "question.knowledge_edit",
                AuditLogRecord.target_id == question_id,
            )
        )
        assert audit is not None
        assert audit.before is not None and audit.after is not None
        assert audit.before["knowledge_points"][0]["id"] == str(kps["primary"])
        assert audit.after["knowledge_points"][0]["id"] == str(kps["alt"])
        adopted_audit = await session.scalar(
            select(AuditLogRecord).where(
                AuditLogRecord.action == "feedback.adopt_knowledge",
                AuditLogRecord.target_id == feedback_id,
            )
        )
        assert adopted_audit is not None


@pytest.mark.asyncio
async def test_revision_queue_pending_feedback_and_review_lifecycle(
    feedback_api: FeedbackHarness,
) -> None:
    harness = feedback_api
    scope = harness.scope
    active = scope.questions["active"]
    private = scope.questions["private"]
    suspended_one = scope.questions["suspended_one"]
    suspended_two = scope.questions["suspended_two"]

    initial = await _revision_queue(harness.client, harness.admin_auth)
    initial_body = initial.json()
    initial_ids = {item["id"] for item in initial_body["items"]}
    assert initial_ids == {str(suspended_one), str(suspended_two)}
    assert all(item["feedback_count"] == 0 for item in initial_body["items"])
    assert initial_body["counts"]["revision"] == 2

    feedback = await _submit(
        harness.client,
        harness.student_auth["s1"],
        question_id=active,
        exercise_id=scope.exercises["ongoing_one"],
    )
    assert feedback.status_code == 201
    feedback_id = UUID(feedback.json()["id"])
    with_feedback = await _revision_queue(harness.client, harness.admin_auth)
    items = {item["id"]: item for item in with_feedback.json()["items"]}
    assert set(items) == {
        str(active),
        str(suspended_one),
        str(suspended_two),
    }
    assert items[str(active)]["feedback_count"] == 1
    assert items[str(active)]["status"] == "active"
    assert with_feedback.json()["counts"]["revision"] == 3

    rejected = await _resolve(
        harness.client,
        harness.admin_auth,
        feedback_id,
        {"action": "reject"},
    )
    assert rejected.status_code == 200
    after_reject = await _revision_queue(harness.client, harness.admin_auth)
    assert {item["id"] for item in after_reject.json()["items"]} == {
        str(suspended_one),
        str(suspended_two),
    }
    assert after_reject.json()["counts"]["revision"] == 2

    # suspended 题有 pending 反馈仍计一道，不重复计数
    on_suspended = await _submit(
        harness.client,
        harness.student_auth["s1"],
        question_id=suspended_one,
        exercise_id=scope.exercises["ongoing_one"],
        feedback_type="out_of_scope",
    )
    assert on_suspended.status_code == 201
    suspended_view = await _revision_queue(
        harness.client, harness.admin_auth
    )
    suspended_items = {
        item["id"]: item for item in suspended_view.json()["items"]
    }
    assert suspended_items[str(suspended_one)]["feedback_count"] == 1
    assert suspended_view.json()["counts"]["revision"] == 2

    # 待公共化队列只按状态口径，不含 active；私有 auto_passed 仍在
    pending = await _revision_queue(
        harness.client, harness.admin_auth, queue="pending"
    )
    pending_ids = {item["id"] for item in pending.json()["items"]}
    assert pending_ids == {str(private)}
    assert str(active) not in pending_ids

    # 审核恢复：待处理反馈记为不采纳并通知
    restore = await harness.client.post(
        f"/api/v1/admin/review/{suspended_one}/resolve",
        headers=harness.admin_auth,
        json={"version": 1, "action": "restore", "reason": "复核无误"},
    )
    assert restore.status_code == 200, restore.text
    assert restore.json()["status"] == "active"
    assert restore.json()["visibility"] == "public"
    async with harness.sessions() as session:
        feedback_row = await session.get(
            QuestionFeedbackRecord, UUID(on_suspended.json()["id"])
        )
        assert feedback_row is not None
        assert feedback_row.status == "rejected"
        assert feedback_row.resolution_kind is None
        assert feedback_row.resolution_note == "管理员恢复题目"
        assert feedback_row.resolved_by == scope.users["admin"]
        assert feedback_row.resolved_at is not None
        audit = await session.scalar(
            select(AuditLogRecord).where(
                AuditLogRecord.action == "feedback.rejected_by_restore",
                AuditLogRecord.target_id == feedback_row.id,
            )
        )
        assert audit is not None
        assert audit.actor_id == scope.users["admin"]
    mine = await _my_list(harness.client, harness.student_auth["s1"])
    restored_item = next(
        item
        for item in mine.json()["items"]
        if item["id"] == on_suspended.json()["id"]
    )
    assert restored_item["resolution_label"] is None
    assert restored_item["resolution_note"] == "管理员恢复题目"
    assert restored_item["unread"] is True

    # 审核废弃：待处理反馈记为已采纳（已废弃题目）并通知
    on_suspended_two = await _submit(
        harness.client,
        harness.student_auth["s2"],
        question_id=suspended_two,
        exercise_id=scope.exercises["ongoing_two"],
        feedback_type="wrong_answer",
    )
    assert on_suspended_two.status_code == 201
    discard = await harness.client.post(
        f"/api/v1/admin/review/{suspended_two}/resolve",
        headers=harness.admin_auth,
        json={"version": 1, "action": "discard", "reason": "确有问题"},
    )
    assert discard.status_code == 200, discard.text
    assert discard.json()["status"] == "discarded"
    async with harness.sessions() as session:
        feedback_row = await session.get(
            QuestionFeedbackRecord, UUID(on_suspended_two.json()["id"])
        )
        assert feedback_row is not None
        assert feedback_row.status == "adopted"
        assert feedback_row.resolution_kind == "question_discarded"
        assert feedback_row.resolution_note == "管理员废弃题目"
        audit = await session.scalar(
            select(AuditLogRecord).where(
                AuditLogRecord.action == "feedback.question_discarded",
                AuditLogRecord.target_id == feedback_row.id,
            )
        )
        assert audit is not None
        assert audit.actor_id == scope.users["admin"]
    mine_s2 = await _my_list(harness.client, harness.student_auth["s2"])
    discarded_item = mine_s2.json()["items"][0]
    assert discarded_item["resolution_label"] == "已废弃题目"
    assert discarded_item["unread"] is True
    after_discard = await _revision_queue(
        harness.client, harness.admin_auth
    )
    assert after_discard.json()["items"] == []
    assert after_discard.json()["counts"]["revision"] == 0


@pytest.mark.asyncio
async def test_concurrent_duplicate_feedback_single_record(
    feedback_api: FeedbackHarness,
) -> None:
    harness = feedback_api
    scope = harness.scope
    headers = harness.student_auth["s1"]
    payload = {
        "exercise_id": str(scope.exercises["ongoing_one"]),
        "feedback_type": "wrong_answer",
    }
    first, second = await asyncio.gather(
        harness.client.post(
            f"/api/v1/questions/{scope.questions['active']}/feedback",
            headers=headers,
            json=payload,
        ),
        harness.client.post(
            f"/api/v1/questions/{scope.questions['active']}/feedback",
            headers=headers,
            json=payload,
        ),
    )
    assert sorted([first.status_code, second.status_code]) == [200, 201]
    assert first.json()["id"] == second.json()["id"]
    assert (
        await _count_rows(
            harness,
            QuestionFeedbackRecord,
            QuestionFeedbackRecord.question_id == scope.questions["active"],
            QuestionFeedbackRecord.feedback_type == "wrong_answer",
        )
        == 1
    )
    async with harness.sessions() as session:
        question = await session.get(
            QuestionRecord, scope.questions["active"]
        )
        assert question is not None and question.status == "active"


@pytest.mark.asyncio
async def test_auto_suspend_cancels_pending_review_plans(
    feedback_api: FeedbackHarness,
) -> None:
    harness = feedback_api
    scope = harness.scope
    question_id = scope.questions["active"]
    now = datetime.now(UTC)
    async with harness.sessions() as session:
        item_id = await session.scalar(
            select(ExerciseItemRecord.id).where(
                ExerciseItemRecord.exercise_id == scope.exercises["ongoing_one"],
                ExerciseItemRecord.question_id == question_id,
            )
        )
        assert item_id is not None
        answer_id = uuid4()
        wrong_id = uuid4()
        plan_id = uuid4()
        session.add(
            AnswerRecord(
                id=answer_id,
                user_id=scope.users["s1"],
                question_id=question_id,
                exercise_item_id=item_id,
                answer={"keys": ["B"]},
                is_correct=False,
                score=Decimal("0"),
                error_cause="concept",
                difficulty="basic",
                bloom_level="understand",
                attribution=None,
                is_review=False,
                duration_ms=None,
                created_at=now,
            )
        )
        await session.flush()
        session.add(
            WrongQuestionRecord(
                id=wrong_id,
                user_id=scope.users["s1"],
                question_id=question_id,
                last_exercise_item_id=item_id,
                last_answer_record_id=answer_id,
                wrong_count=1,
                error_cause=None,
                interval_round=0,
                consecutive_correct=0,
                status="active",
                is_favorite=False,
                last_wrong_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            ReviewPlanRecord(
                id=plan_id,
                user_id=scope.users["s1"],
                wrong_question_id=wrong_id,
                round=1,
                due_date=date.today(),
                status="pending",
                completed_at=None,
                answer_record_id=None,
            )
        )
        await session.commit()

    for key, exercise_key in (
        ("s1", "ongoing_one"),
        ("s2", "ongoing_two"),
        ("s3", "ongoing_three"),
    ):
        response = await _submit(
            harness.client,
            harness.student_auth[key],
            question_id=question_id,
            exercise_id=scope.exercises[exercise_key],
        )
        assert response.status_code == 201, response.text

    async with harness.sessions() as session:
        plan = await session.get(ReviewPlanRecord, plan_id)
        assert plan is not None
        assert plan.status == "cancelled"
        wrong = await session.get(WrongQuestionRecord, wrong_id)
        assert wrong is not None
        assert wrong.status == "active"


@pytest.mark.asyncio
async def test_concurrent_threshold_feedback_suspends_once(
    feedback_api: FeedbackHarness,
) -> None:
    harness = feedback_api
    scope = harness.scope
    question_id = scope.questions["active"]
    for key, exercise_key in (("s1", "ongoing_one"), ("s2", "ongoing_two")):
        response = await _submit(
            harness.client,
            harness.student_auth[key],
            question_id=question_id,
            exercise_id=scope.exercises[exercise_key],
        )
        assert response.status_code == 201

    first, second = await asyncio.gather(
        _submit(
            harness.client,
            harness.student_auth["s3"],
            question_id=question_id,
            exercise_id=scope.exercises["ongoing_three"],
        ),
        _submit(
            harness.client,
            harness.student_auth["s4"],
            question_id=question_id,
            exercise_id=scope.exercises["ongoing_four"],
        ),
    )
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    flags = sorted(
        [first.json()["auto_suspended"], second.json()["auto_suspended"]]
    )
    assert flags == [False, True]
    async with harness.sessions() as session:
        question = await session.get(QuestionRecord, question_id)
        assert question is not None
        assert question.status == "suspended"
        assert question.version == 2
        audits = list(
            await session.scalars(
                select(AuditLogRecord).where(
                    AuditLogRecord.action == "question.feedback_suspend",
                    AuditLogRecord.target_id == question_id,
                )
            )
        )
        assert len(audits) == 1


@pytest.mark.asyncio
async def test_concurrent_resolve_same_feedback_only_one_wins(
    feedback_api: FeedbackHarness,
) -> None:
    harness = feedback_api
    scope = harness.scope
    question_id = scope.questions["active"]
    created = await _submit(
        harness.client,
        harness.student_auth["s1"],
        question_id=question_id,
        exercise_id=scope.exercises["ongoing_one"],
    )
    feedback_id = UUID(created.json()["id"])

    first, second = await asyncio.gather(
        _resolve(
            harness.client,
            harness.admin_auth,
            feedback_id,
            {"action": "reject", "note": "并发一"},
        ),
        _resolve(
            harness.client,
            harness.admin_auth,
            feedback_id,
            {"action": "reject", "note": "并发二"},
        ),
    )
    assert sorted([first.status_code, second.status_code]) == [200, 409]
    loser = first if first.status_code == 409 else second
    assert loser.json()["code"] == "FEEDBACK_ALREADY_RESOLVED"
    async with harness.sessions() as session:
        feedback = await session.get(QuestionFeedbackRecord, feedback_id)
        assert feedback is not None
        assert feedback.status == "rejected"
        audits = list(
            await session.scalars(
                select(AuditLogRecord).where(
                    AuditLogRecord.action == "feedback.reject",
                    AuditLogRecord.target_id == feedback_id,
                )
            )
        )
        assert len(audits) == 1


@pytest.mark.asyncio
async def test_adopt_on_suspended_keeps_status_and_requires_restore(
    feedback_api: FeedbackHarness,
) -> None:
    harness = feedback_api
    scope = harness.scope
    question_id = scope.questions["suspended_one"]
    created = await _submit(
        harness.client,
        harness.student_auth["s1"],
        question_id=question_id,
        exercise_id=scope.exercises["ongoing_one"],
        feedback_type="wrong_knowledge_point",
        description="考点归属有误",
    )
    assert created.status_code == 201, created.text
    resolved = await _resolve(
        harness.client,
        harness.admin_auth,
        UUID(created.json()["id"]),
        {
            "action": "adopt_knowledge",
            "version": 1,
            "knowledge_patch": {
                "primary_knowledge_point_id": str(scope.kps["alt"]),
                "knowledge_point_ids": [str(scope.kps["alt"])],
            },
            "note": "已调整",
        },
    )
    assert resolved.status_code == 200, resolved.text
    body = resolved.json()
    assert body["question_status"] == "suspended"
    assert body["question_visibility"] == "private"
    assert body["question_version"] == 2
    assert body["pending_count"] == 0

    revision = await _revision_queue(harness.client, harness.admin_auth)
    items = {item["id"]: item for item in revision.json()["items"]}
    assert items[str(question_id)]["status"] == "suspended"
    assert items[str(question_id)]["feedback_count"] == 0
    assert items[str(question_id)]["version"] == 2

    restore = await harness.client.post(
        f"/api/v1/admin/review/{question_id}/resolve",
        headers=harness.admin_auth,
        json={"version": 2, "action": "restore", "reason": "已修复"},
    )
    assert restore.status_code == 200, restore.text
    assert restore.json()["status"] == "active"
    assert restore.json()["visibility"] == "public"
