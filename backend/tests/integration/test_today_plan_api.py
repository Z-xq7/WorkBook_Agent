"""今日学习计划接口集成测试。"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest

from app.core.beijing_time import beijing_today
from app.core.config import Settings
from app.core.security import PasswordHasher
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.db import UserRecord
from app.infrastructure.knowledge_models import SubjectRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionRecord,
)
from app.infrastructure.wrong_review_models import (
    ReviewPlanRecord,
    WrongQuestionRecord,
)
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "today plan integration password"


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


def beijing_datetime(day: Any, hour: int = 10) -> datetime:
    beijing = timezone(timedelta(hours=8))
    return datetime.combine(day, time(hour), tzinfo=beijing).astimezone(UTC)


@dataclass(frozen=True)
class PlanScope:
    fresh: UUID
    learner: UUID
    reviewer: UUID
    subject: UUID


@dataclass(frozen=True)
class PlanHarness:
    client: httpx.AsyncClient
    scope: PlanScope
    auth: dict[str, dict[str, str]]


async def add_question(session: Any, subject_id: UUID, owner: UUID) -> UUID:
    question_id = uuid4()
    stem = f"今日计划测试题 {question_id.hex[:8]}"
    session.add(
        QuestionRecord(
            id=question_id,
            subject_id=subject_id,
            type="single_choice",
            stem=stem,
            normalized_stem_hash=hashlib.sha256(
                stem.encode("utf-8")
            ).hexdigest(),
            options=[{"key": "A", "text": "选项 A"}, {"key": "B", "text": "选项 B"}],
            answer={"correct_keys": ["A"]},
            analysis="解析",
            error_cause_hint="",
            difficulty="basic",
            bloom_level="understand",
            self_assessed_difficulty="basic",
            payload={},
            owner_id=owner,
            visibility="private",
            source="ai",
            source_model="deepseek-flash",
            status="auto_passed",
            version=1,
            is_deleted=False,
        )
    )
    await session.flush()
    return question_id


async def add_exercise_chain(
    session: Any,
    *,
    user_id: UUID,
    subject_id: UUID,
    status: str,
    mode: str,
    total_count: int,
    answered_count: int,
    has_wrong: bool,
    at: datetime,
) -> tuple[UUID, UUID, UUID]:
    exercise_id = uuid4()
    session.add(
        ExerciseRecord(
            id=exercise_id,
            user_id=user_id,
            subject_id=subject_id,
            source="generation",
            params_snapshot={},
            status=status,
            total_count=total_count,
            kp_scope_hash=None,
            correct_count=None,
            started_at=at,
            submitted_at=None,
            mode=mode,
            offline_mode=False,
        )
    )
    await session.flush()
    first_question: UUID | None = None
    first_item: UUID | None = None
    first_answer: UUID | None = None
    for index in range(1, total_count + 1):
        question_id = await add_question(session, subject_id, user_id)
        item_id = uuid4()
        session.add(
            ExerciseItemRecord(
                id=item_id,
                exercise_id=exercise_id,
                question_id=question_id,
                snapshot={"type": "single_choice", "stem": "题"},
                seq=index,
                answer=None,
                is_correct=None,
                error_cause=None,
                duration_ms=None,
            )
        )
        await session.flush()
        if first_question is None:
            first_question = question_id
        if first_item is None:
            first_item = item_id
        if index <= answered_count:
            answer_id = uuid4()
            is_correct = not (has_wrong and index == 1)
            session.add(
                AnswerRecord(
                    id=answer_id,
                    user_id=user_id,
                    question_id=question_id,
                    exercise_item_id=item_id,
                    answer={},
                    is_correct=is_correct,
                    score=Decimal("1") if is_correct else Decimal("0"),
                    error_cause=None,
                    difficulty="basic",
                    bloom_level="understand",
                    attribution=None,
                    is_review=False,
                    duration_ms=None,
                    created_at=at,
                )
            )
            await session.flush()
            if first_answer is None:
                first_answer = answer_id
    assert first_question is not None
    assert first_item is not None
    assert first_answer is not None
    wrong_id: UUID = uuid4()
    if has_wrong:
        session.add(
            WrongQuestionRecord(
                id=wrong_id,
                user_id=user_id,
                question_id=first_question,
                last_exercise_item_id=first_item,
                last_answer_record_id=first_answer,
                wrong_count=1,
                error_cause=None,
                interval_round=1,
                consecutive_correct=0,
                status="active",
                is_favorite=False,
                last_wrong_at=at,
                created_at=at,
                updated_at=at,
            )
        )
        await session.flush()
    return exercise_id, first_item, wrong_id


async def _sign_in(client: httpx.AsyncClient, login: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
async def plan_api(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[PlanHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={
            "database_url": test_database_url,
            "llm_provider": "deterministic_fake",
            "embedding_provider": "deterministic_fake",
        }
    )
    app = create_app(settings)
    today = beijing_today()
    fresh, learner, reviewer = uuid4(), uuid4(), uuid4()
    subject = uuid4()
    password_hash = PasswordHasher().hash(PASSWORD)
    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=fresh,
                    login="plan-fresh@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                UserRecord(
                    id=learner,
                    login="plan-learner@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                UserRecord(
                    id=reviewer,
                    login="plan-reviewer@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                SubjectRecord(
                    id=subject,
                    code="plan-python",
                    name="今日计划测试课程",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
            ]
        )
        await session.flush()

        # learner：进行中练习（练习模式、5 题已答 2 题且含 1 道错题）+ 今日到期复习计划。
        _exercise_id, _item_id, wrong_id = await add_exercise_chain(
            session,
            user_id=learner,
            subject_id=subject,
            status="ongoing",
            mode="practice",
            total_count=5,
            answered_count=2,
            has_wrong=True,
            at=beijing_datetime(today, 9),
        )
        session.add(
            ReviewPlanRecord(
                id=uuid4(),
                user_id=learner,
                wrong_question_id=wrong_id,
                round=1,
                due_date=today,
                status="pending",
                completed_at=None,
                answer_record_id=None,
            )
        )

        # reviewer：只完成过一次错题复习（已提交练习），无进行中练习、无到期复习。
        reviewer_exercise, _item, reviewer_wrong = await add_exercise_chain(
            session,
            user_id=reviewer,
            subject_id=subject,
            status="submitted",
            mode="exam",
            total_count=2,
            answered_count=2,
            has_wrong=True,
            at=beijing_datetime(today, 8),
        )
        assert reviewer_exercise is not None
        session.add(
            ReviewPlanRecord(
                id=uuid4(),
                user_id=reviewer,
                wrong_question_id=reviewer_wrong,
                round=1,
                due_date=today + timedelta(days=1),
                status="completed",
                completed_at=beijing_datetime(today, 9),
                answer_record_id=None,
            )
        )
        await session.commit()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        auth = {
            "fresh": await _sign_in(client, "plan-fresh@example.com"),
            "learner": await _sign_in(client, "plan-learner@example.com"),
            "reviewer": await _sign_in(client, "plan-reviewer@example.com"),
        }
        yield PlanHarness(client=client, scope=PlanScope(
            fresh=fresh,
            learner=learner,
            reviewer=reviewer,
            subject=subject,
        ), auth=auth)
    await app.state.engine.dispose()


@pytest.mark.asyncio
async def test_today_plan_requires_login(plan_api: PlanHarness) -> None:
    response = await plan_api.client.get("/api/v1/me/today-plan")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_today_plan_fresh_user_generate_and_empty_onboarding(
    plan_api: PlanHarness,
) -> None:
    response = await plan_api.client.get(
        "/api/v1/me/today-plan", headers=plan_api.auth["fresh"]
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["date"] == beijing_today().isoformat()
    assert body["primary"] == {
        "action": "generate",
        "label": "开始自主练习",
        "reason": "按你的学情生成一组新练习",
        "path": "/generate",
        "exercise_id": None,
        "kp_code": None,
        "kp_name": None,
    }
    assert body["today_answered"] == 0
    assert body["goal_reached"] is False
    assert body["streak_days"] == 0
    assert body["due_review_count"] == 0
    assert body["ongoing"] is None
    assert body["weak_point"] is None
    assert body["status"] == "not_started"
    assert body["onboarding"]["completed"] is False
    assert [step["key"] for step in body["onboarding"]["steps"]] == [
        "generate",
        "practice",
        "review",
    ]
    assert all(step["done"] is False for step in body["onboarding"]["steps"])
    assert body["daily_goal"] >= 1


@pytest.mark.asyncio
async def test_today_plan_learner_continues_ongoing_exercise(
    plan_api: PlanHarness,
) -> None:
    response = await plan_api.client.get(
        "/api/v1/me/today-plan", headers=plan_api.auth["learner"]
    )
    assert response.status_code == 200, response.text
    body = response.json()
    primary = body["primary"]
    assert primary["action"] == "continue_exercise"
    assert primary["label"] == "继续作答"
    assert primary["path"] == f"/exercises/{body['ongoing']['exercise_id']}"
    assert "还剩 3 题" in primary["reason"]
    assert "今日计划测试课程 · 智能生成" in primary["reason"]
    ongoing = body["ongoing"]
    assert ongoing["subject_name"] == "今日计划测试课程"
    assert ongoing["source_label"] == "智能生成"
    assert ongoing["total"] == 5
    assert ongoing["answered"] == 2
    assert ongoing["remaining"] == 3
    assert body["today_answered"] == 2
    assert body["due_review_count"] == 1
    assert body["status"] == "in_progress"
    steps = {step["key"]: step["done"] for step in body["onboarding"]["steps"]}
    assert steps == {"generate": True, "practice": True, "review": False}
    assert body["onboarding"]["completed"] is False


@pytest.mark.asyncio
async def test_today_plan_reviewer_onboarding_review_done(
    plan_api: PlanHarness,
) -> None:
    response = await plan_api.client.get(
        "/api/v1/me/today-plan", headers=plan_api.auth["reviewer"]
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ongoing"] is None
    assert body["due_review_count"] == 0
    assert body["primary"]["action"] == "generate"
    steps = {step["key"]: step["done"] for step in body["onboarding"]["steps"]}
    assert steps["generate"] is True
    # 考试模式与原题答对无错题：练习步骤未完成。
    assert steps["practice"] is False
    assert steps["review"] is True
    assert body["onboarding"]["completed"] is False
