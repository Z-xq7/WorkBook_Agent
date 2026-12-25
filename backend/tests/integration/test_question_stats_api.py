"""管理员题库质量统计 HTTP 集成测试。"""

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

from app.core.config import Settings
from app.core.security import PasswordHasher
from app.infrastructure.db import UserRecord
from app.infrastructure.knowledge_models import (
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
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "stats integration password"
ENCRYPTION_KEY = "stats-integration-encryption-key-32b"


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
class StatsScope:
    users: dict[str, UUID]
    subject: UUID
    sort_subject: UUID
    empty_subject: UUID
    kps: dict[str, UUID]
    kp_sort: UUID
    kp_other: UUID
    questions: dict[str, UUID]
    sort_questions: dict[int, UUID]
    exercise: UUID


@dataclass(frozen=True)
class StatsHarness:
    client: httpx.AsyncClient
    app: object
    scope: StatsScope
    admin_auth: dict[str, str]
    student_auth: dict[str, dict[str, str]]


def _options() -> list[dict[str, str]]:
    return [
        {"key": "A", "text": "选项 A"},
        {"key": "B", "text": "选项 B"},
    ]


def _question_fields(stem: str) -> dict[str, object]:
    return {
        "type": "single_choice",
        "stem": stem,
        "normalized_stem_hash": hashlib.sha256(stem.encode("utf-8")).hexdigest(),
        "options": _options(),
        "answer": {"correct_keys": ["A"]},
        "analysis": "统计测试解析",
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


def _at(day: int, month: int, hour: int = 9) -> datetime:
    return datetime(2026, month, day, hour, 0, tzinfo=UTC)


@pytest.fixture
async def stats_api(
    empty_test_database: None,
    test_database_url: str,
    tmp_path: Path,
) -> AsyncIterator[StatsHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={
            "database_url": test_database_url,
            "storage_root": tmp_path / "storage",
            "llm_provider": "deterministic_fake",
            "embedding_provider": "deterministic_fake",
            "model_settings_encryption_key": None,
            "jwt_secret": ENCRYPTION_KEY,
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
    sort_subject = UUID(int=2001)
    empty_subject = UUID(int=3001)
    funcs_chapter = uuid4()
    loops_chapter = uuid4()
    sort_chapter = UUID(int=2002)
    kps = {
        "func": uuid4(),
        "func_b": uuid4(),
        "loop_while": uuid4(),
        "loop_for": uuid4(),
        "empty": uuid4(),
    }
    kp_sort = UUID(int=2003)
    kp_other = uuid4()
    questions = {
        "active_for": uuid4(),
        "auto_private": uuid4(),
        "auto_private2": uuid4(),
        "active_func": uuid4(),
        "suspended": uuid4(),
        "active_pending": uuid4(),
        "auto_private3": uuid4(),
        "auto_public": uuid4(),
        "generating": uuid4(),
        "discarded": uuid4(),
        "deleted": uuid4(),
    }
    sort_questions = {index: UUID(int=1000 + index) for index in range(1, 13)}
    exercise = uuid4()
    now = datetime(2026, 1, 1, tzinfo=UTC)
    password_hash = PasswordHasher().hash(PASSWORD)

    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=users["admin"],
                    login="stats-admin@example.com",
                    password_hash=password_hash,
                    role="admin",
                    status="active",
                ),
                *[
                    UserRecord(
                        id=users[key],
                        login=f"stats-{key}@example.com",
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
                    code="stats-python",
                    name="统计测试课程",
                    description=None,
                    sort_order=2,
                    is_active=True,
                ),
                SubjectRecord(
                    id=sort_subject,
                    code="stats-sort",
                    name="反馈排序课程",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
                SubjectRecord(
                    id=empty_subject,
                    code="stats-empty",
                    name="停用空课程",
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
                    id=loops_chapter,
                    subject_id=subject,
                    code="loops",
                    name="循环结构",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
                ChapterRecord(
                    id=funcs_chapter,
                    subject_id=subject,
                    code="funcs",
                    name="函数基础",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
                ChapterRecord(
                    id=sort_chapter,
                    subject_id=sort_subject,
                    code="sort",
                    name="排序章节",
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
                    id=kps["func"],
                    subject_id=subject,
                    chapter_id=funcs_chapter,
                    code="funcs.def",
                    name="函数定义",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand"],
                    sort_order=0,
                    is_active=True,
                ),
                KnowledgePointRecord(
                    id=kps["func_b"],
                    subject_id=subject,
                    chapter_id=funcs_chapter,
                    code="funcs.arg",
                    name="函数参数",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand"],
                    sort_order=0,
                    is_active=False,
                ),
                KnowledgePointRecord(
                    id=kps["loop_while"],
                    subject_id=subject,
                    chapter_id=loops_chapter,
                    code="loops.while",
                    name="while 循环",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand"],
                    sort_order=0,
                    is_active=True,
                ),
                KnowledgePointRecord(
                    id=kps["loop_for"],
                    subject_id=subject,
                    chapter_id=loops_chapter,
                    code="loops.for",
                    name="for 循环",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand"],
                    sort_order=1,
                    is_active=True,
                ),
                KnowledgePointRecord(
                    id=kps["empty"],
                    subject_id=subject,
                    chapter_id=loops_chapter,
                    code="loops.empty",
                    name="空考点",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand"],
                    sort_order=2,
                    is_active=True,
                ),
                KnowledgePointRecord(
                    id=kp_sort,
                    subject_id=sort_subject,
                    chapter_id=sort_chapter,
                    code="sort.kp",
                    name="排序考点",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand"],
                    sort_order=0,
                    is_active=True,
                ),
                KnowledgePointRecord(
                    id=kp_other,
                    subject_id=sort_subject,
                    chapter_id=sort_chapter,
                    code="sort.kp.other",
                    name="其他考点",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=["understand"],
                    sort_order=1,
                    is_active=True,
                ),
            ]
        )
        await session.flush()

        # 主课程 A：7 道有效题 + 生成中/已废弃/已删除各 1 道。
        question_specs = {
            "active_for": ("active", "public", "active", "basic", "ai", None),
            "auto_private": (
                "auto_passed",
                "private",
                "basic",
                "intermediate",
                "human",
                None,
            ),
            "auto_private2": (
                "auto_passed",
                "private",
                "basic",
                "basic",
                "ai",
                None,
            ),
            "active_func": (
                "active",
                "public",
                "basic",
                "advanced",
                "import",
                None,
            ),
            "suspended": (
                "suspended",
                "private",
                "basic",
                "basic",
                "ai",
                ("active", "public"),
            ),
            "active_pending": (
                "active",
                "public",
                "basic",
                "intermediate",
                "ai",
                None,
            ),
            "auto_private3": (
                "auto_passed",
                "private",
                "basic",
                "basic",
                "ai",
                None,
            ),
            "auto_public": (
                "auto_passed",
                "public",
                "basic",
                "basic",
                "ai",
                None,
            ),
            "generating": (
                "generating",
                "private",
                "basic",
                "basic",
                "ai",
                None,
            ),
            "discarded": (
                "discarded",
                "private",
                "basic",
                "basic",
                "ai",
                ("active", "public"),
            ),
            "deleted": (
                "active",
                "public",
                "basic",
                "basic",
                "ai",
                None,
            ),
        }
        for key, question_id in questions.items():
            status, visibility, _unused, difficulty, source, previous = (
                question_specs[key]
            )
            fields = _question_fields(f"统计题 {key}")
            fields["difficulty"] = difficulty
            fields["source"] = source
            fields["is_deleted"] = key == "deleted"
            session.add(
                QuestionRecord(
                    id=question_id,
                    subject_id=subject,
                    status=status,
                    visibility=visibility,
                    previous_status=previous[0] if previous else None,
                    previous_visibility=previous[1] if previous else None,
                    owner_id=users["admin"],
                    created_by=users["admin"],
                    created_at=now,
                    updated_at=now,
                    **fields,
                )
            )
        await session.flush()

        primary_links = {
            "active_for": "loop_for",
            "auto_private": "func",
            "auto_private2": "func",
            "active_func": "func",
            "suspended": "loop_for",
            "active_pending": "func_b",
            "auto_private3": "func",
            "auto_public": "func",
            "generating": "loop_for",
            "discarded": "loop_for",
            "deleted": "loop_for",
        }
        for question_key, point_key in primary_links.items():
            session.add(
                QuestionKnowledgePointRecord(
                    question_id=questions[question_key],
                    knowledge_point_id=kps[point_key],
                    subject_id=subject,
                    is_primary=True,
                )
            )
        session.add_all(
            [
                QuestionKnowledgePointRecord(
                    question_id=questions["active_for"],
                    knowledge_point_id=kps["loop_while"],
                    subject_id=subject,
                    is_primary=False,
                ),
                QuestionKnowledgePointRecord(
                    question_id=questions["active_func"],
                    knowledge_point_id=kps["loop_for"],
                    subject_id=subject,
                    is_primary=False,
                ),
            ]
        )

        # 排序课程 B：12 道有效题，每题至少 1 条反馈，用于 Top 10 与并列排序。
        long_stem = "  " + "长" * 85 + "  "
        for index, question_id in sort_questions.items():
            stem = long_stem if index == 1 else f"排序题 {index}"
            session.add(
                QuestionRecord(
                    id=question_id,
                    subject_id=sort_subject,
                    status="active",
                    visibility="public",
                    owner_id=users["admin"],
                    created_by=users["admin"],
                    created_at=now,
                    updated_at=now,
                    **_question_fields(stem),
                )
            )
        await session.flush()
        for question_id in sort_questions.values():
            session.add(
                QuestionKnowledgePointRecord(
                    question_id=question_id,
                    knowledge_point_id=kp_sort,
                    subject_id=sort_subject,
                    is_primary=True,
                )
            )
        await session.flush()

        def add_feedback(
            question_id: UUID,
            user_key: str,
            feedback_type: str,
            status: str,
            created_at: datetime,
        ) -> None:
            adopted = status == "adopted"
            session.add(
                QuestionFeedbackRecord(
                    id=uuid4(),
                    question_id=question_id,
                    user_id=users[user_key],
                    exercise_id=None,
                    feedback_type=feedback_type,
                    description="补充说明" if feedback_type == "other" else None,
                    status=status,
                    resolution_kind="question_edit" if adopted else None,
                    resolution_note=None,
                    resolved_by=users["admin"] if status != "pending" else None,
                    resolved_at=created_at if status != "pending" else None,
                    read_at=None,
                    created_at=created_at,
                )
            )

        add_feedback(
            questions["active_for"], "s1", "wrong_answer", "pending", _at(5, 1)
        )
        add_feedback(
            questions["active_for"],
            "s1",
            "ambiguous_stem",
            "adopted",
            _at(4, 1),
        )
        add_feedback(
            questions["active_for"], "s2", "wrong_answer", "rejected", _at(3, 1)
        )
        add_feedback(
            questions["active_func"], "s1", "other", "rejected", _at(4, 1)
        )
        add_feedback(
            questions["suspended"], "s1", "wrong_answer", "adopted", _at(3, 1)
        )
        add_feedback(
            questions["suspended"],
            "s2",
            "wrong_answer",
            "pending",
            _at(2, 1, 10),
        )
        add_feedback(
            questions["active_pending"], "s1", "wrong_answer", "pending", _at(2, 1)
        )
        add_feedback(
            questions["discarded"], "s1", "wrong_answer", "pending", _at(6, 1)
        )
        add_feedback(
            questions["deleted"], "s1", "wrong_answer", "pending", _at(1, 1)
        )
        add_feedback(
            questions["deleted"],
            "s2",
            "ambiguous_stem",
            "rejected",
            _at(1, 1),
        )

        sort_latest = {
            1: _at(10, 2),
            2: _at(9, 2),
            3: _at(8, 2),
            4: _at(7, 2),
            5: _at(6, 2),
            6: _at(5, 2),
            7: _at(5, 2),
            8: _at(4, 2),
            9: _at(3, 2),
            10: _at(2, 2),
            11: _at(2, 2),
            12: _at(31, 1),
        }
        sort_feedbacks = {
            1: [
                ("s1", "wrong_answer", "pending"),
                ("s2", "wrong_answer", "rejected"),
                ("s1", "ambiguous_stem", "adopted"),
                ("s2", "ambiguous_stem", "rejected"),
                ("s1", "other", "rejected"),
            ],
            2: [
                ("s1", "duplicate", "rejected"),
                ("s2", "duplicate", "rejected"),
                ("s1", "wrong_knowledge_point", "adopted"),
                ("s2", "wrong_knowledge_point", "rejected"),
            ],
            3: [
                ("s1", "wrong_answer", "rejected"),
                ("s2", "wrong_answer", "rejected"),
                ("s3", "wrong_answer", "adopted"),
            ],
            4: [
                ("s1", "wrong_answer", "rejected"),
                ("s2", "wrong_answer", "rejected"),
            ],
            5: [
                ("s1", "wrong_answer", "rejected"),
                ("s2", "wrong_answer", "rejected"),
            ],
        }
        for index in range(1, 13):
            entries = sort_feedbacks.get(
                index, [("s1", "wrong_answer", "rejected")]
            )
            for user_key, feedback_type, status in entries:
                add_feedback(
                    sort_questions[index],
                    user_key,
                    feedback_type,
                    status,
                    sort_latest[index],
                )

        item_questions = [
            "active_for",
            "auto_private",
            "auto_private2",
            "active_func",
            "suspended",
            "active_pending",
            "auto_private3",
            "auto_public",
        ]
        session.add(
            ExerciseRecord(
                id=exercise,
                user_id=users["s1"],
                subject_id=subject,
                source="generation",
                params_snapshot={},
                status="ongoing",
                total_count=len(item_questions),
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
        for seq, question_key in enumerate(item_questions, start=1):
            session.add(
                ExerciseItemRecord(
                    id=uuid4(),
                    exercise_id=exercise,
                    question_id=questions[question_key],
                    snapshot={
                        "type": "single_choice",
                        "stem": f"统计题 {question_key}",
                    },
                    seq=seq,
                    answer=None,
                    is_correct=None,
                    error_cause=None,
                    duration_ms=None,
                )
            )
        await session.commit()

    scope = StatsScope(
        users=users,
        subject=subject,
        sort_subject=sort_subject,
        empty_subject=empty_subject,
        kps=kps,
        kp_sort=kp_sort,
        kp_other=kp_other,
        questions=questions,
        sort_questions=sort_questions,
        exercise=exercise,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        admin_auth = await _sign_in(client, "stats-admin@example.com")
        student_auth = {
            key: await _sign_in(client, f"stats-{key}@example.com")
            for key in ("s1", "s2", "s3", "s4")
        }
        yield StatsHarness(
            client=client,
            app=app,
            scope=scope,
            admin_auth=admin_auth,
            student_auth=student_auth,
        )
    await app.state.engine.dispose()


async def _stats(
    client: httpx.AsyncClient,
    auth: dict[str, str],
    subject_id: UUID,
) -> httpx.Response:
    return await client.get(
        "/api/v1/admin/question-stats",
        headers=auth,
        params={"subject_id": str(subject_id)},
    )


@pytest.mark.asyncio
async def test_stats_permissions_validation_and_unknown_subject(
    stats_api: StatsHarness,
) -> None:
    harness = stats_api
    client = harness.client
    subject_id = harness.scope.subject

    anonymous = await client.get(
        "/api/v1/admin/question-stats",
        params={"subject_id": str(subject_id)},
    )
    assert anonymous.status_code == 401

    forbidden = await _stats(
        client, harness.student_auth["s1"], subject_id
    )
    assert forbidden.status_code == 403

    missing = await client.get(
        "/api/v1/admin/question-stats", headers=harness.admin_auth
    )
    assert missing.status_code == 422

    malformed = await client.get(
        "/api/v1/admin/question-stats",
        headers=harness.admin_auth,
        params={"subject_id": "not-a-uuid"},
    )
    assert malformed.status_code == 422

    unknown = await _stats(client, harness.admin_auth, uuid4())
    assert unknown.status_code == 404
    body = unknown.json()
    assert body["code"] == "SUBJECT_NOT_FOUND"
    assert body["message"] == "课程不存在"


@pytest.mark.asyncio
async def test_stats_overview_and_distributions_for_subject(
    stats_api: StatsHarness,
) -> None:
    response = await _stats(
        stats_api.client, stats_api.admin_auth, stats_api.scope.subject
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["subject"] == {
        "id": str(stats_api.scope.subject),
        "code": "stats-python",
        "name": "统计测试课程",
        "is_active": True,
    }
    assert body["overview"] == {
        "pool_total": 8,
        "pending_public": 3,
        "revision_backlog": 3,
        "pending_feedback": 3,
    }
    assert body["status_distribution"] == [
        {"status": "generating", "label": "生成中", "count": 1},
        {"status": "auto_passed", "label": "待公共化", "count": 4},
        {"status": "active", "label": "公共可用", "count": 3},
        {"status": "suspended", "label": "已停用", "count": 1},
        {"status": "discarded", "label": "已废弃", "count": 1},
    ]
    assert body["difficulty_distribution"] == [
        {"difficulty": "basic", "label": "基础", "count": 5},
        {"difficulty": "intermediate", "label": "提高", "count": 2},
        {"difficulty": "advanced", "label": "进阶", "count": 1},
    ]
    assert body["source_distribution"] == [
        {"source": "ai", "label": "AI 生成", "count": 6},
        {"source": "human", "label": "人工录入", "count": 1},
        {"source": "import", "label": "导入", "count": 1},
    ]


@pytest.mark.asyncio
async def test_stats_knowledge_points_counts_and_order(
    stats_api: StatsHarness,
) -> None:
    response = await _stats(
        stats_api.client, stats_api.admin_auth, stats_api.scope.subject
    )
    assert response.status_code == 200, response.text
    points = response.json()["knowledge_points"]
    kps = stats_api.scope.kps
    assert [item["id"] for item in points] == [
        str(kps["func_b"]),
        str(kps["func"]),
        str(kps["loop_while"]),
        str(kps["loop_for"]),
        str(kps["empty"]),
    ]
    assert [item["chapter_name"] for item in points] == [
        "函数基础",
        "函数基础",
        "循环结构",
        "循环结构",
        "循环结构",
    ]
    assert [item["count"] for item in points] == [1, 5, 1, 3, 0]
    assert points[0]["is_active"] is False
    assert points[1]["is_active"] is True
    assert points[0]["code"] == "funcs.arg"
    assert points[1]["code"] == "funcs.def"
    assert all(
        item["id"] != str(stats_api.scope.kp_other) for item in points
    )


@pytest.mark.asyncio
async def test_stats_feedback_top_ordering_limit_and_types(
    stats_api: StatsHarness,
) -> None:
    harness = stats_api
    response = await _stats(
        harness.client, harness.admin_auth, harness.scope.sort_subject
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["overview"] == {
        "pool_total": 12,
        "pending_public": 0,
        "revision_backlog": 1,
        "pending_feedback": 1,
    }
    top = body["feedback_top"]
    questions = harness.scope.sort_questions
    assert [item["question_id"] for item in top] == [
        str(questions[index]) for index in range(1, 11)
    ]
    assert len(top) == 10

    first = top[0]
    assert first["stem_preview"] == "长" * 80 + "…"
    assert first["type"] == "single_choice"
    assert first["type_label"] == "单选题"
    assert first["status"] == "active"
    assert first["status_label"] == "公共可用"
    assert first["visibility"] == "public"
    assert first["feedback_count"] == 5
    assert first["pending_feedback_count"] == 1
    assert first["top_feedback_type"] == "wrong_answer"
    assert first["top_feedback_type_label"] == "答案错误"
    assert first["latest_feedback_at"].startswith("2026-02-10T09:00:00")

    assert top[1]["feedback_count"] == 4
    assert top[1]["top_feedback_type"] == "duplicate"
    assert top[1]["top_feedback_type_label"] == "与已做题重复"
    assert top[1]["stem_preview"] == "排序题 2"
    assert top[2]["feedback_count"] == 3
    assert top[3]["feedback_count"] == 2
    assert top[4]["feedback_count"] == 2
    assert top[3]["latest_feedback_at"] > top[4]["latest_feedback_at"]
    assert top[5]["feedback_count"] == 1
    assert top[6]["feedback_count"] == 1
    assert top[5]["latest_feedback_at"] == top[6]["latest_feedback_at"]
    assert top[5]["question_id"] < top[6]["question_id"]
    assert all(item["pending_feedback_count"] == 0 for item in top[1:])

    main_response = await _stats(
        harness.client, harness.admin_auth, harness.scope.subject
    )
    main_top = main_response.json()["feedback_top"]
    main_questions = harness.scope.questions
    assert [item["question_id"] for item in main_top] == [
        str(main_questions["active_for"]),
        str(main_questions["suspended"]),
        str(main_questions["active_func"]),
        str(main_questions["active_pending"]),
    ]
    active_for = main_top[0]
    assert active_for["feedback_count"] == 3
    assert active_for["pending_feedback_count"] == 1
    assert active_for["top_feedback_type"] == "wrong_answer"
    suspended = main_top[1]
    assert suspended["feedback_count"] == 2
    assert suspended["pending_feedback_count"] == 1
    assert suspended["top_feedback_type"] == "wrong_answer"
    assert suspended["status"] == "suspended"
    assert suspended["status_label"] == "已停用"
    assert suspended["visibility"] == "private"
    assert main_top[2]["top_feedback_type"] == "other"
    assert main_top[2]["top_feedback_type_label"] == "其他"
    assert main_top[2]["pending_feedback_count"] == 0
    assert main_top[3]["pending_feedback_count"] == 1


@pytest.mark.asyncio
async def test_stats_empty_and_inactive_subject(
    stats_api: StatsHarness,
) -> None:
    response = await _stats(
        stats_api.client, stats_api.admin_auth, stats_api.scope.empty_subject
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["subject"]["is_active"] is False
    assert body["overview"] == {
        "pool_total": 0,
        "pending_public": 0,
        "revision_backlog": 0,
        "pending_feedback": 0,
    }
    assert [item["count"] for item in body["status_distribution"]] == [0] * 5
    assert [item["count"] for item in body["difficulty_distribution"]] == [
        0,
        0,
        0,
    ]
    assert [item["count"] for item in body["source_distribution"]] == [0, 0, 0]
    assert body["knowledge_points"] == []
    assert body["feedback_top"] == []


@pytest.mark.asyncio
async def test_stats_matches_review_queue_counts(
    stats_api: StatsHarness,
) -> None:
    harness = stats_api
    for subject_id, expected_pending, expected_revision in (
        (harness.scope.subject, 3, 3),
        (harness.scope.sort_subject, 0, 1),
    ):
        stats_response = await _stats(
            harness.client, harness.admin_auth, subject_id
        )
        assert stats_response.status_code == 200, stats_response.text
        overview = stats_response.json()["overview"]
        assert overview["pending_public"] == expected_pending
        assert overview["revision_backlog"] == expected_revision
        for queue, key in (
            ("pending", "pending_public"),
            ("revision", "revision_backlog"),
        ):
            queue_response = await harness.client.get(
                "/api/v1/admin/review-queue",
                headers=harness.admin_auth,
                params={
                    "queue": queue,
                    "subject_id": str(subject_id),
                    "size": 1,
                },
            )
            assert queue_response.status_code == 200, queue_response.text
            assert queue_response.json()["total"] == overview[key]


@pytest.mark.asyncio
async def test_stats_reacts_to_feedback_and_review_changes(
    stats_api: StatsHarness,
) -> None:
    harness = stats_api
    scope = harness.scope
    question_id = scope.questions["active_func"]
    submitted = await harness.client.post(
        f"/api/v1/questions/{question_id}/feedback",
        headers=harness.student_auth["s1"],
        json={
            "exercise_id": str(scope.exercise),
            "feedback_type": "difficulty_mismatch",
            "description": "难度标注偏高",
        },
    )
    assert submitted.status_code == 201, submitted.text
    feedback_id = submitted.json()["id"]

    after_submit = (
        await _stats(harness.client, harness.admin_auth, scope.subject)
    ).json()
    assert after_submit["overview"] == {
        "pool_total": 8,
        "pending_public": 3,
        "revision_backlog": 4,
        "pending_feedback": 4,
    }
    changed = next(
        item
        for item in after_submit["feedback_top"]
        if item["question_id"] == str(question_id)
    )
    assert changed["feedback_count"] == 2
    assert changed["pending_feedback_count"] == 1
    assert changed["top_feedback_type"] == "difficulty_mismatch"
    assert changed["top_feedback_type_label"] == "难度不符"

    rejected = await harness.client.post(
        f"/api/v1/admin/feedbacks/{feedback_id}/resolve",
        headers=harness.admin_auth,
        json={"action": "reject", "note": "统计测试不采纳"},
    )
    assert rejected.status_code == 200, rejected.text
    after_reject = (
        await _stats(harness.client, harness.admin_auth, scope.subject)
    ).json()
    assert after_reject["overview"] == {
        "pool_total": 8,
        "pending_public": 3,
        "revision_backlog": 3,
        "pending_feedback": 3,
    }
    changed = next(
        item
        for item in after_reject["feedback_top"]
        if item["question_id"] == str(question_id)
    )
    assert changed["feedback_count"] == 2
    assert changed["pending_feedback_count"] == 0

    suspended = await harness.client.post(
        f"/api/v1/admin/questions/{question_id}/suspend",
        headers=harness.admin_auth,
        json={"version": 1, "reason": "统计联动测试"},
    )
    assert suspended.status_code == 200, suspended.text
    after_suspend = (
        await _stats(harness.client, harness.admin_auth, scope.subject)
    ).json()
    status_map = {
        item["status"]: item["count"]
        for item in after_suspend["status_distribution"]
    }
    assert status_map["active"] == 2
    assert status_map["suspended"] == 2
    assert after_suspend["overview"]["pool_total"] == 8
    assert after_suspend["overview"]["revision_backlog"] == 4
    changed = next(
        item
        for item in after_suspend["feedback_top"]
        if item["question_id"] == str(question_id)
    )
    assert changed["status"] == "suspended"
    assert changed["status_label"] == "已停用"
    assert changed["visibility"] == "private"

    restored = await harness.client.post(
        f"/api/v1/admin/review/{question_id}/resolve",
        headers=harness.admin_auth,
        json={"version": 2, "action": "restore"},
    )
    assert restored.status_code == 200, restored.text
    after_restore = (
        await _stats(harness.client, harness.admin_auth, scope.subject)
    ).json()
    status_map = {
        item["status"]: item["count"]
        for item in after_restore["status_distribution"]
    }
    assert status_map["active"] == 3
    assert status_map["suspended"] == 1
    assert after_restore["overview"]["revision_backlog"] == 3
    changed = next(
        item
        for item in after_restore["feedback_top"]
        if item["question_id"] == str(question_id)
    )
    assert changed["status"] == "active"
    assert changed["status_label"] == "公共可用"
    assert changed["visibility"] == "public"
