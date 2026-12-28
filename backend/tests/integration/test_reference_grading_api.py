"""简答题与代码编写题参考评分端到端集成测试。"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select

from app.application.knowledge_base_ports import EmbeddingPermanentError
from app.application.llm_ports import LlmMessage, LlmPermanentError, LlmResult
from app.application.reference_grade_ports import ReferenceGradeJob
from app.application.reference_grade_worker import process_reference_grades_once
from app.core.beijing_time import beijing_today
from app.core.config import Settings
from app.core.security import PasswordHasher
from app.domain.reference_grade import ReferenceGradeOutcome, ReferencePointHit
from app.infrastructure.attempt_models import AnswerRecord, ReferenceGradeRecord
from app.infrastructure.db import UserRecord
from app.infrastructure.deterministic_embeddings import DeterministicEmbeddingProvider
from app.infrastructure.deterministic_llm import DeterministicLlmProvider
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.mastery_models import MasteryHistoryRecord, MasteryRecord
from app.infrastructure.preset_models import (
    PresetPaperAttemptRecord,
    PresetPaperRecord,
)
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.reference_grade_store import SqlAlchemyReferenceGradeStore
from app.infrastructure.wrong_review_models import ReviewPlanRecord, WrongQuestionRecord
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "reference grading integration password"
SECRET = "reference-grading-secret-32-bytes"
LOGIN = "reference-student@example.com"

SHORT_POINTS = ["要点一", "要点二", "要点三"]
SHORT_ANSWER = "要点一明确了核心规则，并给出适用条件与步骤。"
CODING_POINTS = ["思路正确", "处理边界", "复杂度合理"]
CODING_ANSWER = "def solve(nums):\n    return sum(nums)"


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
class ReferenceScope:
    user_id: UUID
    subject_id: UUID
    point_id: UUID
    exercise_id: UUID
    questions: dict[str, UUID]
    items: dict[str, UUID]


@dataclass(frozen=True)
class ReferenceHarness:
    client: httpx.AsyncClient
    app: Any
    settings: Settings
    auth: dict[str, str]
    scope: ReferenceScope


def _item_snapshot(question_type: str, stem: str, answer: dict[str, object]) -> dict[str, object]:
    return {
        "type": question_type,
        "stem": stem,
        "options": [],
        "answer": answer,
        "analysis": "参考解析内容",
        "error_cause_hint": "概念理解",
        "difficulty": "basic",
        "bloom_level": "understand",
        "self_assessed_difficulty": "basic",
        "knowledge_point_codes": ["loops.break"],
        "primary_knowledge_point_code": "loops.break",
        "subject_code": "python",
        "quality_score": 4.5,
        "quality_detail": {"total": 4.5},
        "source_model": "deepseek-flash",
        "disclaimer": "AI 生成，仅供练习参考",
    }


async def seed_reference_exercise(
    app: Any,
    *,
    user_id: UUID,
    subject_id: UUID,
    point_id: UUID,
    exercise_id: UUID,
    with_blank_short: bool = True,
) -> tuple[dict[str, UUID], dict[str, UUID]]:
    now = datetime.now(UTC)
    definitions: list[tuple[str, str, dict[str, object], str]] = [
        (
            "single_choice",
            "单选题题干",
            {"correct_keys": ["A"]},
            "single",
        ),
        (
            "short_answer",
            "简答题题干：简述核心规则",
            {"reference_points": SHORT_POINTS, "reference_answer": SHORT_ANSWER},
            "short",
        ),
        (
            "coding",
            "代码编写题题干：编写函数返回列表元素之和",
            {"reference_points": CODING_POINTS, "reference_answer": CODING_ANSWER},
            "coding",
        ),
    ]
    if with_blank_short:
        definitions.append(
            (
                "short_answer",
                "简答题题干：另一道简答",
                {
                    "reference_points": ["空白要点一", "空白要点二", "空白要点三"],
                    "reference_answer": "空白题的完整参考答案",
                },
                "short_blank",
            )
        )
    question_ids: dict[str, UUID] = {}
    item_ids: dict[str, UUID] = {}
    async with app.state.session_factory() as session:
        session.add(
            ExerciseRecord(
                id=exercise_id,
                user_id=user_id,
                subject_id=subject_id,
                source="generation",
                params_snapshot={},
                status="ongoing",
                total_count=len(definitions),
                kp_scope_hash=None,
                correct_count=None,
                started_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        for seq, (question_type, stem, answer, key) in enumerate(definitions, start=1):
            question_id = uuid4()
            item_id = uuid4()
            question_ids[key] = question_id
            item_ids[key] = item_id
            options = (
                [
                    {"key": "A", "text": "选项 A"},
                    {"key": "B", "text": "选项 B"},
                    {"key": "C", "text": "选项 C"},
                    {"key": "D", "text": "选项 D"},
                ]
                if question_type == "single_choice"
                else []
            )
            snapshot = _item_snapshot(question_type, stem, answer)
            snapshot["options"] = options
            session.add(
                QuestionRecord(
                    id=question_id,
                    subject_id=subject_id,
                    type=question_type,
                    stem=stem,
                    normalized_stem_hash=hashlib.sha256(
                        f"{key}-{question_id}".encode()
                    ).hexdigest(),
                    options=options,
                    answer=answer,
                    analysis="参考解析内容",
                    error_cause_hint="概念理解",
                    difficulty="basic",
                    bloom_level="understand",
                    self_assessed_difficulty="basic",
                    payload={"disclaimer": "AI 生成，仅供练习参考"},
                    owner_id=user_id,
                    visibility="private",
                    source="ai",
                    source_model="deepseek-flash",
                    quality_score=Decimal("4.50"),
                    quality_detail={"total": 4.5},
                    status="auto_passed",
                    version=1,
                    is_deleted=False,
                    created_by=user_id,
                )
            )
            await session.flush()
            session.add(
                QuestionKnowledgePointRecord(
                    question_id=question_id,
                    knowledge_point_id=point_id,
                    subject_id=subject_id,
                    is_primary=True,
                )
            )
            session.add(
                ExerciseItemRecord(
                    id=item_id,
                    exercise_id=exercise_id,
                    question_id=question_id,
                    seq=seq,
                    snapshot=snapshot,
                )
            )
        await session.commit()
    return question_ids, item_ids


@pytest.fixture
async def reference_env(
    empty_test_database: None,
    test_database_url: str,
    tmp_path: Path,
) -> AsyncIterator[ReferenceHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={
            "database_url": test_database_url,
            "storage_root": tmp_path / "storage",
            "llm_provider": "deterministic_fake",
            "embedding_provider": "deterministic_fake",
            "model_settings_encryption_key": None,
            "jwt_secret": SECRET,
            "refresh_hmac_secret": SECRET,
        }
    )
    app = create_app(settings)
    user_id = uuid4()
    subject_id, chapter_id, point_id = uuid4(), uuid4(), uuid4()
    password_hash = PasswordHasher().hash(PASSWORD)
    async with app.state.session_factory() as session:
        session.add(
            UserRecord(
                id=user_id,
                login=LOGIN,
                password_hash=password_hash,
                role="student",
                status="active",
            )
        )
        session.add(
            SubjectRecord(
                id=subject_id,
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
                id=chapter_id,
                subject_id=subject_id,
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
                id=point_id,
                subject_id=subject_id,
                chapter_id=chapter_id,
                code="loops.break",
                name="break 语句",
                description=None,
                reference_difficulty="basic",
                bloom_levels=["understand", "apply"],
                sort_order=0,
                is_active=True,
            )
        )
        await session.commit()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        login = await client.post(
            "/api/v1/auth/login",
            json={"login": LOGIN, "password": PASSWORD},
        )
        assert login.status_code == 200, login.text
        auth = {"Authorization": f"Bearer {login.json()['access_token']}"}
        exercise_id = uuid4()
        question_ids, item_ids = await seed_reference_exercise(
            app,
            user_id=user_id,
            subject_id=subject_id,
            point_id=point_id,
            exercise_id=exercise_id,
        )
        scope = ReferenceScope(
            user_id=user_id,
            subject_id=subject_id,
            point_id=point_id,
            exercise_id=exercise_id,
            questions=question_ids,
            items=item_ids,
        )
        yield ReferenceHarness(
            client=client, app=app, settings=settings, auth=auth, scope=scope
        )


def _answer_item(
    item_id: UUID, *, keys: list[str] | None = None, text: str | None = None
) -> dict[str, object]:
    return {
        "item_id": str(item_id),
        "answer": {
            "keys": keys or [],
            "judge_value": None,
            "blanks": [],
            "text": text,
        },
        "duration_ms": 1000,
    }


async def _submit(harness: ReferenceHarness, answers: list[dict[str, object]]):
    return await harness.client.post(
        f"/api/v1/exercises/{harness.scope.exercise_id}/submit",
        headers={**harness.auth, "Idempotency-Key": "reference-submit-key-0001"},
        json={"answers": answers},
    )


def _submitted_answers(harness: ReferenceHarness) -> list[dict[str, object]]:
    items = harness.scope.items
    return [
        _answer_item(items["single"], keys=["A"]),
        _answer_item(items["short"], text="要点一"),
        _answer_item(items["coding"], text="不知道"),
        _answer_item(items["short_blank"], text="   "),
    ]


async def _make_reviews_due(harness: ReferenceHarness) -> None:
    from sqlalchemy import update

    async with harness.app.state.session_factory() as session:
        await session.execute(
            update(ReviewPlanRecord)
            .where(ReviewPlanRecord.status == "pending")
            .values(due_date=beijing_today())
        )
        await session.commit()


@pytest.mark.asyncio
async def test_submit_pending_then_worker_completes_and_updates_side_effects(
    reference_env: ReferenceHarness,
) -> None:
    harness = reference_env
    submitted = await _submit(harness, _submitted_answers(harness))
    assert submitted.status_code == 200, submitted.text
    payload = submitted.json()
    assert payload["correct_count"] == 1
    assert payload["reference_pending"] == 2
    assert payload["reference_failed"] == 0
    by_stem = {item["stem"]: item for item in payload["items"]}
    assert by_stem["单选题题干"]["reference_grade"] is None
    assert (
        by_stem["简答题题干：简述核心规则"]["reference_grade"]["status"]
        == "pending"
    )
    assert (
        by_stem["代码编写题题干：编写函数返回列表元素之和"]["reference_grade"]["status"]
        == "pending"
    )
    blank_item = by_stem["简答题题干：另一道简答"]
    assert blank_item["reference_grade"]["status"] == "unanswered"

    report_before = await harness.client.get(
        "/api/v1/mastery/report?days=30", headers=harness.auth
    )
    assert report_before.status_code == 200
    # 客观题 1 题 + 空作答主观题 1 题计入；pending 的两题不计入。
    assert report_before.json()["summary"]["total_answered"] == 2

    async with harness.app.state.session_factory() as session:
        wrong_before = await session.scalar(
            select(func.count()).select_from(WrongQuestionRecord)
        )
    assert wrong_before == 1  # 仅空作答主观题入错题本

    embeddings = DeterministicEmbeddingProvider(harness.settings)
    llm = DeterministicLlmProvider(harness.settings)
    processed = await process_reference_grades_once(
        settings=harness.settings,
        sessions=harness.app.state.session_factory,
        embeddings=embeddings,
        llm=llm,
        worker_id="test-worker",
    )
    assert processed == 2

    result = await harness.client.get(
        f"/api/v1/exercises/{harness.scope.exercise_id}/result",
        headers=harness.auth,
    )
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["reference_pending"] == 0
    assert data["reference_failed"] == 0
    assert data["correct_count"] == 2
    items = data["items"]
    short_item = next(
        item
        for item in items
        if item["type"] == "short_answer" and item["stem"] == "简答题题干：简述核心规则"
    )
    grade = short_item["reference_grade"]
    assert grade["status"] == "completed"
    assert grade["score"] == 4
    assert grade["max_score"] == 5
    assert grade["pass_score"] == 3
    assert grade["ai_notice"] == "AI 参考评分，非教师评分"
    assert [point["text"] for point in grade["points"]] == SHORT_POINTS
    assert grade["points"][0]["hit"] is True
    assert grade["reason"]
    coding_item = next(item for item in items if item["type"] == "coding")
    coding_grade = coding_item["reference_grade"]
    assert coding_grade["status"] == "completed"
    assert coding_grade["score"] == 2
    assert coding_grade["points"]
    assert coding_item["is_correct"] is False

    async with harness.app.state.session_factory() as session:
        wrong_rows = list(
            await session.scalars(select(WrongQuestionRecord))
        )
        assert len(wrong_rows) == 2
        wrong_question_ids = {row.question_id for row in wrong_rows}
        assert harness.scope.questions["coding"] in wrong_question_ids
        assert harness.scope.questions["short_blank"] in wrong_question_ids
        mastery_rows = list(await session.scalars(select(MasteryRecord)))
        assert len(mastery_rows) == 1
        # 客观题 1 次 + 空作答参考评分题 1 次 + Worker 完成两道参考评分题各 1 次。
        history = list(await session.scalars(select(MasteryHistoryRecord)))
        assert len(history) == 4
        answers = {
            row.exercise_item_id: row
            for row in await session.scalars(select(AnswerRecord))
        }
        short_answer = answers[harness.scope.items["short"]]
        assert short_answer.is_correct is True
        assert str(short_answer.score) == "0.800"
        coding_answer = answers[harness.scope.items["coding"]]
        assert coding_answer.is_correct is False
        assert str(coding_answer.score) == "0.400"
        assert coding_answer.attribution is not None
        assert short_answer.attribution is not None

    report_after = await harness.client.get(
        "/api/v1/mastery/report?days=30", headers=harness.auth
    )
    assert report_after.json()["summary"]["total_answered"] == 4
    assert report_after.json()["summary"]["overall_correct_rate"] == 0.5
    assert report_after.json()["wrong_digestion"]["active"] == 2

    # 幂等重放不新增评分记录
    replay = await _submit(harness, _submitted_answers(harness))
    assert replay.status_code == 200
    async with harness.app.state.session_factory() as session:
        grade_count = await session.scalar(
            select(func.count()).select_from(ReferenceGradeRecord)
        )
    assert grade_count == 2


@pytest.mark.asyncio
async def test_worker_failure_retry_endpoint_and_permissions(
    reference_env: ReferenceHarness,
) -> None:
    harness = reference_env
    submitted = await _submit(harness, _submitted_answers(harness))
    assert submitted.status_code == 200
    embeddings = DeterministicEmbeddingProvider(harness.settings)
    failing_llm = DeterministicLlmProvider(
        harness.settings,
        failures=[LlmPermanentError("boom"), LlmPermanentError("boom")],
    )
    processed = await process_reference_grades_once(
        settings=harness.settings,
        sessions=harness.app.state.session_factory,
        embeddings=embeddings,
        llm=failing_llm,
        worker_id="test-worker",
    )
    assert processed == 2
    failed_result = await harness.client.get(
        f"/api/v1/exercises/{harness.scope.exercise_id}/result",
        headers=harness.auth,
    )
    assert failed_result.json()["reference_failed"] == 2
    assert failed_result.json()["reference_pending"] == 0
    for item in failed_result.json()["items"]:
        grade = item["reference_grade"]
        if grade is not None and grade["status"] != "unanswered":
            assert grade["status"] == "failed"
            assert grade["score"] is None
            assert grade["error"] == "AI 参考评分暂时不可用，请稍后重试"

    async with harness.app.state.session_factory() as session:
        wrong_count = await session.scalar(
            select(func.count()).select_from(WrongQuestionRecord)
        )
    assert wrong_count == 1  # 失败不写错题

    retried = await harness.client.post(
        f"/api/v1/exercises/{harness.scope.exercise_id}/reference-grades/retry",
        headers=harness.auth,
    )
    assert retried.status_code == 200, retried.text
    assert retried.json() == {
        "retried": 2,
        "reference_pending": 2,
        "reference_failed": 0,
    }
    again = await harness.client.post(
        f"/api/v1/exercises/{harness.scope.exercise_id}/reference-grades/retry",
        headers=harness.auth,
    )
    assert again.status_code == 200
    assert again.json()["retried"] == 0

    healthy_llm = DeterministicLlmProvider(harness.settings)
    assert (
        await process_reference_grades_once(
            settings=harness.settings,
            sessions=harness.app.state.session_factory,
            embeddings=embeddings,
            llm=healthy_llm,
            worker_id="test-worker",
        )
        == 2
    )
    final = await harness.client.get(
        f"/api/v1/exercises/{harness.scope.exercise_id}/result",
        headers=harness.auth,
    )
    assert final.json()["reference_pending"] == 0
    assert final.json()["reference_failed"] == 0
    assert final.json()["correct_count"] == 2

    missing = await harness.client.post(
        f"/api/v1/exercises/{uuid4()}/reference-grades/retry",
        headers=harness.auth,
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "EXERCISE_NOT_FOUND"
    unauth = await harness.client.post(
        f"/api/v1/exercises/{harness.scope.exercise_id}/reference-grades/retry"
    )
    assert unauth.status_code == 401


@pytest.mark.asyncio
async def test_mastery_weight_enabled_and_empty_answer_handling(
    reference_env: ReferenceHarness,
) -> None:
    harness = reference_env
    settings = harness.settings.model_copy(
        update={
            "mastery_include_short_answer": True,
            "mastery_short_answer_weight": 0.5,
        }
    )
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        login = await client.post(
            "/api/v1/auth/login",
            json={"login": LOGIN, "password": PASSWORD},
        )
        auth = {"Authorization": f"Bearer {login.json()['access_token']}"}
        exercise_id = uuid4()
        item_ids = {
            "single": uuid4(),
            "short": uuid4(),
            "coding": uuid4(),
            "short_blank": uuid4(),
        }
        # 新建一个只含简答题的练习，验证权重折算。
        async with app.state.session_factory() as session:
            session.add(
                ExerciseRecord(
                    id=exercise_id,
                    user_id=harness.scope.user_id,
                    subject_id=harness.scope.subject_id,
                    source="generation",
                    params_snapshot={},
                    status="ongoing",
                    total_count=1,
                    kp_scope_hash=None,
                    correct_count=None,
                    started_at=datetime.now(UTC),
                    updated_at=datetime.now(UTC),
                )
            )
            await session.flush()
            question_id = uuid4()
            item_id = item_ids["short"]
            stem = "加权掌握度简答题"
            session.add(
                QuestionRecord(
                    id=question_id,
                    subject_id=harness.scope.subject_id,
                    type="short_answer",
                    stem=stem,
                    normalized_stem_hash=hashlib.sha256(
                        stem.encode()
                    ).hexdigest(),
                    options=[],
                    answer={
                        "reference_points": SHORT_POINTS,
                        "reference_answer": SHORT_ANSWER,
                    },
                    analysis="解析",
                    error_cause_hint="",
                    difficulty="basic",
                    bloom_level="understand",
                    self_assessed_difficulty="basic",
                    payload={},
                    owner_id=harness.scope.user_id,
                    visibility="private",
                    source="ai",
                    source_model="deepseek-flash",
                    quality_score=Decimal("4.50"),
                    quality_detail={"total": 4.5},
                    status="auto_passed",
                    version=1,
                    is_deleted=False,
                    created_by=harness.scope.user_id,
                )
            )
            await session.flush()
            session.add(
                QuestionKnowledgePointRecord(
                    question_id=question_id,
                    knowledge_point_id=harness.scope.point_id,
                    subject_id=harness.scope.subject_id,
                    is_primary=True,
                )
            )
            session.add(
                ExerciseItemRecord(
                    id=item_id,
                    exercise_id=exercise_id,
                    question_id=question_id,
                    seq=1,
                    snapshot=_item_snapshot(
                        "short_answer",
                        stem,
                        {
                            "reference_points": SHORT_POINTS,
                            "reference_answer": SHORT_ANSWER,
                        },
                    ),
                )
            )
            await session.commit()
        response = await client.post(
            f"/api/v1/exercises/{exercise_id}/submit",
            headers={**auth, "Idempotency-Key": "reference-mastery-key-0001"},
            json={"answers": [_answer_item(item_id, text="要点一")]},
        )
        assert response.status_code == 200, response.text
        assert response.json()["reference_pending"] == 1
        assert response.json()["items"][0]["reference_grade"]["status"] == "pending"

        embeddings = DeterministicEmbeddingProvider(settings)
        llm = DeterministicLlmProvider(settings)
        assert (
            await process_reference_grades_once(
                settings=settings,
                sessions=app.state.session_factory,
                embeddings=embeddings,
                llm=llm,
                worker_id="test-worker-weight",
            )
            == 1
        )
        async with app.state.session_factory() as session:
            mastery = await session.scalar(select(MasteryRecord))
            assert mastery is not None
            # 掌握度权重 0.5 对单题正确增量折算后约为 0.6（保留 3 位小数）。
            assert float(mastery.value) == pytest.approx(0.6, abs=0.001)
            history = await session.scalar(select(MasteryHistoryRecord))
            assert history is not None
            assert float(history.before_value) == 0.3
            assert float(history.after_value) == pytest.approx(0.6, abs=0.001)
        result = await client.get(
            f"/api/v1/exercises/{exercise_id}/result", headers=auth
        )
        assert result.json()["correct_count"] == 1
        assert result.json()["items"][0]["reference_grade"]["score"] == 4


@pytest.mark.asyncio
async def test_wrong_review_subjective_sync_grading_and_idempotency(
    reference_env: ReferenceHarness,
) -> None:
    harness = reference_env
    submitted = await _submit(harness, _submitted_answers(harness))
    assert submitted.status_code == 200
    embeddings = DeterministicEmbeddingProvider(harness.settings)
    llm = DeterministicLlmProvider(harness.settings)
    assert (
        await process_reference_grades_once(
            settings=harness.settings,
            sessions=harness.app.state.session_factory,
            embeddings=embeddings,
            llm=llm,
            worker_id="test-worker-review",
        )
        == 2
    )

    await _make_reviews_due(harness)
    today = await harness.client.get("/api/v1/review/today", headers=harness.auth)
    assert today.status_code == 200
    review_items = today.json()["items"]
    coding_plan = next(
        item for item in review_items if item["type"] == "coding"
    )
    assert coding_plan["stem"].startswith("代码编写题题干")

    finish = await harness.client.post(
        f"/api/v1/review/{coding_plan['plan_id']}/finish",
        headers={**harness.auth, "Idempotency-Key": "review-reference-key-0001"},
        json={
            "answer": {
                "keys": [],
                "judge_value": None,
                "blanks": [],
                "text": "def solve(nums):\n    return sum(nums)",
            },
            "duration_ms": 1500,
        },
    )
    assert finish.status_code == 200, finish.text
    body = finish.json()
    assert body["is_correct"] is True
    assert body["score"] == 0.8
    assert body["reference_grade"]["status"] == "completed"
    assert body["reference_grade"]["score"] == 4
    assert body["reference_grade"]["ai_notice"] == "AI 参考评分，非教师评分"
    assert body["reference_grade"]["points"]
    assert len(body["mastery_changes"]) == 1
    assert body["correct_answer"]["reference_points"] == CODING_POINTS
    assert body["wrong_status"] == "active"
    assert body["next_plan_id"] is not None
    assert body["next_due_date"] is not None

    replay = await harness.client.post(
        f"/api/v1/review/{coding_plan['plan_id']}/finish",
        headers={**harness.auth, "Idempotency-Key": "review-reference-key-0001"},
        json={
            "answer": {
                "keys": [],
                "judge_value": None,
                "blanks": [],
                "text": "def solve(nums):\n    return sum(nums)",
            },
            "duration_ms": 1500,
        },
    )
    assert replay.status_code == 200
    assert replay.json() == body
    async with harness.app.state.session_factory() as session:
        review_records = list(
            await session.scalars(
                select(ReferenceGradeRecord).where(
                    ReferenceGradeRecord.exercise_id
                    == UUID(body["exercise_id"])
                )
            )
        )
        assert len(review_records) == 1
        assert review_records[0].status == "completed"


@pytest.mark.asyncio
async def test_wrong_review_llm_failure_returns_503_without_state_change(
    reference_env: ReferenceHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness = reference_env
    submitted = await _submit(harness, _submitted_answers(harness))
    assert submitted.status_code == 200
    embeddings = DeterministicEmbeddingProvider(harness.settings)
    llm = DeterministicLlmProvider(harness.settings)
    await process_reference_grades_once(
        settings=harness.settings,
        sessions=harness.app.state.session_factory,
        embeddings=embeddings,
        llm=llm,
        worker_id="test-worker-fail",
    )
    await _make_reviews_due(harness)
    today = await harness.client.get("/api/v1/review/today", headers=harness.auth)
    short_plan = next(
        item
        for item in today.json()["items"]
        if item["type"] == "short_answer"
    )

    from app.application.reference_grade_service import (
        ReferenceGradeService,
        ReferenceGradeUnavailable,
    )

    async def fail_grade(self, **kwargs):
        raise ReferenceGradeUnavailable()

    monkeypatch.setattr(ReferenceGradeService, "grade", fail_grade)
    failed = await harness.client.post(
        f"/api/v1/review/{short_plan['plan_id']}/finish",
        headers={**harness.auth, "Idempotency-Key": "review-reference-key-fail"},
        json={
            "answer": {
                "keys": [],
                "judge_value": None,
                "blanks": [],
                "text": "要点一",
            },
            "duration_ms": 1000,
        },
    )
    assert failed.status_code == 503
    assert failed.json()["code"] == "REFERENCE_GRADE_UNAVAILABLE"
    async with harness.app.state.session_factory() as session:
        plan = await session.get(ReviewPlanRecord, UUID(short_plan["plan_id"]))
        assert plan is not None
        assert plan.status == "pending"
        review_count = await session.scalar(
            select(func.count())
            .select_from(ReferenceGradeRecord)
            .where(ReferenceGradeRecord.status == "completed")
        )
    assert review_count == 2  # 只有最初两题评分完成，失败请求不产生记录


class _InvalidOnceLlm:
    """首次输出非法 JSON，之后委托给确定性模型。"""

    def __init__(self, fallback: DeterministicLlmProvider) -> None:
        self.fallback = fallback
        self.calls = 0

    async def chat(
        self,
        *,
        feature: str,
        messages: tuple[LlmMessage, ...],
        temperature: float,
        response_format: dict[str, object] | None,
        timeout_seconds: float,
    ) -> LlmResult:
        self.calls += 1
        if self.calls == 1:
            return LlmResult(
                text='{"score": 6, "reason": "越界分数"}',
                model="deepseek-flash",
                usage=None,
                latency_ms=1,
            )
        return await self.fallback.chat(
            feature=feature,
            messages=messages,
            temperature=temperature,
            response_format=response_format,
            timeout_seconds=timeout_seconds,
        )

    async def close(self) -> None:
        await self.fallback.close()


class _FailingEmbeddings:
    """模拟 Embedding 服务不可用。"""

    async def embed_texts(self, texts: tuple[str, ...] | list[str]) -> object:
        del texts
        raise EmbeddingPermanentError("embedding down")

    async def close(self) -> None:
        return None


@pytest.mark.asyncio
async def test_invalid_llm_output_retries_once_and_then_completes(
    reference_env: ReferenceHarness,
) -> None:
    harness = reference_env
    submitted = await _submit(harness, _submitted_answers(harness))
    assert submitted.status_code == 200
    fallback = DeterministicLlmProvider(harness.settings)
    llm = _InvalidOnceLlm(fallback)
    embeddings = DeterministicEmbeddingProvider(harness.settings)
    assert (
        await process_reference_grades_once(
            settings=harness.settings,
            sessions=harness.app.state.session_factory,
            embeddings=embeddings,
            llm=llm,
            worker_id="retry-llm-worker",
        )
        == 2
    )
    assert llm.calls == 3
    result = await harness.client.get(
        f"/api/v1/exercises/{harness.scope.exercise_id}/result",
        headers=harness.auth,
    )
    data = result.json()
    assert data["reference_pending"] == 0
    assert data["reference_failed"] == 0
    grades = [
        item["reference_grade"]
        for item in data["items"]
        if item["type"] in {"short_answer", "coding"}
        and item["reference_grade"]["status"] != "unanswered"
    ]
    assert [grade["status"] for grade in grades] == ["completed", "completed"]
    assert sorted(grade["score"] for grade in grades) == [2, 4]


@pytest.mark.asyncio
async def test_embedding_failure_marks_failed_without_side_effects(
    reference_env: ReferenceHarness,
) -> None:
    harness = reference_env
    submitted = await _submit(harness, _submitted_answers(harness))
    assert submitted.status_code == 200
    assert (
        await process_reference_grades_once(
            settings=harness.settings,
            sessions=harness.app.state.session_factory,
            embeddings=_FailingEmbeddings(),  # type: ignore[arg-type]
            llm=DeterministicLlmProvider(harness.settings),
            worker_id="embedding-fail-worker",
        )
        == 2
    )
    result = await harness.client.get(
        f"/api/v1/exercises/{harness.scope.exercise_id}/result",
        headers=harness.auth,
    )
    data = result.json()
    assert data["reference_failed"] == 2
    assert data["reference_pending"] == 0
    assert data["correct_count"] == 1
    for item in data["items"]:
        grade = item["reference_grade"]
        if grade is not None and grade["status"] != "unanswered":
            assert grade["status"] == "failed"
            assert grade["error"] == "AI 参考评分暂时不可用，请稍后重试"
            assert grade["score"] is None
            assert grade["points"] == []
    async with harness.app.state.session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(WrongQuestionRecord)) == 1
        # 客观题与空作答参考评分题各写入 1 条掌握度历史；失败的参考评分不写掌握度。
        assert await session.scalar(select(func.count()).select_from(MasteryHistoryRecord)) == 2


@pytest.mark.asyncio
async def test_stale_recovery_complete_idempotency_and_preset_attempt_update(
    reference_env: ReferenceHarness,
) -> None:
    harness = reference_env
    now = datetime.now(UTC)
    paper_id = uuid4()
    async with harness.app.state.session_factory() as session:
        session.add(
            PresetPaperRecord(
                id=paper_id,
                subject_id=harness.scope.subject_id,
                title="参考评分题预置卷",
                kind="type_drill",
                question_type="short_answer",
                chapter_id=None,
                knowledge_point_ids=[],
                target_count=5,
                difficulty_ratio={"basic": 100, "intermediate": 0, "advanced": 0},
                est_minutes=10,
                intro=None,
                status="published",
                version=1,
                sort_no=0,
                last_validated_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            PresetPaperAttemptRecord(
                id=uuid4(),
                paper_id=paper_id,
                user_id=harness.scope.user_id,
                exercise_id=harness.scope.exercise_id,
                paper_version=1,
                mode="preset",
                append_requested=0,
                appended_count=0,
                replaced_count=0,
                item_count=4,
                source_counts={"preset": 4},
                correct_count=None,
                correct_rate=None,
                duration_ms=None,
                finished_at=None,
                created_at=now,
            )
        )
        await session.commit()

    submitted = await _submit(harness, _submitted_answers(harness))
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["correct_count"] == 1
    async with harness.app.state.session_factory() as session:
        grades = list(
            await session.scalars(
                select(ReferenceGradeRecord).order_by(ReferenceGradeRecord.created_at)
            )
        )
        assert len(grades) == 2
        short_grade, coding_grade = grades
        short_grade.status = "running"
        short_grade.attempts = 1
        short_grade.claimed_at = now - timedelta(minutes=10)
        coding_grade.status = "running"
        coding_grade.attempts = 2
        coding_grade.claimed_at = now - timedelta(minutes=10)
        await session.commit()

    processed = await process_reference_grades_once(
        settings=harness.settings,
        sessions=harness.app.state.session_factory,
        embeddings=DeterministicEmbeddingProvider(harness.settings),
        llm=DeterministicLlmProvider(harness.settings),
        worker_id="stale-worker",
        now=now,
    )
    assert processed == 1
    result = await harness.client.get(
        f"/api/v1/exercises/{harness.scope.exercise_id}/result",
        headers=harness.auth,
    )
    data = result.json()
    assert data["reference_pending"] == 0
    assert data["reference_failed"] == 1
    assert data["correct_count"] == 2
    by_type = {
        item["type"]: item
        for item in data["items"]
        if item["type"] in {"short_answer", "coding"} and item["stem"] != "简答题题干：另一道简答"
    }
    assert by_type["short_answer"]["reference_grade"]["status"] == "completed"
    assert by_type["coding"]["reference_grade"]["status"] == "failed"
    assert by_type["coding"]["reference_grade"]["error"] == "AI 参考评分暂时不可用，请稍后重试"

    async with harness.app.state.session_factory() as session:
        exercise = await session.get(ExerciseRecord, harness.scope.exercise_id)
        assert exercise is not None and exercise.correct_count == 2
        short_item = await session.get(ExerciseItemRecord, harness.scope.items["short"])
        assert short_item is not None and short_item.is_correct is True
        attempt = await session.scalar(
            select(PresetPaperAttemptRecord).where(
                PresetPaperAttemptRecord.exercise_id == harness.scope.exercise_id
            )
        )
        assert attempt is not None
        assert attempt.correct_count == 2
        assert float(attempt.correct_rate) == pytest.approx(0.5, abs=0.001)
        assert attempt.finished_at is not None
        completed_grade = await session.scalar(
            select(ReferenceGradeRecord).where(
                ReferenceGradeRecord.id == short_grade.id
            )
        )
        assert completed_grade is not None
        assert completed_grade.status == "completed"
        completed_grade_id = completed_grade.id
        answer_record_id = completed_grade.answer_record_id
        job = ReferenceGradeJob(
            grade_id=completed_grade_id,
            answer_record_id=answer_record_id,
            exercise_id=completed_grade.exercise_id,
            user_id=completed_grade.user_id,
            snapshot=dict(short_item.snapshot),
            student_text="要点一",
        )
    repeated = await SqlAlchemyReferenceGradeStore(session).complete(
        job,
        ReferenceGradeOutcome(
            score=5,
            reason="重复完成不应生效",
            points=(ReferencePointHit(text="要点一", hit=True, similarity=1.0),),
            model="deepseek-flash",
            prompt_version="reference_grade.v1",
        ),
        mastery_weight=0.5,
    )
    assert repeated is False
    async with harness.app.state.session_factory() as session:
        refreshed_exercise = await session.get(ExerciseRecord, harness.scope.exercise_id)
        assert refreshed_exercise is not None and refreshed_exercise.correct_count == 2
        refreshed_answer = await session.get(AnswerRecord, answer_record_id)
        assert refreshed_answer is not None
        assert refreshed_answer.is_correct is True
        assert str(refreshed_answer.score) == "0.800"
        refreshed_attempt = await session.scalar(
            select(PresetPaperAttemptRecord).where(
                PresetPaperAttemptRecord.exercise_id == harness.scope.exercise_id
            )
        )
        assert refreshed_attempt is not None
        assert refreshed_attempt.correct_count == 2


@pytest.mark.asyncio
async def test_pending_reference_answers_do_not_pollute_mastery_window_or_attribution(
    reference_env: ReferenceHarness,
) -> None:
    from app.domain.knowledge import Difficulty
    from app.domain.mastery import MasteryParams
    from app.domain.questions import QuestionType
    from app.infrastructure.attribution_store import SqlAlchemyAttributionStore
    from app.infrastructure.mastery_store import SqlAlchemyMasteryStore

    harness = reference_env
    submitted = await _submit(harness, _submitted_answers(harness))
    assert submitted.status_code == 200
    assert submitted.json()["reference_pending"] == 2
    now = datetime.now(UTC)
    async with harness.app.state.session_factory() as session:
        extra_exercise_id = uuid4()
        extra_item_id = uuid4()
        extra_record_id = uuid4()
        session.add(
            ExerciseRecord(
                id=extra_exercise_id,
                user_id=harness.scope.user_id,
                subject_id=harness.scope.subject_id,
                source="generation",
                params_snapshot={},
                status="submitted",
                total_count=1,
                kp_scope_hash=None,
                correct_count=1,
                started_at=now,
                submitted_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            ExerciseItemRecord(
                id=extra_item_id,
                exercise_id=extra_exercise_id,
                question_id=harness.scope.questions["single"],
                snapshot=_item_snapshot(
                    "single_choice",
                    "追加客观题",
                    {"correct_keys": ["A"]},
                ),
                seq=1,
                is_correct=True,
            )
        )
        await session.flush()
        record = AnswerRecord(
            id=extra_record_id,
            user_id=harness.scope.user_id,
            question_id=harness.scope.questions["single"],
            exercise_item_id=extra_item_id,
            answer={
                "keys": ["A"],
                "judge_value": None,
                "blanks": [],
                "text": None,
            },
            is_correct=True,
            score=Decimal("1.0"),
            error_cause=None,
            difficulty="basic",
            bloom_level="understand",
            attribution=None,
            is_review=False,
            duration_ms=1000,
            created_at=now + timedelta(seconds=5),
        )
        session.add(record)
        await session.flush()
        change = await SqlAlchemyMasteryStore(session).apply_answer(
            record,
            harness.scope.point_id,
            QuestionType.SINGLE_CHOICE,
            Difficulty.BASIC,
            MasteryParams(),
        )
        # 窗口内包含两道已判分客观题（正确）与一道空作答主观题（按错题计），
        # 两道待评分主观题的 false 占位不计入：2/3 ≈ 0.667。
        assert change.window_rate == pytest.approx(0.67, abs=0.001)
        context = await SqlAlchemyAttributionStore(session).load_context(
            user_id=harness.scope.user_id,
            current_kp_id=harness.scope.point_id,
            bloom_level="understand",
            recent_limit=10,
        )
        assert context.current.recent_sample_count == 3
        assert context.current.recent_accuracy == pytest.approx(0.667, abs=0.001)
        await session.commit()


def _preferences_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "daily_goal": 15,
        "default_question_count": 15,
        "default_difficulty": "auto",
        "default_export_formats": ["docx", "pdf"],
        "reference_mastery_enabled": True,
        "default_question_type_counts": None,
        "feedback_notice_enabled": True,
        "review_due_notice_enabled": True,
        "daily_reminder_enabled": False,
        "daily_reminder_time": None,
    }
    payload.update(overrides)
    return payload


async def _set_reference_mastery(
    harness: ReferenceHarness, enabled: bool
) -> None:
    response = await harness.client.put(
        "/api/v1/me/preferences",
        headers=harness.auth,
        json=_preferences_payload(reference_mastery_enabled=enabled),
    )
    assert response.status_code == 200, response.text
    assert response.json()["preferences"]["reference_mastery_enabled"] is enabled


async def _mastery_state(harness: ReferenceHarness) -> tuple[int, int, float | None]:
    async with harness.app.state.session_factory() as session:
        history_count = await session.scalar(
            select(func.count()).select_from(MasteryHistoryRecord)
        )
        wrong_count = await session.scalar(
            select(func.count()).select_from(WrongQuestionRecord)
        )
        mastery = await session.scalar(select(MasteryRecord))
        value = float(mastery.value) if mastery is not None else None
    return int(history_count or 0), int(wrong_count or 0), value


@pytest.mark.asyncio
async def test_reference_mastery_preference_switch_covers_three_paths_without_backfill(
    reference_env: ReferenceHarness,
) -> None:
    harness = reference_env
    await _set_reference_mastery(harness, enabled=False)

    submitted = await _submit(harness, _submitted_answers(harness))
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["reference_pending"] == 2
    # 提交空作答参考评分题：计入错题本，但不更新掌握度。
    history_count, wrong_count, _value = await _mastery_state(harness)
    assert history_count == 1  # 仅客观题
    assert wrong_count == 1  # 仅空作答参考评分题

    processed = await process_reference_grades_once(
        settings=harness.settings,
        sessions=harness.app.state.session_factory,
        embeddings=DeterministicEmbeddingProvider(harness.settings),
        llm=DeterministicLlmProvider(harness.settings),
        worker_id="preference-off-worker",
    )
    assert processed == 2
    history_count, wrong_count, value_after_worker = await _mastery_state(harness)
    assert history_count == 1
    assert wrong_count == 2

    report = await harness.client.get(
        "/api/v1/mastery/report?days=30", headers=harness.auth
    )
    assert report.status_code == 200
    # 关闭计入掌握度后，参考评分题仍完整进入学情报告与错题本。
    assert report.json()["summary"]["total_answered"] == 4
    assert report.json()["summary"]["overall_correct_rate"] == 0.5
    assert report.json()["wrong_digestion"]["active"] == 2

    await _make_reviews_due(harness)
    today = await harness.client.get("/api/v1/review/today", headers=harness.auth)
    assert today.status_code == 200
    review_items = today.json()["items"]
    coding_plan = next(item for item in review_items if item["type"] == "coding")
    short_plan = next(
        item for item in review_items if item["stem"] == "简答题题干：另一道简答"
    )

    # 错题复习同步评分：关闭时同样不更新掌握度。
    finish_off = await harness.client.post(
        f"/api/v1/review/{coding_plan['plan_id']}/finish",
        headers={**harness.auth, "Idempotency-Key": "review-pref-off-key-0001"},
        json={
            "answer": {
                "keys": [],
                "judge_value": None,
                "blanks": [],
                "text": CODING_ANSWER,
            },
            "duration_ms": 1500,
        },
    )
    assert finish_off.status_code == 200, finish_off.text
    assert finish_off.json()["mastery_changes"] == []
    history_after_off, _wrong, value_after_off = await _mastery_state(harness)
    assert history_after_off == 1
    assert value_after_off == value_after_worker

    # 打开开关只影响后续评分，不回溯重算历史。
    await _set_reference_mastery(harness, enabled=True)
    history_after_enable, _wrong, value_after_enable = await _mastery_state(harness)
    assert history_after_enable == 1
    assert value_after_enable == value_after_worker

    finish_on = await harness.client.post(
        f"/api/v1/review/{short_plan['plan_id']}/finish",
        headers={**harness.auth, "Idempotency-Key": "review-pref-on-key-0001"},
        json={
            "answer": {
                "keys": [],
                "judge_value": None,
                "blanks": [],
                "text": "要点一",
            },
            "duration_ms": 1500,
        },
    )
    assert finish_on.status_code == 200, finish_on.text
    assert finish_on.json()["is_correct"] is True
    changes = finish_on.json()["mastery_changes"]
    assert len(changes) == 1
    assert changes[0]["knowledge_point_id"] == str(harness.scope.point_id)
    history_after_on, _wrong, value_after_on = await _mastery_state(harness)
    assert history_after_on == 2
    assert value_after_on is not None
    assert value_after_on != value_after_enable


@pytest.mark.asyncio
async def test_reference_mastery_platform_default_false_applies_before_user_saves(
    reference_env: ReferenceHarness,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = reference_env
    settings = harness.settings.model_copy(
        update={"mastery_include_short_answer": False}
    )
    monkeypatch.setattr(harness.app.state, "settings", settings)

    submitted = await _submit(harness, _submitted_answers(harness))
    assert submitted.status_code == 200, submitted.text
    processed = await process_reference_grades_once(
        settings=settings,
        sessions=harness.app.state.session_factory,
        embeddings=DeterministicEmbeddingProvider(settings),
        llm=DeterministicLlmProvider(settings),
        worker_id="platform-default-off-worker",
    )
    assert processed == 2
    history_count, wrong_count, _value = await _mastery_state(harness)
    assert history_count == 1
    assert wrong_count == 2


@pytest.mark.asyncio
async def test_reference_mastery_zero_weight_skips_all_paths(
    reference_env: ReferenceHarness,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = reference_env
    settings = harness.settings.model_copy(
        update={"mastery_short_answer_weight": 0.0}
    )
    monkeypatch.setattr(harness.app.state, "settings", settings)

    submitted = await _submit(harness, _submitted_answers(harness))
    assert submitted.status_code == 200, submitted.text
    assert (await _mastery_state(harness))[0] == 1

    processed = await process_reference_grades_once(
        settings=settings,
        sessions=harness.app.state.session_factory,
        embeddings=DeterministicEmbeddingProvider(settings),
        llm=DeterministicLlmProvider(settings),
        worker_id="zero-weight-worker",
    )
    assert processed == 2
    assert (await _mastery_state(harness))[0] == 1
