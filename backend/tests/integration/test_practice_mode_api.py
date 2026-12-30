"""练习模式单题判定与整卷提交适配 HTTP 集成测试。"""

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
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.security import PasswordHasher
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.db import UserRecord
from app.infrastructure.generation_models import GenerationTaskRecord
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.mastery_models import MasteryHistoryRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.wrong_review_models import WrongQuestionRecord
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "practice integration password"
JWT_SECRET = "practice-integration-jwt-secret-32b"
ANALYSIS = "单题判定解析标记PRACTICEEXP"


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


def _options() -> list[dict[str, str]]:
    return [
        {"key": "A", "text": "选项 A"},
        {"key": "B", "text": "选项 B"},
        {"key": "C", "text": "选项 C"},
        {"key": "D", "text": "选项 D"},
    ]


@dataclass(frozen=True)
class PracticeScope:
    student: UUID
    other: UUID
    subject: UUID
    kp: UUID
    questions: dict[str, UUID]
    ongoing: UUID
    items: dict[str, UUID]
    exam: UUID
    exam_item: UUID
    supplement: UUID
    supplement_item: UUID
    abandonable: UUID
    abandonable_item: UUID
    foreign: UUID
    foreign_item: UUID


@dataclass(frozen=True)
class PracticeHarness:
    client: httpx.AsyncClient
    app: object
    scope: PracticeScope
    auth: dict[str, str]
    other_auth: dict[str, str]

    @property
    def sessions(self):
        return self.app.state.session_factory


