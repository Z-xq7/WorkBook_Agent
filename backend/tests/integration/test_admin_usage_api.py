"""管理端用量与运行参数接口集成测试。"""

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
from app.infrastructure.generation_models import (
    GenerationTaskRecord,
    ModelUsageRecord,
)
from app.infrastructure.knowledge_models import SubjectRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionRecord,
)
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "admin usage integration password"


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


def beijing_datetime(day: Any, hour: int = 10, minute: int = 0) -> datetime:
    beijing = timezone(timedelta(hours=8))
    return datetime.combine(day, time(hour, minute), tzinfo=beijing).astimezone(UTC)


@dataclass(frozen=True)
class UsageHarness:
    client: httpx.AsyncClient
    app: Any
    admin_auth: dict[str, str]
    student_auth: dict[str, str]
    today: Any
    month_start: Any


async def _sign_in(client: httpx.AsyncClient, login: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def add_usage(
    session: Any,
    *,
    user_id: UUID,
    feature: str,
    model: str,
    model_source: str,
    input_tokens: int,
    output_tokens: int,
    cost: str,
    status: str,
    created_at: datetime,
) -> None:
    session.add(
        ModelUsageRecord(
            id=uuid4(),
            user_id=user_id,
            task_id=None,
            feature=feature,
            model=model,
            model_source=model_source,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=0,
            estimated=False,
            cost_yuan=Decimal(cost),
            latency_ms=120,
            status=status,
            error_code=None,
            created_at=created_at,
        )
    )


async def add_task(
    session: Any,
    *,
    user_id: UUID,
    status: str,
    task_group: str,
    created_at: datetime,
) -> None:
    session.add(
        GenerationTaskRecord(
            id=uuid4(),
            user_id=user_id,
            task_type="generate",
            task_group=task_group,
            status=status,
            params={},
            progress={},
            result=None,
            error_code=None,
            error_message=None,
            idempotency_key=None,
            model=None,
            tokens_in=0,
            tokens_out=0,
            cached_tokens_in=0,
            cost_yuan=Decimal("0"),
            attempts=1,
            worker_id=None,
            heartbeat_at=None,
            timeout_at=None,
            created_at=created_at,
            started_at=None,
            finished_at=None,
        )
    )


async def add_answer(
    session: Any,
    *,
    user_id: UUID,
    subject_id: UUID,
    created_at: datetime,
    difficulty: str,
    self_assessed: str | None,
    is_correct: bool,
) -> None:
    question_id = uuid4()
    stem = f"用量标定测试题 {question_id.hex[:8]}"
    session.add(
        QuestionRecord(
            id=question_id,
            subject_id=subject_id,
            type="single_choice",
            stem=stem,
            normalized_stem_hash=hashlib.sha256(stem.encode("utf-8")).hexdigest(),
            options=[{"key": "A", "text": "选项 A"}],
            answer={"correct_keys": ["A"]},
            analysis="解析",
            error_cause_hint="",
            difficulty=difficulty,
            bloom_level="understand",
            self_assessed_difficulty=self_assessed or difficulty,
            payload={},
            owner_id=user_id,
            visibility="private",
            source="ai",
            source_model="deepseek-flash",
            status="auto_passed",
            version=1,
            is_deleted=False,
        )
    )
    exercise_id = uuid4()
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
        )
    )
    await session.flush()
    item_id = uuid4()
    snapshot: dict[str, object] = {}
    if self_assessed is not None:
        snapshot["self_assessed_difficulty"] = self_assessed
    session.add(
        ExerciseItemRecord(
            id=item_id,
            exercise_id=exercise_id,
            question_id=question_id,
            snapshot=snapshot,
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
            is_correct=is_correct,
            score=Decimal("1") if is_correct else Decimal("0"),
            error_cause=None,
            difficulty=difficulty,
            bloom_level="understand",
            attribution=None,
            is_review=False,
            duration_ms=None,
            created_at=created_at,
        )
    )


