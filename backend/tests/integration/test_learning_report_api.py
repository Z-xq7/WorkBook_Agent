"""学情看板 HTTP 集成测试。"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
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
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.mastery_models import (
    MasteryHistoryRecord,
    MasteryRecord,
)
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionRecord,
)
from app.infrastructure.wrong_review_models import WrongQuestionRecord
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "learning report integration password"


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
class ReportScope:
    today: date
    main: UUID
    other: UUID
    empty: UUID
    subject_a: UUID
    subject_b: UUID
    inactive_subject: UUID
    chains: dict[str, tuple[UUID, UUID, UUID]]


@dataclass(frozen=True)
class ReportHarness:
    client: httpx.AsyncClient
    app: Any
    scope: ReportScope
    auth: dict[str, dict[str, str]]


def beijing_datetime(day: date, hour: int, minute: int = 0) -> datetime:
    """把北京时间自然日时间点换算为 UTC，用于抹平日志时区差异。"""
    beijing = timezone(timedelta(hours=8))
    return datetime.combine(day, time(hour, minute), tzinfo=beijing).astimezone(UTC)


async def add_answer_chain(
    session: Any,
    *,
    user_id: UUID,
    subject_id: UUID,
    created_at: datetime,
    is_correct: bool,
    difficulty: str,
    snapshot_self: str | None,
    is_review: bool = False,
) -> tuple[UUID, UUID, UUID]:
    question_id = uuid4()
    exercise_id = uuid4()
    item_id = uuid4()
    answer_id = uuid4()
    stem = f"学情看板集成测试题目 {question_id.hex[:10]}"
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
            self_assessed_difficulty=difficulty,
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
    snapshot: dict[str, object] = {}
    if snapshot_self is not None:
        snapshot["self_assessed_difficulty"] = snapshot_self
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
            id=answer_id,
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
            is_review=is_review,
            duration_ms=None,
            created_at=created_at,
        )
    )
    await session.flush()
    return question_id, item_id, answer_id


def add_wrong(
    session: Any,
    *,
    user_id: UUID,
    chain: tuple[UUID, UUID, UUID],
    status: str,
    at: datetime,
) -> None:
    question_id, item_id, answer_id = chain
    session.add(
        WrongQuestionRecord(
            id=uuid4(),
            user_id=user_id,
            question_id=question_id,
            last_exercise_item_id=item_id,
            last_answer_record_id=answer_id,
            wrong_count=1,
            error_cause=None,
            interval_round=1,
            consecutive_correct=0,
            status=status,
            is_favorite=False,
            last_wrong_at=at,
            created_at=at,
            updated_at=at,
        )
    )


async def _sign_in(client: httpx.AsyncClient, login: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _date_at(today: date, days_ago: int) -> date:
    return today - timedelta(days=days_ago)


@pytest.fixture
async def report_api(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[ReportHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(update={"database_url": test_database_url})
    app = create_app(settings)
    today = beijing_today()
    main, other, empty = uuid4(), uuid4(), uuid4()
    subject_a, subject_b, inactive_subject = uuid4(), uuid4(), uuid4()
    password_hash = PasswordHasher().hash(PASSWORD)
    chains: dict[str, tuple[UUID, UUID, UUID]] = {}
    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=main,
                    login="report-main@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                UserRecord(
                    id=other,
                    login="report-other@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                UserRecord(
                    id=empty,
                    login="report-empty@example.com",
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
                    id=subject_a,
                    code="report-python",
                    name="学情测试课程",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
                SubjectRecord(
                    id=subject_b,
                    code="report-data",
                    name="学情第二课程",
                    description=None,
                    sort_order=1,
                    is_active=True,
                ),
                SubjectRecord(
                    id=inactive_subject,
                    code="report-inactive",
                    name="学情停用课程",
                    description=None,
                    sort_order=2,
                    is_active=False,
                ),
            ]
        )
        await session.flush()

        # 主用户：跨北京日期、跨课程、含复习与快照缺失/非法回退的九条作答。
        chains["a1"] = await add_answer_chain(
            session,
            user_id=main,
            subject_id=subject_a,
            created_at=beijing_datetime(_date_at(today, 2), 9),
            is_correct=True,
            difficulty="basic",
            snapshot_self="basic",
        )
        chains["a2"] = await add_answer_chain(
            session,
            user_id=main,
            subject_id=subject_a,
            created_at=beijing_datetime(_date_at(today, 2), 10),
            is_correct=False,
            difficulty="basic",
            snapshot_self="basic",
        )
        # 北京时间今天 00:30，UTC 仍是昨天 16:30，用于验证按北京时间分日。
        chains["a3"] = await add_answer_chain(
            session,
            user_id=main,
            subject_id=subject_a,
            created_at=beijing_datetime(today, 0, 30),
            is_correct=True,
            difficulty="intermediate",
            snapshot_self="intermediate",
        )
        # 北京时间昨天 23:59，UTC 是昨天 15:59，与前一条只差半小时且 UTC 同日。
        chains["a4"] = await add_answer_chain(
            session,
            user_id=main,
            subject_id=subject_a,
            created_at=beijing_datetime(_date_at(today, 1), 23, 59),
            is_correct=False,
            difficulty="intermediate",
            snapshot_self=None,
        )
        chains["a5"] = await add_answer_chain(
            session,
            user_id=main,
            subject_id=subject_a,
            created_at=beijing_datetime(_date_at(today, 40), 12),
            is_correct=True,
            difficulty="advanced",
            snapshot_self="advanced",
        )
        chains["a6"] = await add_answer_chain(
            session,
            user_id=main,
            subject_id=subject_a,
            created_at=beijing_datetime(_date_at(today, 10), 8),
            is_correct=True,
            difficulty="advanced",
            snapshot_self="expert",
        )
        chains["a7"] = await add_answer_chain(
            session,
            user_id=main,
            subject_id=subject_a,
            created_at=beijing_datetime(_date_at(today, 3), 14),
            is_correct=False,
            difficulty="basic",
            snapshot_self="basic",
            is_review=True,
        )
        chains["a8"] = await add_answer_chain(
            session,
            user_id=main,
            subject_id=subject_b,
            created_at=beijing_datetime(today, 11),
            is_correct=True,
            difficulty="intermediate",
            snapshot_self="intermediate",
        )
        chains["a9"] = await add_answer_chain(
            session,
            user_id=main,
            subject_id=subject_b,
            created_at=beijing_datetime(_date_at(today, 15), 9),
            is_correct=False,
            difficulty="basic",
            snapshot_self="basic",
        )
        # 错题：主用户 8 条（待复习 3 / 已掌握 4 / 已移除 1），跨两门课程。
        wrong_statuses = {
            "a1": "active",
            "a2": "active",
            "a3": "mastered",
            "a4": "mastered",
            "a5": "mastered",
            "a6": "removed",
            "a8": "mastered",
            "a9": "active",
        }
        for key, status in wrong_statuses.items():
            add_wrong(
                session,
                user_id=main,
                chain=chains[key],
                status=status,
                at=beijing_datetime(_date_at(today, 1), 8),
            )
        # 周报对比：主用户两个考点的掌握度历史（窗口前基线 + 窗口内变化）。
        chapter_id = uuid4()
        kp_for = uuid4()
        kp_fn = uuid4()
        session.add(
            ChapterRecord(
                id=chapter_id,
                subject_id=subject_a,
                code="report-chapter",
                name="周报章节",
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
                    subject_id=subject_a,
                    chapter_id=chapter_id,
                    code="report.loops",
                    name="for 循环",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand"],
                    sort_order=0,
                    is_active=True,
                ),
                KnowledgePointRecord(
                    id=kp_fn,
                    subject_id=subject_a,
                    chapter_id=chapter_id,
                    code="report.func",
                    name="函数定义",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand"],
                    sort_order=1,
                    is_active=True,
                ),
            ]
        )
        await session.flush()

        def history_row(
            *,
            answer_id: UUID,
            kp_id: UUID,
            before: str,
            after: str,
            at: str,
        ) -> MasteryHistoryRecord:
            return MasteryHistoryRecord(
                id=uuid4(),
                user_id=main,
                knowledge_point_id=kp_id,
                bloom_level="understand",
                answer_record_id=answer_id,
                before_value=Decimal(before),
                after_value=Decimal(after),
                window_rate=Decimal(after),
                params_snapshot={},
                created_at=beijing_datetime(
                    today - timedelta(days=int(at)), 12
                ),
            )

        session.add_all(
            [
                history_row(
                    answer_id=chains["a1"][2],
                    kp_id=kp_for,
                    before="0.6",
                    after="0.7",
                    at="20",
                ),
                history_row(
                    answer_id=chains["a2"][2],
                    kp_id=kp_for,
                    before="0.7",
                    after="0.5",
                    at="2",
                ),
                history_row(
                    answer_id=chains["a4"][2],
                    kp_id=kp_fn,
                    before="0.4",
                    after="0.5",
                    at="20",
                ),
                history_row(
                    answer_id=chains["a3"][2],
                    kp_id=kp_fn,
                    before="0.5",
                    after="0.8",
                    at="0",
                ),
            ]
        )
        session.add_all(
            [
                MasteryRecord(
                    id=uuid4(),
                    user_id=main,
                    knowledge_point_id=kp_for,
                    bloom_level="understand",
                    value=Decimal("0.5"),
                    window_rate=Decimal("0.5"),
                    version=1,
                    updated_at=beijing_datetime(today, 9),
                ),
                MasteryRecord(
                    id=uuid4(),
                    user_id=main,
                    knowledge_point_id=kp_fn,
                    bloom_level="understand",
                    value=Decimal("0.8"),
                    window_rate=Decimal("0.8"),
                    version=1,
                    updated_at=beijing_datetime(today, 9),
                ),
            ]
        )
        await session.flush()

        # 其他用户：5 条课程 A 的作答与待复习错题，用于数据隔离。
        for _ in range(5):
            other_chain = await add_answer_chain(
                session,
                user_id=other,
                subject_id=subject_a,
                created_at=beijing_datetime(today, 9),
                is_correct=False,
                difficulty="basic",
                snapshot_self="basic",
            )
            add_wrong(
                session,
                user_id=other,
                chain=other_chain,
                status="active",
                at=beijing_datetime(today, 9),
            )
        await session.commit()

    scope = ReportScope(
        today=today,
        main=main,
        other=other,
        empty=empty,
        subject_a=subject_a,
        subject_b=subject_b,
        inactive_subject=inactive_subject,
        chains=chains,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        auth = {
            "main": await _sign_in(client, "report-main@example.com"),
            "other": await _sign_in(client, "report-other@example.com"),
            "empty": await _sign_in(client, "report-empty@example.com"),
        }
        yield ReportHarness(client=client, app=app, scope=scope, auth=auth)
    await app.state.engine.dispose()


async def _report(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    *,
    days: int | None = None,
    subject_id: UUID | None = None,
) -> dict[str, Any]:
    params: dict[str, str] = {}
    if days is not None:
        params["days"] = str(days)
    if subject_id is not None:
        params["subject_id"] = str(subject_id)
    response = await client.get(
        "/api/v1/mastery/report", headers=auth, params=params
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _activity(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    *,
    subject_id: UUID | None = None,
) -> dict[str, Any]:
    params: dict[str, str] = {}
    if subject_id is not None:
        params["subject_id"] = str(subject_id)
    response = await client.get(
        "/api/v1/mastery/activity", headers=auth, params=params
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.asyncio
async def test_report_requires_auth_and_validates_query(report_api: ReportHarness) -> None:
    client = report_api.client
    anonymous = await client.get("/api/v1/mastery/report")
    assert anonymous.status_code == 401

    auth = report_api.auth["main"]
    for value in ("14", "0", "abc"):
        invalid_days = await client.get(
            "/api/v1/mastery/report", headers=auth, params={"days": value}
        )
        assert invalid_days.status_code == 422, value

    invalid_subject = await client.get(
        "/api/v1/mastery/report",
        headers=auth,
        params={"subject_id": "not-a-uuid"},
    )
    assert invalid_subject.status_code == 422

    unknown_subject = await client.get(
        "/api/v1/mastery/report",
        headers=auth,
        params={"subject_id": str(uuid4())},
    )
    assert unknown_subject.status_code == 404
    assert unknown_subject.json()["code"] == "SUBJECT_NOT_FOUND"


@pytest.mark.asyncio
async def test_report_empty_user_returns_zero_structure(report_api: ReportHarness) -> None:
    payload = await _report(
        report_api.client,
        report_api.auth["empty"],
        days=7,
    )
    scope = payload["scope"]
    assert scope["days"] == 7
    assert scope["subject"] is None
    start = date.fromisoformat(scope["window_start"])
    end = date.fromisoformat(scope["window_end"])
    assert end == report_api.scope.today
    assert start == end - timedelta(days=6)

    assert payload["summary"] == {
        "practice_days": 0,
        "total_answered": 0,
        "overall_correct_rate": None,
        "window_answered": 0,
        "window_correct_rate": None,
        "today_answered": 0,
        "streak_days": 0,
    }
    points = payload["trend"]["points"]
    assert len(points) == 7
    assert points[0]["date"] == start.isoformat()
    assert points[-1]["date"] == end.isoformat()
    assert all(
        point == {
            "date": point["date"],
            "answered": 0,
            "correct": 0,
            "correct_rate": None,
        }
        for point in points
    )
    assert payload["wrong_digestion"] == {
        "active": 0,
        "mastered": 0,
        "removed": 0,
        "total": 0,
        "rate": None,
    }
    calibration = payload["difficulty_calibration"]
    assert calibration["sample_count"] == 0
    assert calibration["mean_abs_deviation"] is None
    assert [tier["difficulty"] for tier in calibration["tiers"]] == [
        "basic",
        "intermediate",
        "advanced",
    ]
    assert [tier["label"] for tier in calibration["tiers"]] == ["基础", "提高", "进阶"]
    assert [tier["target_rate"] for tier in calibration["tiers"]] == [0.85, 0.65, 0.45]
    assert all(
        tier["actual_rate"] is None
        and tier["deviation"] is None
        and tier["answered"] == 0
        for tier in calibration["tiers"]
    )


@pytest.mark.asyncio
async def test_report_aggregates_metrics_filters_and_isolation(
    report_api: ReportHarness,
) -> None:
    client = report_api.client
    scope = report_api.scope
    main_auth = report_api.auth["main"]
    today = scope.today

    payload = await _report(client, main_auth, days=30)
    assert payload["scope"] == {
        "days": 30,
        "window_start": (_date_at(today, 29)).isoformat(),
        "window_end": today.isoformat(),
        "subject": None,
    }
    # 九条作答、五个正确，覆盖七个不同北京时间日期；今天 2 条，连续打卡覆盖 T-3 至今天。
    assert payload["summary"] == {
        "practice_days": 7,
        "total_answered": 9,
        "overall_correct_rate": 0.556,
        "window_answered": 8,
        "window_correct_rate": 0.5,
        "today_answered": 2,
        "streak_days": 4,
    }

    points = payload["trend"]["points"]
    assert len(points) == 30
    assert points[0]["date"] == _date_at(today, 29).isoformat()
    assert points[-1]["date"] == today.isoformat()
    by_date = {point["date"]: point for point in points}
    # 窗口外的 T-40 作答不进趋势与窗口指标，但计入累计。
    assert _date_at(today, 40).isoformat() not in by_date
    assert by_date[_date_at(today, 15).isoformat()] == {
        "date": _date_at(today, 15).isoformat(),
        "answered": 1,
        "correct": 0,
        "correct_rate": 0.0,
    }
    assert by_date[_date_at(today, 10).isoformat()] == {
        "date": _date_at(today, 10).isoformat(),
        "answered": 1,
        "correct": 1,
        "correct_rate": 1.0,
    }
    assert by_date[_date_at(today, 3).isoformat()] == {
        "date": _date_at(today, 3).isoformat(),
        "answered": 1,
        "correct": 0,
        "correct_rate": 0.0,
    }
    assert by_date[_date_at(today, 2).isoformat()] == {
        "date": _date_at(today, 2).isoformat(),
        "answered": 2,
        "correct": 1,
        "correct_rate": 0.5,
    }
    # 北京时间今天 00:30 与 11:00 的两条都归入今天；昨天 23:59 归入昨天。
    assert by_date[_date_at(today, 1).isoformat()] == {
        "date": _date_at(today, 1).isoformat(),
        "answered": 1,
        "correct": 0,
        "correct_rate": 0.0,
    }
    assert by_date[today.isoformat()] == {
        "date": today.isoformat(),
        "answered": 2,
        "correct": 2,
        "correct_rate": 1.0,
    }
    assert sum(point["answered"] for point in points) == 8

    assert payload["wrong_digestion"] == {
        "active": 3,
        "mastered": 4,
        "removed": 1,
        "total": 8,
        "rate": 0.571,
    }
    calibration = payload["difficulty_calibration"]
    assert calibration["sample_count"] == 9
    assert calibration["mean_abs_deviation"] == 0.394
    tiers = {tier["difficulty"]: tier for tier in calibration["tiers"]}
    assert tiers["basic"] == {
        "difficulty": "basic",
        "label": "基础",
        "target_rate": 0.85,
        "actual_rate": 0.25,
        "deviation": 0.6,
        "answered": 4,
    }
    assert tiers["intermediate"] == {
        "difficulty": "intermediate",
        "label": "提高",
        "target_rate": 0.65,
        "actual_rate": 0.667,
        "deviation": 0.017,
        "answered": 3,
    }
    assert tiers["advanced"] == {
        "difficulty": "advanced",
        "label": "进阶",
        "target_rate": 0.45,
        "actual_rate": 1.0,
        "deviation": 0.55,
        "answered": 2,
    }

    # 切换近 7 天：累计与错题、标定不受影响，仅窗口指标与趋势变化。
    week = await _report(client, main_auth, days=7)
    assert week["scope"]["days"] == 7
    assert week["scope"]["window_start"] == _date_at(today, 6).isoformat()
    assert week["summary"] == {
        "practice_days": 7,
        "total_answered": 9,
        "overall_correct_rate": 0.556,
        "window_answered": 6,
        "window_correct_rate": 0.5,
        "today_answered": 2,
        "streak_days": 4,
    }
    assert len(week["trend"]["points"]) == 7
    assert week["wrong_digestion"] == payload["wrong_digestion"]
    assert week["difficulty_calibration"] == calibration

    # 课程过滤：只统计课程 A。
    subject_a = await _report(client, main_auth, days=30, subject_id=scope.subject_a)
    assert subject_a["scope"]["subject"] == {
        "id": str(scope.subject_a),
        "name": "学情测试课程",
    }
    assert subject_a["summary"] == {
        "practice_days": 6,
        "total_answered": 7,
        "overall_correct_rate": 0.571,
        "window_answered": 6,
        "window_correct_rate": 0.5,
        "today_answered": 1,
        "streak_days": 4,
    }
    assert subject_a["wrong_digestion"] == {
        "active": 2,
        "mastered": 3,
        "removed": 1,
        "total": 6,
        "rate": 0.6,
    }
    calibration_a = subject_a["difficulty_calibration"]
    assert calibration_a["sample_count"] == 7
    assert calibration_a["mean_abs_deviation"] == 0.421
    tiers_a = {tier["difficulty"]: tier for tier in calibration_a["tiers"]}
    assert tiers_a["basic"]["answered"] == 3
    assert tiers_a["basic"]["actual_rate"] == 0.333
    assert tiers_a["basic"]["deviation"] == 0.517
    assert tiers_a["intermediate"]["answered"] == 2
    assert tiers_a["intermediate"]["actual_rate"] == 0.5
    assert tiers_a["intermediate"]["deviation"] == 0.15
    # 近 7 天课程 A：5 条作答、2 条正确。
    week_a = await _report(client, main_auth, days=7, subject_id=scope.subject_a)
    assert week_a["summary"]["window_answered"] == 5
    assert week_a["summary"]["window_correct_rate"] == 0.4
    assert week_a["summary"]["today_answered"] == 1
    assert week_a["summary"]["streak_days"] == 4

    # 其他用户只看到自己的 5 条作答与 5 条待复习错题。
    other = await _report(client, report_api.auth["other"], days=30)
    assert other["summary"]["total_answered"] == 5
    assert other["summary"]["overall_correct_rate"] == 0.0
    assert other["summary"]["practice_days"] == 1
    assert other["wrong_digestion"] == {
        "active": 5,
        "mastered": 0,
        "removed": 0,
        "total": 5,
        "rate": 0.0,
    }

    # 实时聚合：新增一条今天的作答后再次请求立即生效。
    async with report_api.app.state.session_factory() as session:
        await add_answer_chain(
            session,
            user_id=scope.main,
            subject_id=scope.subject_a,
            created_at=beijing_datetime(today, 12),
            is_correct=True,
            difficulty="basic",
            snapshot_self="basic",
        )
        await session.commit()
    updated = await _report(client, main_auth, days=7)
    assert updated["summary"]["total_answered"] == 10
    assert updated["summary"]["overall_correct_rate"] == 0.6
    assert updated["summary"]["practice_days"] == 7
    assert updated["summary"]["window_answered"] == 7
    assert updated["summary"]["window_correct_rate"] == 0.571
    assert updated["summary"]["today_answered"] == 3
    assert updated["summary"]["streak_days"] == 4
    today_point = updated["trend"]["points"][-1]
    assert today_point == {
        "date": today.isoformat(),
        "answered": 3,
        "correct": 3,
        "correct_rate": 1.0,
    }
    basic = updated["difficulty_calibration"]["tiers"][0]
    assert basic["answered"] == 5
    assert basic["actual_rate"] == 0.4
    assert updated["difficulty_calibration"]["sample_count"] == 10
    assert updated["difficulty_calibration"]["mean_abs_deviation"] == 0.34


@pytest.mark.asyncio
async def test_report_prefers_snapshot_self_difficulty_and_handles_edge_cases(
    report_api: ReportHarness,
) -> None:
    scope = report_api.scope
    today = scope.today
    async with report_api.app.state.session_factory() as session:
        # 其他用户新增一条“快照为进阶、记录难度为基础”的正确作答。
        await add_answer_chain(
            session,
            user_id=scope.other,
            subject_id=scope.subject_a,
            created_at=beijing_datetime(today, 10),
            is_correct=True,
            difficulty="basic",
            snapshot_self="advanced",
        )
        # 空用户仅有一条已手动移除的错题：消化率分母为 0，应返回 null。
        removed_chain = await add_answer_chain(
            session,
            user_id=scope.empty,
            subject_id=scope.subject_a,
            created_at=beijing_datetime(today, 9),
            is_correct=False,
            difficulty="basic",
            snapshot_self="basic",
        )
        add_wrong(
            session,
            user_id=scope.empty,
            chain=removed_chain,
            status="removed",
            at=beijing_datetime(today, 9),
        )
        await session.commit()

    # 省略 days 时默认近 30 天。
    other = await _report(report_api.client, report_api.auth["other"])
    assert other["scope"]["days"] == 30
    assert len(other["trend"]["points"]) == 30
    assert other["summary"]["total_answered"] == 6
    assert other["summary"]["overall_correct_rate"] == 0.167
    calibration = other["difficulty_calibration"]
    assert calibration["sample_count"] == 6
    tiers = {tier["difficulty"]: tier for tier in calibration["tiers"]}
    # 快照合法时优先于 answer_records.difficulty（basic）。
    assert tiers["basic"]["answered"] == 5
    assert tiers["basic"]["actual_rate"] == 0.0
    assert tiers["basic"]["deviation"] == 0.85
    assert tiers["advanced"]["answered"] == 1
    assert tiers["advanced"]["actual_rate"] == 1.0
    assert tiers["advanced"]["deviation"] == 0.55
    # (5 × 0.85 + 1 × 0.55) / 6 = 0.8
    assert calibration["mean_abs_deviation"] == 0.8

    empty_user = await _report(report_api.client, report_api.auth["empty"])
    assert empty_user["wrong_digestion"] == {
        "active": 0,
        "mastered": 0,
        "removed": 1,
        "total": 1,
        "rate": None,
    }

    # 停用课程仍可查询，且无作答时返回零值与空比率。
    inactive = await _report(
        report_api.client,
        report_api.auth["main"],
        subject_id=scope.inactive_subject,
    )
    assert inactive["scope"]["subject"] == {
        "id": str(scope.inactive_subject),
        "name": "学情停用课程",
    }
    assert inactive["summary"]["total_answered"] == 0
    assert inactive["summary"]["overall_correct_rate"] is None
    assert inactive["wrong_digestion"]["rate"] is None
    assert inactive["difficulty_calibration"]["mean_abs_deviation"] is None



@pytest.mark.asyncio
async def test_report_streak_starts_from_yesterday_when_today_not_answered(
    report_api: ReportHarness,
) -> None:
    scope = report_api.scope
    today = scope.today
    yesterday_user = uuid4()
    async with report_api.app.state.session_factory() as session:
        session.add(
            UserRecord(
                id=yesterday_user,
                login="report-yesterday@example.com",
                password_hash=PasswordHasher().hash(PASSWORD),
                role="student",
                status="active",
            )
        )
        await session.flush()
        # 昨天与前天有作答、今天没有；另在课程 B 有一条 20 天前的作答。
        await add_answer_chain(
            session,
            user_id=yesterday_user,
            subject_id=scope.subject_a,
            created_at=beijing_datetime(_date_at(today, 1), 21),
            is_correct=True,
            difficulty="basic",
            snapshot_self="basic",
        )
        await add_answer_chain(
            session,
            user_id=yesterday_user,
            subject_id=scope.subject_a,
            created_at=beijing_datetime(_date_at(today, 2), 8),
            is_correct=False,
            difficulty="basic",
            snapshot_self="basic",
        )
        await add_answer_chain(
            session,
            user_id=yesterday_user,
            subject_id=scope.subject_b,
            created_at=beijing_datetime(_date_at(today, 20), 8),
            is_correct=True,
            difficulty="basic",
            snapshot_self="basic",
        )
        await session.commit()

    auth = await _sign_in(report_api.client, "report-yesterday@example.com")
    all_subjects = await _report(report_api.client, auth, days=7)
    assert all_subjects["summary"] == {
        "practice_days": 3,
        "total_answered": 3,
        "overall_correct_rate": 0.667,
        "window_answered": 2,
        "window_correct_rate": 0.5,
        "today_answered": 0,
        "streak_days": 2,
    }
    subject_a = await _report(
        report_api.client,
        auth,
        days=7,
        subject_id=scope.subject_a,
    )
    assert subject_a["summary"]["today_answered"] == 0
    assert subject_a["summary"]["streak_days"] == 2
    subject_b = await _report(
        report_api.client,
        auth,
        days=7,
        subject_id=scope.subject_b,
    )
    assert subject_b["summary"]["today_answered"] == 0
    assert subject_b["summary"]["streak_days"] == 0


@pytest.mark.asyncio
async def test_report_weekly_comparison_and_mastery_moves(
    report_api: ReportHarness,
) -> None:
    today = report_api.scope.today
    payload = await _report(
        report_api.client, report_api.auth["main"], days=7
    )
    comparison = payload["comparison"]
    assert comparison["current"] == {
        "start": (today - timedelta(days=6)).isoformat(),
        "end": today.isoformat(),
        "answered": 6,
        "correct": 3,
        "correct_rate": 0.5,
        "active_days": 4,
    }
    assert comparison["previous"] == {
        "start": (today - timedelta(days=13)).isoformat(),
        "end": (today - timedelta(days=7)).isoformat(),
        "answered": 1,
        "correct": 1,
        "correct_rate": 1.0,
        "active_days": 1,
    }
    assert comparison["mastery_delta"] == 0.05
    assert comparison["weak_points"]["entered"] == [
        {
            "kp_code": "report.loops",
            "kp_name": "for 循环",
            "before": 0.7,
            "after": 0.5,
        }
    ]
    assert comparison["weak_points"]["exited"] == [
        {
            "kp_code": "report.func",
            "kp_name": "函数定义",
            "before": 0.5,
            "after": 0.8,
        }
    ]

    subject_b = await _report(
        report_api.client,
        report_api.auth["main"],
        days=7,
        subject_id=report_api.scope.subject_b,
    )
    scoped = subject_b["comparison"]
    assert scoped["current"]["answered"] == 1
    assert scoped["current"]["correct"] == 1
    assert scoped["current"]["active_days"] == 1
    assert scoped["previous"]["answered"] == 0
    assert scoped["previous"]["correct_rate"] is None
    assert scoped["mastery_delta"] is None
    assert scoped["weak_points"] == {"entered": [], "exited": []}


@pytest.mark.asyncio
async def test_report_empty_user_comparison_defaults(
    report_api: ReportHarness,
) -> None:
    payload = await _report(
        report_api.client, report_api.auth["empty"], days=7
    )
    comparison = payload["comparison"]
    today = report_api.scope.today
    assert comparison["current"] == {
        "start": (today - timedelta(days=6)).isoformat(),
        "end": today.isoformat(),
        "answered": 0,
        "correct": 0,
        "correct_rate": None,
        "active_days": 0,
    }
    assert comparison["previous"]["answered"] == 0
    assert comparison["previous"]["correct_rate"] is None
    assert comparison["mastery_delta"] is None
    assert comparison["weak_points"] == {"entered": [], "exited": []}


@pytest.mark.asyncio
async def test_activity_calendar_fills_year_and_supports_subject_filter(
    report_api: ReportHarness,
) -> None:
    today = report_api.scope.today
    payload = await _activity(report_api.client, report_api.auth["main"])
    assert payload["start"] == (today - timedelta(days=364)).isoformat()
    assert payload["end"] == today.isoformat()
    days = payload["days"]
    assert len(days) == 365
    assert days[0]["date"] == (today - timedelta(days=364)).isoformat()
    assert days[-1]["date"] == today.isoformat()
    by_date = {item["date"]: item["answered"] for item in days}
    assert by_date[today.isoformat()] == 2
    assert by_date[(today - timedelta(days=1)).isoformat()] == 1
    assert by_date[(today - timedelta(days=2)).isoformat()] == 2
    assert by_date[(today - timedelta(days=3)).isoformat()] == 1
    assert by_date[(today - timedelta(days=4)).isoformat()] == 0
    assert payload["total_answered"] == 9
    assert payload["active_days"] == 7
    assert payload["streak_days"] == 4
    # 每个格子同时给出当日正确率；无作答日期为 null。
    rates = {item["date"]: item["correct_rate"] for item in days}
    assert rates[today.isoformat()] == 1.0
    assert rates[(today - timedelta(days=1)).isoformat()] == 0.0
    assert rates[(today - timedelta(days=2)).isoformat()] == 0.5
    assert rates[(today - timedelta(days=3)).isoformat()] == 0.0
    assert rates[(today - timedelta(days=4)).isoformat()] is None

    subject_a = await _activity(
        report_api.client,
        report_api.auth["main"],
        subject_id=report_api.scope.subject_a,
    )
    assert subject_a["total_answered"] == 7
    assert subject_a["active_days"] == 6
    assert subject_a["streak_days"] == 4

    empty = await _activity(report_api.client, report_api.auth["empty"])
    assert len(empty["days"]) == 365
    assert empty["total_answered"] == 0
    assert empty["active_days"] == 0
    assert empty["streak_days"] == 0

    anonymous = await report_api.client.get("/api/v1/mastery/activity")
    assert anonymous.status_code == 401
    unknown = await report_api.client.get(
        "/api/v1/mastery/activity",
        headers=report_api.auth["main"],
        params={"subject_id": str(uuid4())},
    )
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "SUBJECT_NOT_FOUND"
    invalid = await report_api.client.get(
        "/api/v1/mastery/activity",
        headers=report_api.auth["main"],
        params={"subject_id": "not-a-uuid"},
    )
    assert invalid.status_code == 422


@pytest.mark.asyncio
async def test_exercise_history_filters_by_beijing_answer_date(
    report_api: ReportHarness,
) -> None:
    today = report_api.scope.today
    headers = report_api.auth["main"]

    async def history(params: dict[str, str]) -> httpx.Response:
        return await report_api.client.get(
            "/api/v1/exercises",
            headers=headers,
            params=params,
        )

    today_response = await history({"date": today.isoformat()})
    assert today_response.status_code == 200
    today_payload = today_response.json()
    assert today_payload["total"] == 2
    assert {item["subject"]["id"] for item in today_payload["items"]} == {
        str(report_api.scope.subject_a),
        str(report_api.scope.subject_b),
    }

    earlier = await history(
        {"date": (today - timedelta(days=2)).isoformat()}
    )
    assert earlier.status_code == 200
    assert earlier.json()["total"] == 2

    empty_day = await history(
        {"date": (today - timedelta(days=4)).isoformat()}
    )
    assert empty_day.status_code == 200
    assert empty_day.json()["items"] == []
    assert empty_day.json()["total"] == 0

    combined = await history(
        {"date": today.isoformat(), "status": "abandoned"}
    )
    assert combined.status_code == 200
    assert combined.json()["total"] == 0

    empty_user = await report_api.client.get(
        "/api/v1/exercises",
        headers=report_api.auth["empty"],
        params={"date": today.isoformat()},
    )
    assert empty_user.status_code == 200
    assert empty_user.json()["total"] == 0

    invalid = await history({"date": "2026-13-40"})
    assert invalid.status_code == 422
    anonymous = await report_api.client.get(
        "/api/v1/exercises", params={"date": today.isoformat()}
    )
    assert anonymous.status_code == 401