async def _sign_in(client: httpx.AsyncClient, login: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _snapshot(question_type: str, stem: str) -> dict[str, object]:
    base: dict[str, object] = {
        "type": question_type,
        "stem": stem,
        "options": _options() if question_type in {"single_choice", "multiple_choice"} else [],
        "difficulty": "basic",
        "bloom_level": "understand",
        "knowledge_point_codes": ["loops.for"],
        "primary_knowledge_point_code": "loops.for",
        "error_cause_hint": "概念理解",
        "self_assessed_difficulty": "basic",
        "analysis": f"{ANALYSIS} {stem}",
    }
    if question_type == "single_choice":
        base["answer"] = {"correct_keys": ["A"]}
    elif question_type == "judge":
        base["answer"] = {"judge_value": True}
        base["options"] = [
            {"key": "正确", "text": "判断为正确"},
            {"key": "错误", "text": "判断为错误"},
        ]
    elif question_type == "short_answer":
        base["answer"] = {
            "reference_points": ["break 结束循环"],
            "reference_answer": "break 用于结束整个循环",
        }
    return base


@pytest.fixture
async def practice_api(
    empty_test_database: None,
    test_database_url: str,
    tmp_path: Path,
) -> AsyncIterator[PracticeHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={
            "database_url": test_database_url,
            "storage_root": tmp_path / "storage",
            "llm_provider": "deterministic_fake",
            "embedding_provider": "deterministic_fake",
            "model_settings_encryption_key": None,
            "jwt_secret": JWT_SECRET,
        }
    )
    app = create_app(settings)
    student, other = uuid4(), uuid4()
    subject, chapter, kp = uuid4(), uuid4(), uuid4()
    questions = {
        "choice_ok": uuid4(),
        "choice_wrong": uuid4(),
        "judge": uuid4(),
        "short": uuid4(),
        "exam": uuid4(),
        "supplement": uuid4(),
        "abandonable": uuid4(),
        "foreign": uuid4(),
    }
    ongoing, exam, supplement, abandonable, foreign = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    items = {
        "choice_ok": uuid4(),
        "choice_wrong": uuid4(),
        "judge": uuid4(),
        "short": uuid4(),
    }
    exam_item, supplement_item, abandonable_item, foreign_item = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    now = datetime.now(UTC)
    password_hash = PasswordHasher().hash(PASSWORD)
    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=student,
                    login="practice-student@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                UserRecord(
                    id=other,
                    login="practice-other@example.com",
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
        types = {
            "choice_ok": ("single_choice", "单选题一"),
            "choice_wrong": ("single_choice", "单选题二"),
            "judge": ("judge", "判断题"),
            "short": ("short_answer", "简答题"),
            "exam": ("single_choice", "考试模式题"),
            "supplement": ("single_choice", "补题中题目"),
            "abandonable": ("single_choice", "可放弃题目"),
            "foreign": ("single_choice", "他人题目"),
        }
        for key, question_id in questions.items():
            question_type, stem = types[key]
            snapshot = _snapshot(question_type, stem)
            session.add(
                QuestionRecord(
                    id=question_id,
                    subject_id=subject,
                    type=question_type,
                    stem=stem,
                    normalized_stem_hash=hashlib.sha256(stem.encode("utf-8")).hexdigest(),
                    options=snapshot.get("options", []),
                    answer=snapshot.get("answer", {}),
                    analysis=snapshot["analysis"],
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
        for exercise_id, owner, mode, status in (
            (ongoing, student, "practice", "ongoing"),
            (exam, student, "exam", "ongoing"),
            (supplement, student, "practice", "ongoing"),
            (abandonable, student, "practice", "ongoing"),
            (foreign, other, "practice", "ongoing"),
        ):
            session.add(
                ExerciseRecord(
                    id=exercise_id,
                    user_id=owner,
                    subject_id=subject,
                    source="generation",
                    params_snapshot={},
                    status=status,
                    mode=mode,
                    total_count=4 if exercise_id == ongoing else 1,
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
        item_rows = [
            (ongoing, items["choice_ok"], questions["choice_ok"], 1),
            (ongoing, items["choice_wrong"], questions["choice_wrong"], 2),
            (ongoing, items["judge"], questions["judge"], 3),
            (ongoing, items["short"], questions["short"], 4),
            (exam, exam_item, questions["exam"], 1),
            (supplement, supplement_item, questions["supplement"], 1),
            (abandonable, abandonable_item, questions["abandonable"], 1),
            (foreign, foreign_item, questions["foreign"], 1),
        ]
        for exercise_id, item_id, question_id, seq in item_rows:
            question_type = next(key for key, value in questions.items() if value == question_id)
            session.add(
                ExerciseItemRecord(
                    id=item_id,
                    exercise_id=exercise_id,
                    question_id=question_id,
                    snapshot=_snapshot(types[question_type][0], types[question_type][1]),
                    seq=seq,
                    answer=None,
                    is_correct=None,
                    error_cause=None,
                    duration_ms=None,
                )
            )
        session.add(
            GenerationTaskRecord(
                id=uuid4(),
                user_id=student,
                task_type="generate",
                task_group="generation",
                status="pending",
                params={"supplement_exercise_id": str(supplement)},
                progress={},
                result=None,
                error_code=None,
                error_message=None,
                idempotency_key="supplement-task-key-0001",
                model="deepseek-flash",
                tokens_in=0,
                tokens_out=0,
                cached_tokens_in=0,
                cost_yuan=Decimal("0"),
                attempts=0,
                worker_id=None,
                heartbeat_at=None,
                timeout_at=None,
                created_at=now,
                started_at=None,
                finished_at=None,
            )
        )
        await session.commit()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        auth = await _sign_in(client, "practice-student@example.com")
        other_auth = await _sign_in(client, "practice-other@example.com")
        yield PracticeHarness(
            client=client,
            app=app,
            scope=PracticeScope(
                student=student,
                other=other,
                subject=subject,
                kp=kp,
                questions=questions,
                ongoing=ongoing,
                items=items,
                exam=exam,
                exam_item=exam_item,
                supplement=supplement,
                supplement_item=supplement_item,
                abandonable=abandonable,
                abandonable_item=abandonable_item,
                foreign=foreign,
                foreign_item=foreign_item,
            ),
            auth=auth,
            other_auth=other_auth,
        )
    await app.state.engine.dispose()


async def _check(
    harness: PracticeHarness,
    *,
    exercise_id: UUID,
    item_id: UUID,
    answer: dict[str, object],
    headers: dict[str, str] | None = None,
    duration_ms: int | None = 1000,
) -> httpx.Response:
    return await harness.client.post(
        f"/api/v1/exercises/{exercise_id}/items/{item_id}/check",
        headers=harness.auth if headers is None else headers,
        json={"answer": answer, "duration_ms": duration_ms},
    )


@pytest.mark.asyncio
async def test_check_validation_and_scope(practice_api: PracticeHarness) -> None:
    harness = practice_api
    scope = harness.scope

    unauth = await harness.client.post(
        f"/api/v1/exercises/{scope.ongoing}/items/{scope.items['choice_ok']}/check",
        json={"answer": {"keys": ["A"]}},
    )
    assert unauth.status_code == 401

    foreign = await _check(
        harness,
        exercise_id=scope.ongoing,
        item_id=scope.items["choice_ok"],
        answer={"keys": ["A"]},
        headers=harness.other_auth,
    )
    assert foreign.status_code == 404
    assert foreign.json()["code"] == "EXERCISE_NOT_FOUND"

    other_item = await _check(
        harness,
        exercise_id=scope.ongoing,
        item_id=scope.foreign_item,
        answer={"keys": ["A"]},
    )
    assert other_item.status_code == 422
    assert other_item.json()["code"] == "EXERCISE_INVALID_ANSWER"
    assert "不属于当前练习" in other_item.json()["message"]

    exam = await _check(
        harness,
        exercise_id=scope.exam,
        item_id=scope.exam_item,
        answer={"keys": ["A"]},
    )
    assert exam.status_code == 409
    assert exam.json()["code"] == "EXERCISE_STATE_INVALID"
    assert exam.json()["message"] == "考试模式不支持单题判定"

    subjective = await _check(
        harness,
        exercise_id=scope.ongoing,
        item_id=scope.items["short"],
        answer={"text": "break 结束循环"},
    )
    assert subjective.status_code == 422
    assert subjective.json()["code"] == "EXERCISE_CHECK_UNSUPPORTED"
    assert "主观题不支持单题判定" in subjective.json()["message"]

    empty = await _check(
        harness,
        exercise_id=scope.ongoing,
        item_id=scope.items["choice_ok"],
        answer={"keys": [], "judge_value": None, "blanks": [], "text": None},
    )
    assert empty.status_code == 422
    assert empty.json()["code"] == "EXERCISE_INVALID_ANSWER"
    assert empty.json()["message"] == "请先作答再提交本题"

    supplement = await _check(
        harness,
        exercise_id=scope.supplement,
        item_id=scope.supplement_item,
        answer={"keys": ["A"]},
    )
    assert supplement.status_code == 409
    assert "补题任务进行中" in supplement.json()["message"]

    # 活动补题期间仍允许切换模式。
    mode_switch = await harness.client.put(
        f"/api/v1/exercises/{scope.supplement}/mode",
        headers=harness.auth,
        json={"mode": "exam"},
    )
    assert mode_switch.status_code == 200


@pytest.mark.asyncio
async def test_check_correct_wrong_idempotent_and_submit(practice_api: PracticeHarness) -> None:
    harness = practice_api
    scope = harness.scope

    correct = await _check(
        harness,
        exercise_id=scope.ongoing,
        item_id=scope.items["choice_ok"],
        answer={"keys": ["A"]},
        duration_ms=2500,
    )
    assert correct.status_code == 200, correct.text
    body = correct.json()
    assert body["item_id"] == str(scope.items["choice_ok"])
    assert body["is_correct"] is True
    assert body["score"] == 1.0
    assert body["submitted_answer"]["keys"] == ["A"]
    assert body["correct_answer"] == {"correct_keys": ["A"]}
    assert body["analysis"] == f"{ANALYSIS} 单选题一"
    assert body["error_cause_hint"] == "概念理解"
    assert body["duration_ms"] == 2500
    assert body["attribution"] is not None

    wrong = await _check(
        harness,
        exercise_id=scope.ongoing,
        item_id=scope.items["choice_wrong"],
        answer={"keys": ["B"]},
    )
    assert wrong.status_code == 200, wrong.text
    wrong_body = wrong.json()
    assert wrong_body["is_correct"] is False
    assert wrong_body["submitted_answer"]["keys"] == ["B"]

    # 幂等：重复判定同一题返回首次判定结果，不新增记录。
    repeat = await _check(
        harness,
        exercise_id=scope.ongoing,
        item_id=scope.items["choice_wrong"],
        answer={"keys": ["A"]},
    )
    assert repeat.status_code == 200
    assert repeat.json()["is_correct"] is False
    assert repeat.json()["submitted_answer"]["keys"] == ["B"]

    async with harness.sessions() as session:
        records = list(
            await session.scalars(
                select(AnswerRecord).where(
                    AnswerRecord.exercise_item_id.in_(scope.items.values())
                )
            )
        )
        assert len(records) == 2
        wrong_count = int(
            await session.scalar(
                select(func.count())
                .select_from(WrongQuestionRecord)
                .where(
                    WrongQuestionRecord.user_id == scope.student,
                    WrongQuestionRecord.status == "active",
                )
            )
            or 0
        )
        assert wrong_count == 1
        wrong_question_id = await session.scalar(
            select(WrongQuestionRecord.question_id).where(
                WrongQuestionRecord.user_id == scope.student
            )
        )
        assert wrong_question_id == scope.questions["choice_wrong"]
        mastery_rows = int(
            await session.scalar(
                select(func.count())
                .select_from(MasteryHistoryRecord)
                .where(MasteryHistoryRecord.knowledge_point_id == scope.kp)
            )
            or 0
        )
        assert mastery_rows == 2

    # 刷新详情可恢复已判定结果与记录答案。
    detail = await harness.client.get(
        f"/api/v1/exercises/{scope.ongoing}", headers=harness.auth
    )
    assert detail.status_code == 200
    items = {item["id"]: item for item in detail.json()["items"]}
    checked = items[str(scope.items["choice_wrong"])]
    assert checked["check_result"]["is_correct"] is False
    assert checked["check_result"]["submitted_answer"]["keys"] == ["B"]
    assert checked["check_result"]["analysis"] == f"{ANALYSIS} 单选题二"
    assert checked["draft_answer"]["keys"] == ["B"]
    assert checked["is_correct"] is False
    assert items[str(scope.items["judge"])]["check_result"] is None

    # 放弃被拒。
    blocked_abandon = await harness.client.post(
        f"/api/v1/exercises/{scope.ongoing}/abandon", headers=harness.auth
    )
    assert blocked_abandon.status_code == 409
    assert blocked_abandon.json()["message"] == "已有单题判定记录，不能放弃练习"

    # 整卷提交：已判定题忽略载荷答案，不重复计分。
    submit = await harness.client.post(
        f"/api/v1/exercises/{scope.ongoing}/submit",
        headers={**harness.auth, "Idempotency-Key": "practice-submit-key-00001"},
        json={
            "answers": [
                {
                    "item_id": str(scope.items["choice_ok"]),
                    "answer": {"keys": ["B"]},
                    "duration_ms": 10,
                },
                {
                    "item_id": str(scope.items["choice_wrong"]),
                    "answer": {"keys": ["A"]},
                    "duration_ms": 10,
                },
                {
                    "item_id": str(scope.items["judge"]),
                    "answer": {"judge_value": True},
                    "duration_ms": 500,
                },
                {
                    "item_id": str(scope.items["short"]),
                    "answer": {"text": "break 结束整个循环"},
                    "duration_ms": 800,
                },
            ]
        },
    )
    assert submit.status_code == 200, submit.text
    result = submit.json()
    assert result["correct_count"] == 2
    assert result["total"] == 4
    by_id = {item["item_id"]: item for item in result["items"]}
    assert by_id[str(scope.items["choice_ok"])]["is_correct"] is True
    assert by_id[str(scope.items["choice_ok"])]["submitted_answer"]["keys"] == ["A"]
    assert by_id[str(scope.items["choice_wrong"])]["is_correct"] is False
    assert by_id[str(scope.items["choice_wrong"])]["submitted_answer"]["keys"] == ["B"]
    assert by_id[str(scope.items["judge"])]["is_correct"] is True
    assert by_id[str(scope.items["short"])]["type"] == "short_answer"

    async with harness.sessions() as session:
        total_records = int(
            await session.scalar(
                select(func.count())
                .select_from(AnswerRecord)
                .where(AnswerRecord.exercise_item_id.in_(scope.items.values()))
            )
            or 0
        )
        assert total_records == 4
        exercise = await session.get(ExerciseRecord, scope.ongoing)
        assert exercise is not None
        assert exercise.status == "submitted"
        assert exercise.correct_count == 2

    after_submit = await harness.client.get(
        f"/api/v1/exercises/{scope.ongoing}", headers=harness.auth
    )
    for item in after_submit.json()["items"]:
        assert item["check_result"] is None

    post_check = await _check(
        harness,
        exercise_id=scope.ongoing,
        item_id=scope.items["judge"],
        answer={"judge_value": True},
    )
    assert post_check.status_code == 409
    assert post_check.json()["code"] == "EXERCISE_STATE_INVALID"


@pytest.mark.asyncio
async def test_abandon_allowed_without_check_and_mode_switch(practice_api: PracticeHarness) -> None:
    harness = practice_api
    scope = harness.scope

    # 切换到考试模式后拒绝单题判定，切回练习模式后可判定。
    switched = await harness.client.put(
        f"/api/v1/exercises/{scope.ongoing}/mode",
        headers=harness.auth,
        json={"mode": "exam"},
    )
    assert switched.status_code == 200
    rejected = await _check(
        harness,
        exercise_id=scope.ongoing,
        item_id=scope.items["choice_ok"],
        answer={"keys": ["A"]},
    )
    assert rejected.status_code == 409
    assert rejected.json()["message"] == "考试模式不支持单题判定"

    back = await harness.client.put(
        f"/api/v1/exercises/{scope.ongoing}/mode",
        headers=harness.auth,
        json={"mode": "practice"},
    )
    assert back.status_code == 200
    accepted = await _check(
        harness,
        exercise_id=scope.ongoing,
        item_id=scope.items["choice_ok"],
        answer={"keys": ["A"]},
    )
    assert accepted.status_code == 200
    assert accepted.json()["is_correct"] is True

    # 未判定过的练习可以正常放弃。
    abandoned = await harness.client.post(
        f"/api/v1/exercises/{scope.abandonable}/abandon", headers=harness.auth
    )
    assert abandoned.status_code == 200
    assert abandoned.json()["status"] == "abandoned"

    check_abandoned = await _check(
        harness,
        exercise_id=scope.abandonable,
        item_id=scope.abandonable_item,
        answer={"keys": ["A"]},
    )
    assert check_abandoned.status_code == 409


@pytest.mark.asyncio
async def test_wrong_list_exercise_id_and_tutor_mode_after_check(
    practice_api: PracticeHarness,
) -> None:
    harness = practice_api
    scope = harness.scope
    checked = await _check(
        harness,
        exercise_id=scope.ongoing,
        item_id=scope.items["choice_wrong"],
        answer={"keys": ["B"]},
    )
    assert checked.status_code == 200
    assert checked.json()["is_correct"] is False

    wrongs = await harness.client.get("/api/v1/wrong-questions", headers=harness.auth)
    assert wrongs.status_code == 200
    items = wrongs.json()["items"]
    assert len(items) == 1
    assert items[0]["exercise_id"] == str(scope.ongoing)
    assert items[0]["question_id"] == str(scope.questions["choice_wrong"])

    explained = await harness.client.get(
        f"/api/v1/exercises/{scope.ongoing}/tutor",
        headers=harness.auth,
        params={"question_id": str(scope.questions["choice_wrong"])},
    )
    assert explained.status_code == 200
    assert explained.json()["mode"] == "explain"

    hinted = await harness.client.get(
        f"/api/v1/exercises/{scope.ongoing}/tutor",
        headers=harness.auth,
        params={"question_id": str(scope.questions["choice_ok"])},
    )
    assert hinted.status_code == 200
    assert hinted.json()["mode"] == "hint"