@pytest.fixture
async def usage_api(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[UsageHarness]:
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
    month_start = today.replace(day=1)
    admin, student, subject = uuid4(), uuid4(), uuid4()
    password_hash = PasswordHasher().hash(PASSWORD)
    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=admin,
                    login="usage-admin@example.com",
                    password_hash=password_hash,
                    role="admin",
                    status="active",
                ),
                UserRecord(
                    id=student,
                    login="usage-student@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                SubjectRecord(
                    id=subject,
                    code="usage-python",
                    name="用量测试课程",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
            ]
        )
        await session.flush()

        # 今天窗口内：助手 + 生成成功 + 生成失败 + 向量化；昨天另有一笔助手失败。
        await add_usage(
            session,
            user_id=student,
            feature="assistant",
            model="deepseek-flash",
            model_source="official",
            input_tokens=100,
            output_tokens=40,
            cost="0.12",
            status="success",
            created_at=beijing_datetime(today, 9),
        )
        await add_usage(
            session,
            user_id=student,
            feature="generate",
            model="deepseek-flash",
            model_source="official",
            input_tokens=80,
            output_tokens=60,
            cost="0.08",
            status="success",
            created_at=beijing_datetime(today, 9, 30),
        )
        await add_usage(
            session,
            user_id=student,
            feature="generate",
            model="deepseek-flash",
            model_source="official",
            input_tokens=10,
            output_tokens=0,
            cost="0.01",
            status="failed",
            created_at=beijing_datetime(today, 9, 40),
        )
        await add_usage(
            session,
            user_id=student,
            feature="embedding",
            model="text-embedding-test",
            model_source="official",
            input_tokens=200,
            output_tokens=0,
            cost="0.03",
            status="success",
            created_at=beijing_datetime(today, 8),
        )
        await add_usage(
            session,
            user_id=student,
            feature="assistant",
            model="deepseek-flash",
            model_source="custom",
            input_tokens=50,
            output_tokens=20,
            cost="0",
            status="failed",
            created_at=beijing_datetime(today - timedelta(days=1), 9),
        )
        # 上一个自然月的最后一天：进入 90 天窗口，但不计入本月成本。
        previous_month_last = month_start - timedelta(days=1)
        await add_usage(
            session,
            user_id=student,
            feature="assistant",
            model="deepseek-flash",
            model_source="official",
            input_tokens=500,
            output_tokens=100,
            cost="1.50",
            status="success",
            created_at=beijing_datetime(previous_month_last, 12),
        )

        # 生成任务：2 成功、1 失败、1 取消，另有一条导出任务（不计入生成成功率）。
        await add_task(
            session,
            user_id=student,
            status="succeeded",
            task_group="generation",
            created_at=beijing_datetime(today, 9),
        )
        await add_task(
            session,
            user_id=student,
            status="succeeded",
            task_group="generation",
            created_at=beijing_datetime(today, 9, 10),
        )
        await add_task(
            session,
            user_id=student,
            status="failed",
            task_group="generation",
            created_at=beijing_datetime(today, 9, 20),
        )
        await add_task(
            session,
            user_id=student,
            status="cancelled",
            task_group="generation",
            created_at=beijing_datetime(today, 9, 25),
        )
        await add_task(
            session,
            user_id=student,
            status="succeeded",
            task_group="export",
            created_at=beijing_datetime(today, 9, 30),
        )

        # 难度标定样本：今天一条基础题、45 天前一条提高题。
        await add_answer(
            session,
            user_id=student,
            subject_id=subject,
            created_at=beijing_datetime(today, 10),
            difficulty="basic",
            self_assessed="basic",
            is_correct=True,
        )
        await add_answer(
            session,
            user_id=student,
            subject_id=subject,
            created_at=beijing_datetime(today - timedelta(days=45), 10),
            difficulty="intermediate",
            self_assessed=None,
            is_correct=False,
        )
        await session.commit()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        yield UsageHarness(
            client=client,
            app=app,
            admin_auth=await _sign_in(client, "usage-admin@example.com"),
            student_auth=await _sign_in(client, "usage-student@example.com"),
            today=today,
            month_start=month_start,
        )
    await app.state.engine.dispose()


@pytest.mark.asyncio
async def test_admin_usage_requires_admin_and_valid_days(
    usage_api: UsageHarness,
) -> None:
    anonymous = await usage_api.client.get("/api/v1/admin/usage")
    assert anonymous.status_code == 401
    forbidden = await usage_api.client.get(
        "/api/v1/admin/usage", headers=usage_api.student_auth
    )
    assert forbidden.status_code == 403
    invalid = await usage_api.client.get(
        "/api/v1/admin/usage",
        headers=usage_api.admin_auth,
        params={"days": 7},
    )
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "VALIDATION_ERROR"


@pytest.mark.asyncio
async def test_admin_usage_aggregates_window_month_generation_and_config(
    usage_api: UsageHarness,
) -> None:
    harness = usage_api
    response = await harness.client.get(
        "/api/v1/admin/usage",
        headers=harness.admin_auth,
        params={"days": 30},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["window"] == {
        "days": 30,
        "start_date": (
            harness.today - timedelta(days=29)
        ).isoformat(),
        "end_date": harness.today.isoformat(),
    }
    features = {item["feature"]: item for item in body["by_feature"]}
    assert [item["feature"] for item in body["by_feature"]] == [
        "assistant",
        "generate",
        "embedding",
    ]
    # 上月最后一天可能落在 30 天窗口内（当月前几天），按是否落入窗口计算期望。
    previous_month_last = harness.month_start - timedelta(days=1)
    prev_in_window = previous_month_last >= harness.today - timedelta(days=29)
    assert features["assistant"] == {
        "feature": "assistant",
        "label": "AI 学习助手",
        "calls": 3 if prev_in_window else 2,
        "failed": 1,
        "tokens_in": 650 if prev_in_window else 150,
        "tokens_out": 160 if prev_in_window else 60,
        "cost_yuan": 1.62 if prev_in_window else 0.12,
    }
    assert features["generate"] == {
        "feature": "generate",
        "label": "题目生成",
        "calls": 2,
        "failed": 1,
        "tokens_in": 90,
        "tokens_out": 60,
        "cost_yuan": 0.09,
    }
    assert features["embedding"] == {
        "feature": "embedding",
        "label": "向量化",
        "calls": 1,
        "failed": 0,
        "tokens_in": 200,
        "tokens_out": 0,
        "cost_yuan": 0.03,
    }

    models = {
        (item["model"], item["model_source"]): item for item in body["by_model"]
    }
    assert models[("deepseek-flash", "official")] == {
        "model": "deepseek-flash",
        "model_source": "official",
        "calls": 4 if prev_in_window else 3,
        "tokens_in": 690 if prev_in_window else 190,
        "tokens_out": 200 if prev_in_window else 100,
        "cost_yuan": 1.71 if prev_in_window else 0.21,
    }
    assert models[("text-embedding-test", "official")]["calls"] == 1
    assert models[("deepseek-flash", "custom")]["calls"] == 1
    assert models[("deepseek-flash", "custom")]["cost_yuan"] == 0.0

    assert body["generation"] == {
        "total": 4,
        "succeeded": 2,
        "failed": 1,
        "cancelled": 1,
        "success_rate": 0.667,
    }
    # 昨天（today - 1）那笔助手失败记录仅当它仍在同一自然月时才计入本月 token。
    yesterday_in_month = (harness.today - timedelta(days=1)).month == harness.today.month
    assert body["month"] == {
        "label": harness.today.strftime("%Y-%m"),
        "cost_yuan": 0.24,
        "tokens_in": 390 + (50 if yesterday_in_month else 0),
        "tokens_out": 100 + (20 if yesterday_in_month else 0),
    }

    calibration = body["calibration"]
    assert calibration["sample_count"] == 1
    tiers = {item["difficulty"]: item for item in calibration["tiers"]}
    assert tiers["basic"]["answered"] == 1
    assert tiers["basic"]["actual_rate"] == 1.0
    assert tiers["intermediate"]["answered"] == 0
    assert calibration["mean_abs_deviation"] is not None

    config = {item["key"]: item for item in body["config"]}
    assert config["llm_provider"]["value"] == "deterministic_fake"
    assert config["assistant_llm_model"]["value"] == settings_model(harness)
    assert config["assistant_monthly_protection_yuan"]["value"] == "50"
    assert config["question_feedback_suspend_threshold"]["value"] == "3"
    assert config["generation_scorecard_threshold"]["value"] == "4"
    assert all(item["label"] and item["description"] for item in body["config"])


def settings_model(harness: UsageHarness) -> str:
    return str(harness.app.state.settings.assistant_llm_model)


@pytest.mark.asyncio
async def test_admin_usage_ninety_day_window_includes_previous_month(
    usage_api: UsageHarness,
) -> None:
    harness = usage_api
    response = await harness.client.get(
        "/api/v1/admin/usage",
        headers=harness.admin_auth,
        params={"days": 90},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["window"]["days"] == 90
    assert body["window"]["start_date"] == (
        harness.today - timedelta(days=89)
    ).isoformat()
    assistant = next(
        item for item in body["by_feature"] if item["feature"] == "assistant"
    )
    assert assistant["calls"] == 3
    assert assistant["cost_yuan"] == 1.62
    # 上月最后一天的成本只进窗口，不进本月。
    assert body["month"]["cost_yuan"] == 0.24
    assert body["calibration"]["sample_count"] == 2
    intermediate = next(
        item
        for item in body["calibration"]["tiers"]
        if item["difficulty"] == "intermediate"
    )
    assert intermediate["answered"] == 1
    assert intermediate["actual_rate"] == 0.0

    empty = await harness.client.get(
        "/api/v1/admin/usage",
        headers=harness.admin_auth,
        params={"days": 30},
    )
    assert empty.status_code == 200
