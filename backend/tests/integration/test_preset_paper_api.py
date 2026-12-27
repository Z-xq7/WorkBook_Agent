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

from app.application.preset_paper_ports import PresetShelfFilters
from app.application.preset_paper_service import PRESET_START_OPERATION
from app.application.workbook_ports import PaperRequest
from app.application.workbook_service import WorkbookService
from app.core.config import Settings
from app.core.security import PasswordHasher
from app.domain.knowledge import Difficulty
from app.domain.paper import PaperStrategy
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.db import UserRecord
from app.infrastructure.generation_models import (
    GenerationTaskRecord,
    IdempotencyRecord,
)
from app.infrastructure.knowledge_models import (
    AuditLogRecord,
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.preset_models import (
    PresetPaperAttemptRecord,
    PresetPaperItemRecord,
    PresetPaperRecord,
)
from app.infrastructure.preset_paper_store import SqlAlchemyPresetPaperStore
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.workbook_store import SqlAlchemyWorkbookStore
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "preset paper integration password"
ALL_BLOOM = ["understand", "apply"]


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
class PresetScope:
    admin: UUID
    first_user: UUID
    second_user: UUID
    subject: UUID
    subject_other: UUID
    subject_inactive: UUID
    chapter_loops: UUID
    chapter_funcs: UUID
    chapter_empty: UUID
    chapter_inactive: UUID
    chapter_other: UUID
    chapter_inactive_subject: UUID
    kp_loops: UUID
    kp_nested: UUID
    kp_funcs: UUID
    kp_solo: UUID
    kp_solo2: UUID
    kp_inactive: UUID
    kp_other: UUID
    kp_inactive_subject: UUID
    questions: dict[str, UUID]


@dataclass(frozen=True)
class PresetHarness:
    client: httpx.AsyncClient
    app: object
    scope: PresetScope
    admin_auth: dict[str, str]
    first_auth: dict[str, str]
    second_auth: dict[str, str]

    def q(self, name: str) -> UUID:
        return self.scope.questions[name]


def _question(
    question_id: UUID,
    *,
    subject_id: UUID,
    owner_id: UUID,
    question_type: str,
    difficulty: str,
    bloom_level: str,
    stem: str,
    status: str = "active",
    visibility: str = "public",
    is_deleted: bool = False,
    version: int = 1,
    quality_score: Decimal | None = Decimal("4.00"),
    created_at: datetime,
) -> QuestionRecord:
    if question_type == "judge":
        options = [
            {"key": "T", "text": "正确"},
            {"key": "F", "text": "错误"},
        ]
        answer: dict[str, object] = {
            "correct_keys": [],
            "blank_answers": [],
            "judge_value": True,
            "reference_points": [],
        }
    elif question_type in {"short_answer", "coding"}:
        options = []
        answer = {
            "correct_keys": [],
            "blank_answers": [],
            "judge_value": None,
            "reference_points": ["要点一", "要点二", "要点三"],
            "reference_answer": "参考答案内容",
        }
    else:
        options = [
            {"key": "A", "text": "选项 A"},
            {"key": "B", "text": "选项 B"},
            {"key": "C", "text": "选项 C"},
            {"key": "D", "text": "选项 D"},
        ]
        answer = {
            "correct_keys": ["A"],
            "blank_answers": [],
            "judge_value": None,
            "reference_points": [],
        }
    return QuestionRecord(
        id=question_id,
        parent_question_id=None,
        subject_id=subject_id,
        type=question_type,
        stem=stem,
        normalized_stem_hash=hashlib.sha256(stem.encode("utf-8")).hexdigest(),
        options=options,
        answer=answer,
        analysis="解析说明",
        error_cause_hint="错因提示",
        difficulty=difficulty,
        bloom_level=bloom_level,
        self_assessed_difficulty=difficulty,
        payload={},
        owner_id=owner_id,
        visibility=visibility,
        source="ai",
        source_model="deepseek-flash",
        quality_score=quality_score,
        quality_detail=(
            None if quality_score is None else {"total": float(quality_score)}
        ),
        status=status,
        version=version,
        embedding=None,
        embedding_model=None,
        embedding_dimension=None,
        is_deleted=is_deleted,
        created_by=owner_id,
        created_at=created_at,
        updated_at=created_at,
    )


@pytest.fixture
async def preset_api(
    empty_test_database: None,
    test_database_url: str,
) -> AsyncIterator[PresetHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(update={"database_url": test_database_url})
    app = create_app(settings)
    admin = uuid4()
    first_user = uuid4()
    second_user = uuid4()
    subject = uuid4()
    subject_other = uuid4()
    subject_inactive = uuid4()
    chapter_loops = uuid4()
    chapter_funcs = uuid4()
    chapter_empty = uuid4()
    chapter_inactive = uuid4()
    chapter_other = uuid4()
    chapter_inactive_subject = uuid4()
    kp_loops = uuid4()
    kp_nested = uuid4()
    kp_funcs = uuid4()
    kp_solo = uuid4()
    kp_solo2 = uuid4()
    kp_inactive = uuid4()
    kp_other = uuid4()
    kp_inactive_subject = uuid4()
    password_hash = PasswordHasher().hash(PASSWORD)
    now = datetime.now(UTC)
    questions: dict[str, UUID] = {}

    def next_id(name: str) -> UUID:
        value = uuid4()
        questions[name] = value
        return value

    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=admin,
                    login="preset-admin@example.com",
                    password_hash=password_hash,
                    role="admin",
                    status="active",
                ),
                UserRecord(
                    id=first_user,
                    login="preset-student@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                UserRecord(
                    id=second_user,
                    login="preset-other@example.com",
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
                    id=subject_inactive,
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
                    id=chapter_loops,
                    subject_id=subject,
                    code="loops",
                    name="循环结构",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
                ChapterRecord(
                    id=chapter_funcs,
                    subject_id=subject,
                    code="funcs",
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
                    id=chapter_inactive,
                    subject_id=subject,
                    code="off",
                    name="停用章节",
                    description=None,
                    sort_order=3,
                    is_active=False,
                ),
                ChapterRecord(
                    id=chapter_other,
                    subject_id=subject_other,
                    code="tree",
                    name="树",
                    description=None,
                    sort_order=0,
                    is_active=True,
                ),
                ChapterRecord(
                    id=chapter_inactive_subject,
                    subject_id=subject_inactive,
                    code="old",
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
                KnowledgePointRecord(
                    id=kp_loops,
                    subject_id=subject,
                    chapter_id=chapter_loops,
                    code="loop-basic",
                    name="循环基础",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=ALL_BLOOM,
                    sort_order=0,
                    is_active=True,
                ),
                KnowledgePointRecord(
                    id=kp_nested,
                    subject_id=subject,
                    chapter_id=chapter_loops,
                    code="loop-nested",
                    name="嵌套循环",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=ALL_BLOOM,
                    sort_order=1,
                    is_active=True,
                ),
                KnowledgePointRecord(
                    id=kp_funcs,
                    subject_id=subject,
                    chapter_id=chapter_funcs,
                    code="func-def",
                    name="函数定义",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=ALL_BLOOM,
                    sort_order=0,
                    is_active=True,
                ),
                KnowledgePointRecord(
                    id=kp_solo,
                    subject_id=subject,
                    chapter_id=chapter_funcs,
                    code="func-solo",
                    name="函数单题考点",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=ALL_BLOOM,
                    sort_order=1,
                    is_active=True,
                ),
                KnowledgePointRecord(
                    id=kp_solo2,
                    subject_id=subject,
                    chapter_id=chapter_funcs,
                    code="func-solo2",
                    name="函数单题考点二",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=ALL_BLOOM,
                    sort_order=2,
                    is_active=True,
                ),
                KnowledgePointRecord(
                    id=kp_inactive,
                    subject_id=subject,
                    chapter_id=chapter_loops,
                    code="inactive",
                    name="停用考点",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=ALL_BLOOM,
                    sort_order=2,
                    is_active=False,
                ),
                KnowledgePointRecord(
                    id=kp_other,
                    subject_id=subject_other,
                    chapter_id=chapter_other,
                    code="tree-basic",
                    name="树基础",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=ALL_BLOOM,
                    sort_order=0,
                    is_active=True,
                ),
                KnowledgePointRecord(
                    id=kp_inactive_subject,
                    subject_id=subject_inactive,
                    chapter_id=chapter_inactive_subject,
                    code="old-basic",
                    name="旧课程考点",
                    description=None,
                    reference_difficulty="basic",
                    bloom_levels=ALL_BLOOM,
                    sort_order=0,
                    is_active=True,
                ),
            ]
        )
        await session.flush()

        specs: list[dict[str, object]] = []

        def add(
            name: str,
            kp: UUID,
            *,
            qtype: str = "single_choice",
            difficulty: str = "basic",
            bloom: str = "understand",
            subject_ref: UUID | None = None,
            owner: UUID | None = None,
            status: str = "active",
            visibility: str = "public",
            is_deleted: bool = False,
            version: int = 1,
            quality: Decimal | None = Decimal("4.00"),
        ) -> None:
            specs.append(
                {
                    "name": name,
                    "kp": kp,
                    "qtype": qtype,
                    "difficulty": difficulty,
                    "bloom": bloom,
                    "subject": subject if subject_ref is None else subject_ref,
                    "owner": admin if owner is None else owner,
                    "status": status,
                    "visibility": visibility,
                    "deleted": is_deleted,
                    "version": version,
                    "quality": quality,
                }
            )

        for index in range(12):
            add(f"loops_basic_{index:02d}", kp_loops)
        for index in range(5):
            add(f"loops_mid_{index:02d}", kp_loops, difficulty="intermediate")
        for index in range(3):
            add(
                f"loops_judge_{index:02d}",
                kp_loops,
                qtype="judge",
                difficulty="basic",
                bloom="apply",
            )
        add("nested_00", kp_nested)
        add("nested_01", kp_nested)
        add("nested_dual", kp_nested)
        for index in range(5):
            add(f"funcs_basic_{index:02d}", kp_funcs)
        add("funcs_mid_00", kp_funcs, difficulty="intermediate")
        add("funcs_mid_01", kp_funcs, difficulty="intermediate")
        add("funcs_adv_00", kp_funcs, difficulty="advanced", bloom="analyze")
        for index in range(5):
            add(f"solo_{index:02d}", kp_solo)
            add(f"solo2_{index:02d}", kp_solo2)
        add(
            "private_00",
            kp_loops,
            status="auto_passed",
            visibility="private",
        )
        add("suspended_00", kp_loops, status="suspended")
        add("deleted_00", kp_loops, is_deleted=True)
        add("short_00", kp_loops, qtype="short_answer")
        add("inactive_00", kp_inactive)
        add("other_00", kp_other, subject_ref=subject_other)
        add(
            "inactive_subject_00",
            kp_inactive_subject,
            subject_ref=subject_inactive,
        )

        question_records: list[QuestionRecord] = []
        for index, spec in enumerate(specs):
            name = str(spec["name"])
            if name not in questions:
                questions[name] = uuid4()
            question_records.append(
                _question(
                    questions[name],
                    subject_id=spec["subject"],  # type: ignore[arg-type]
                    owner_id=spec["owner"],  # type: ignore[arg-type]
                    question_type=str(spec["qtype"]),
                    difficulty=str(spec["difficulty"]),
                    bloom_level=str(spec["bloom"]),
                    stem=f"预置卷测试题 {name}",
                    status=str(spec["status"]),
                    visibility=str(spec["visibility"]),
                    is_deleted=bool(spec["deleted"]),
                    version=int(spec["version"]),  # type: ignore[arg-type]
                    quality_score=spec["quality"],  # type: ignore[arg-type]
                    created_at=now - timedelta(seconds=len(specs) - index),
                )
            )
        session.add_all(question_records)
        await session.flush()
        links: list[QuestionKnowledgePointRecord] = []
        for spec in specs:
            name = str(spec["name"])
            links.append(
                QuestionKnowledgePointRecord(
                    question_id=questions[name],
                    knowledge_point_id=spec["kp"],  # type: ignore[arg-type]
                    subject_id=spec["subject"],  # type: ignore[arg-type]
                    is_primary=True,
                )
            )
        links.append(
            QuestionKnowledgePointRecord(
                question_id=questions["nested_dual"],
                knowledge_point_id=kp_loops,
                subject_id=subject,
                is_primary=False,
            )
        )
        session.add_all(links)
        await session.commit()

    scope = PresetScope(
        admin=admin,
        first_user=first_user,
        second_user=second_user,
        subject=subject,
        subject_other=subject_other,
        subject_inactive=subject_inactive,
        chapter_loops=chapter_loops,
        chapter_funcs=chapter_funcs,
        chapter_empty=chapter_empty,
        chapter_inactive=chapter_inactive,
        chapter_other=chapter_other,
        chapter_inactive_subject=chapter_inactive_subject,
        kp_loops=kp_loops,
        kp_nested=kp_nested,
        kp_funcs=kp_funcs,
        kp_solo=kp_solo,
        kp_solo2=kp_solo2,
        kp_inactive=kp_inactive,
        kp_other=kp_other,
        kp_inactive_subject=kp_inactive_subject,
        questions=questions,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        admin_auth = await _sign_in(client, "preset-admin@example.com")
        first_auth = await _sign_in(client, "preset-student@example.com")
        second_auth = await _sign_in(client, "preset-other@example.com")
        yield PresetHarness(
            client=client,
            app=app,
            scope=scope,
            admin_auth=admin_auth,
            first_auth=first_auth,
            second_auth=second_auth,
        )
    await app.state.engine.dispose()


async def _sign_in(client: httpx.AsyncClient, login: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _ratio(basic: int, intermediate: int, advanced: int) -> dict[str, int]:
    return {
        "basic": basic,
        "intermediate": intermediate,
        "advanced": advanced,
    }


def _items(h: PresetHarness, *names: str) -> list[dict[str, str]]:
    return [{"question_id": str(h.q(name))} for name in names]


def _kp_payload(
    h: PresetHarness,
    title: str,
    question_ids: list[UUID],
    *,
    kp: str = "kp_loops",
    target: int | None = 5,
    ratio: dict[str, int] | None = None,
    **extra: object,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "title": title,
        "subject_id": str(h.scope.subject),
        "kind": "kp_drill",
        "knowledge_point_ids": [str(getattr(h.scope, kp))],
        "items": [{"question_id": str(value)} for value in question_ids],
    }
    if target is not None:
        payload["target_count"] = target
    if ratio is not None:
        payload["difficulty_ratio"] = ratio
    payload.update(extra)
    return payload


def _basic_ratio() -> dict[str, int]:
    return _ratio(100, 0, 0)


def _basic_ids(h: PresetHarness, start: int, count: int) -> list[UUID]:
    return [
        h.q(f"loops_basic_{index:02d}")
        for index in range(start, start + count)
    ]


async def _create_paper(
    h: PresetHarness,
    payload: dict[str, object],
    *,
    expected_status: int = 201,
) -> dict[str, object]:
    response = await h.client.post(
        "/api/v1/admin/preset-papers",
        headers=h.admin_auth,
        json=payload,
    )
    assert response.status_code == expected_status, response.text
    body: dict[str, object] = response.json()
    return body


async def _publish_paper(
    h: PresetHarness,
    paper_id: str,
    version: int,
    *,
    expected_status: int = 200,
) -> dict[str, object]:
    response = await h.client.post(
        f"/api/v1/admin/preset-papers/{paper_id}/publish",
        headers=h.admin_auth,
        json={"expected_version": version},
    )
    assert response.status_code == expected_status, response.text
    body: dict[str, object] = response.json()
    return body


async def _create_and_publish(
    h: PresetHarness,
    payload: dict[str, object],
) -> dict[str, object]:
    draft = await _create_paper(h, payload)
    return await _publish_paper(h, str(draft["id"]), int(draft["version"]))  # type: ignore[arg-type]


def _issue_codes(detail: dict[str, object]) -> list[str]:
    validation = detail["validation"]
    assert isinstance(validation, dict)
    issues = validation["issues"]
    assert isinstance(issues, list)
    return [str(issue["code"]) for issue in issues]


async def _update_question(
    h: PresetHarness,
    question_id: UUID,
    **values: object,
) -> None:
    async with h.app.state.session_factory() as session:
        await session.execute(
            update(QuestionRecord)
            .where(QuestionRecord.id == question_id)
            .values(**values)
        )
        await session.commit()


async def _paper_row(h: PresetHarness, paper_id: UUID) -> PresetPaperRecord:
    async with h.app.state.session_factory() as session:
        record = await session.get(PresetPaperRecord, paper_id)
        assert record is not None
        return record


async def _item_rows(h: PresetHarness, paper_id: UUID) -> list[PresetPaperItemRecord]:
    async with h.app.state.session_factory() as session:
        return list(
            await session.scalars(
                select(PresetPaperItemRecord)
                .where(PresetPaperItemRecord.paper_id == paper_id)
                .order_by(PresetPaperItemRecord.seq)
            )
        )


async def _attempt_rows(
    h: PresetHarness,
) -> list[PresetPaperAttemptRecord]:
    async with h.app.state.session_factory() as session:
        return list(
            await session.scalars(
                select(PresetPaperAttemptRecord).order_by(
                    PresetPaperAttemptRecord.created_at,
                    PresetPaperAttemptRecord.id,
                )
            )
        )


async def _audit_actions(h: PresetHarness) -> list[AuditLogRecord]:
    async with h.app.state.session_factory() as session:
        return list(
            await session.scalars(
                select(AuditLogRecord)
                .where(AuditLogRecord.target_type == "preset_paper")
                .order_by(AuditLogRecord.created_at, AuditLogRecord.id)
            )
        )


async def _start(
    h: PresetHarness,
    paper_id: str,
    *,
    key: str | None,
    append_weak_count: int | None = 0,
    auth: dict[str, str] | None = None,
) -> httpx.Response:
    headers = dict(h.first_auth if auth is None else auth)
    if key is not None:
        headers["Idempotency-Key"] = key
    body: dict[str, object] = {}
    if append_weak_count is not None:
        body["append_weak_count"] = append_weak_count
    return await h.client.post(
        f"/api/v1/preset-papers/{paper_id}/start",
        headers=headers,
        json=body,
    )


async def _add_recent_answer(
    h: PresetHarness,
    *,
    user_id: UUID,
    question_id: UUID,
    created_at: datetime | None = None,
) -> None:
    moment = created_at or datetime.now(UTC)
    exercise_id = uuid4()
    item_id = uuid4()
    async with h.app.state.session_factory() as session:
        session.add(
            ExerciseRecord(
                id=exercise_id,
                user_id=user_id,
                subject_id=h.scope.subject,
                source="workbook",
                params_snapshot={},
                status="submitted",
                total_count=1,
                kp_scope_hash=None,
                correct_count=None,
                started_at=moment,
                submitted_at=moment,
                offline_mode=False,
                created_at=moment,
                updated_at=moment,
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
                created_at=moment,
            )
        )
        await session.commit()


async def test_admin_create_defaults_and_validation_errors(
    preset_api: PresetHarness,
) -> None:
    h = preset_api
    scope = h.scope

    created = await _create_paper(
        h,
        _kp_payload(
            h,
            "循环专项",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
            intro="  循环基础巩固  ",
        ),
    )
    assert created["status"] == "draft"
    assert created["version"] == 1
    assert created["intro"] == "循环基础巩固"
    assert created["target_count"] == 5
    assert created["est_minutes"] == 10
    assert created["difficulty_ratio"] == _ratio(100, 0, 0)
    assert created["dominant_difficulty"] == "basic"
    assert created["sort_no"] == 0
    assert created["last_validated_at"] is None
    assert created["validity"] == {"replaced_count": 0, "invalid_count": 0}
    assert created["validation"]["passed"] is True
    assert created["validation"]["issues"] == []
    items = created["items"]
    assert [item["seq"] for item in items] == [1, 2, 3, 4, 5]
    assert [item["question_id"] for item in items] == [
        str(value) for value in _basic_ids(h, 0, 5)
    ]
    assert all(item["add_way"] == "manual" for item in items)
    assert all(item["question_version"] == 1 for item in items)
    assert created["chapter"] is None
    assert created["knowledge_point_ids"] == [str(scope.kp_loops)]
    assert created["knowledge_points"] == [
        {
            "id": str(scope.kp_loops),
            "code": "loop-basic",
            "name": "循环基础",
        }
    ]

    defaulted = await _create_paper(
        h,
        {
            "title": "  章节综合默认值  ",
            "subject_id": str(scope.subject),
            "kind": "chapter",
            "chapter_id": str(scope.chapter_loops),
            "intro": "   ",
        },
    )
    assert defaulted["title"] == "章节综合默认值"
    assert defaulted["intro"] is None
    assert defaulted["target_count"] == 20
    assert defaulted["est_minutes"] == 40
    assert defaulted["difficulty_ratio"] == _ratio(50, 35, 15)
    assert defaulted["dominant_difficulty"] == "basic"
    assert defaulted["validation"]["passed"] is False
    assert _issue_codes(defaulted) == [
        "count_mismatch",
        "coverage_missing",
        "difficulty_deviation",
    ]
    assert (
        defaulted["validation"]["issues"][0]["message"]
        == "题量不符：目标 20 题，当前 0 题。"
    )
    assert defaulted["chapter"] == {
        "id": str(scope.chapter_loops),
        "code": "loops",
        "name": "循环结构",
    }

    empty_paper = await _create_paper(
        h,
        _kp_payload(h, "题量不足报告", _basic_ids(h, 0, 3), ratio=_basic_ratio()),
    )
    assert _issue_codes(empty_paper) == ["count_mismatch", "coverage_missing"]
    coverage_issue = empty_paper["validation"]["issues"][1]
    assert (
        coverage_issue["message"]
        == "考点覆盖不足：考点专项卷至少 4 题须命中考点「循环基础」，当前 3 题。"
    )

    schema_error_cases: list[dict[str, object]] = [
        _kp_payload(h, "   ", _basic_ids(h, 0, 5)),
        _kp_payload(h, "超长标题" * 40, _basic_ids(h, 0, 5)),
        _kp_payload(h, "题量过小", _basic_ids(h, 0, 5), target=4),
        _kp_payload(h, "题量过大", _basic_ids(h, 0, 5), target=31),
        _kp_payload(h, "时长过小", _basic_ids(h, 0, 5), est_minutes=0),
        _kp_payload(h, "时长过大", _basic_ids(h, 0, 5), est_minutes=601),
        _kp_payload(h, "排序越界", _basic_ids(h, 0, 5), sort_no=10000),
        _kp_payload(
            h,
            "多余字段",
            _basic_ids(h, 0, 5),
            unexpected="x",
        ),
        _kp_payload(
            h,
            "配比缺项",
            _basic_ids(h, 0, 5),
            difficulty_ratio={"basic": 100},
        ),
        _kp_payload(
            h,
            "配比越界",
            _basic_ids(h, 0, 5),
            difficulty_ratio={"basic": 110, "intermediate": 0, "advanced": -10},
        ),
        {
            "title": "简介过长",
            "subject_id": str(scope.subject),
            "kind": "mock",
            "intro": "长" * 1001,
        },
    ]
    for payload in schema_error_cases:
        response = await h.client.post(
            "/api/v1/admin/preset-papers",
            headers=h.admin_auth,
            json=payload,
        )
        assert response.status_code == 422, response.text
        assert response.json()["code"] == "VALIDATION_ERROR"

    scope_invalid_cases: list[dict[str, object]] = [
        {
            "title": "双考点",
            "subject_id": str(scope.subject),
            "kind": "kp_drill",
            "knowledge_point_ids": [str(scope.kp_loops), str(scope.kp_nested)],
        },
        {
            "title": "考点卷带章节",
            "subject_id": str(scope.subject),
            "kind": "kp_drill",
            "knowledge_point_ids": [str(scope.kp_loops)],
            "chapter_id": str(scope.chapter_loops),
        },
        {
            "title": "章节卷缺章节",
            "subject_id": str(scope.subject),
            "kind": "chapter",
        },
        {
            "title": "空章节",
            "subject_id": str(scope.subject),
            "kind": "chapter",
            "chapter_id": str(scope.chapter_empty),
        },
        {
            "title": "停用章节",
            "subject_id": str(scope.subject),
            "kind": "chapter",
            "chapter_id": str(scope.chapter_inactive),
        },
        {
            "title": "跨课程考点",
            "subject_id": str(scope.subject),
            "kind": "kp_drill",
            "knowledge_point_ids": [str(scope.kp_other)],
        },
        {
            "title": "停用考点",
            "subject_id": str(scope.subject),
            "kind": "kp_drill",
            "knowledge_point_ids": [str(scope.kp_inactive)],
        },
        {
            "title": "停用课程",
            "subject_id": str(scope.subject_inactive),
            "kind": "kp_drill",
            "knowledge_point_ids": [str(scope.kp_inactive_subject)],
        },
        {
            "title": "模拟卷改配比",
            "subject_id": str(scope.subject),
            "kind": "mock",
            "difficulty_ratio": _ratio(50, 30, 20),
        },
        {
            "title": "模拟卷带题型",
            "subject_id": str(scope.subject),
            "kind": "mock",
            "question_type": "single_choice",
        },
        {
            "title": "题型卷非法题型",
            "subject_id": str(scope.subject),
            "kind": "type_drill",
            "question_type": "essay",
        },
        {
            "title": "题型卷缺题型",
            "subject_id": str(scope.subject),
            "kind": "type_drill",
        },
        _kp_payload(
            h,
            "配比合计错误",
            _basic_ids(h, 0, 5),
            ratio=_ratio(50, 40, 0),
        ),
    ]
    for payload in scope_invalid_cases:
        response = await h.client.post(
            "/api/v1/admin/preset-papers",
            headers=h.admin_auth,
            json=payload,
        )
        assert response.status_code == 422, response.text
        assert response.json()["code"] == "PRESET_PAPER_SCOPE_INVALID"

    missing_id = uuid4()
    invalid_ids = [
        missing_id,
        h.q("other_00"),
        h.q("inactive_subject_00"),
        h.q("deleted_00"),
    ]
    response = await h.client.post(
        "/api/v1/admin/preset-papers",
        headers=h.admin_auth,
        json=_kp_payload(
            h,
            "非法条目",
            [h.q("loops_basic_00"), *invalid_ids],
        ),
    )
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "PRESET_PAPER_ITEM_INVALID"
    assert body["details"]["question_ids"] == [str(value) for value in invalid_ids]

    listed = await h.client.get(
        "/api/v1/admin/preset-papers",
        headers=h.admin_auth,
    )
    assert listed.status_code == 200, listed.text
    listed_body = listed.json()
    assert listed_body["total"] == 3
    titles = {item["title"] for item in listed_body["items"]}
    assert titles == {"循环专项", "章节综合默认值", "题量不足报告"}
    by_title = {item["title"]: item for item in listed_body["items"]}
    assert by_title["循环专项"]["item_count"] == 5
    assert by_title["章节综合默认值"]["item_count"] == 0
    assert by_title["循环专项"]["status"] == "draft"

    forbidden = await h.client.get(
        "/api/v1/admin/preset-papers",
        headers=h.first_auth,
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "ADMIN_REQUIRED"
    unauthenticated = await h.client.get("/api/v1/preset-papers")
    assert unauthenticated.status_code == 401


async def test_admin_update_version_conflict_and_published_lock(
    preset_api: PresetHarness,
) -> None:
    h = preset_api
    scope = h.scope
    first = h.q("loops_basic_00")
    second = h.q("loops_basic_01")
    third = h.q("loops_basic_02")

    draft = await _create_paper(
        h,
        _kp_payload(h, "待更新", [first, second], ratio=_basic_ratio()),
    )
    paper_id = str(draft["id"])
    assert draft["version"] == 1

    await _update_question(h, first, version=3)
    await _update_question(h, third, version=2)
    update_body = _kp_payload(
        h,
        "更新后标题",
        [first, third],
        ratio=_basic_ratio(),
    )
    update_body["expected_version"] = 1
    response = await h.client.put(
        f"/api/v1/admin/preset-papers/{paper_id}",
        headers=h.admin_auth,
        json=update_body,
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["title"] == "更新后标题"
    assert updated["version"] == 2
    items = updated["items"]
    assert [item["question_id"] for item in items] == [str(first), str(third)]
    assert items[0]["question_version"] == 1
    assert items[0]["add_way"] == "manual"
    assert items[0]["current_version"] == 3
    assert items[0]["unavailable_reason"] == "题目已修订"
    assert items[1]["question_version"] == 2
    assert items[1]["unavailable_reason"] is None
    assert updated["validity"] == {"replaced_count": 0, "invalid_count": 1}
    assert _issue_codes(updated) == ["count_mismatch", "coverage_missing", "question_unavailable"]

    stale_body = _kp_payload(h, "过期更新", [first, second], ratio=_basic_ratio())
    stale_body["expected_version"] = 1
    stale = await h.client.put(
        f"/api/v1/admin/preset-papers/{paper_id}",
        headers=h.admin_auth,
        json=stale_body,
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "PRESET_PAPER_VERSION_CONFLICT"

    valid_draft = await _create_paper(
        h,
        _kp_payload(
            h,
            "可发布卷",
            _basic_ids(h, 5, 5),
            ratio=_basic_ratio(),
        ),
    )
    valid_id = str(valid_draft["id"])
    published = await _publish_paper(h, valid_id, 1)
    assert published["status"] == "published"
    assert published["version"] == 2
    assert published["validation"]["passed"] is True

    edit_published = _kp_payload(
        h,
        "试图编辑上架卷",
        _basic_ids(h, 5, 5),
        ratio=_basic_ratio(),
    )
    edit_published["expected_version"] = 2
    locked = await h.client.put(
        f"/api/v1/admin/preset-papers/{valid_id}",
        headers=h.admin_auth,
        json=edit_published,
    )
    assert locked.status_code == 409
    assert locked.json()["code"] == "PRESET_PAPER_STATE_INVALID"
    assert locked.json()["message"] == "已上架预置卷请先下架或复制改卷"

    republish = await h.client.post(
        f"/api/v1/admin/preset-papers/{valid_id}/publish",
        headers=h.admin_auth,
        json={"expected_version": 2},
    )
    assert republish.status_code == 409
    assert republish.json()["code"] == "PRESET_PAPER_STATE_INVALID"

    wrong_offline = await h.client.post(
        f"/api/v1/admin/preset-papers/{valid_id}/offline",
        headers=h.admin_auth,
        json={"expected_version": 1},
    )
    assert wrong_offline.status_code == 409
    assert wrong_offline.json()["code"] == "PRESET_PAPER_VERSION_CONFLICT"

    offline = await h.client.post(
        f"/api/v1/admin/preset-papers/{valid_id}/offline",
        headers=h.admin_auth,
        json={"expected_version": 2},
    )
    assert offline.status_code == 200, offline.text
    offline_body = offline.json()
    assert offline_body["status"] == "offline"
    assert offline_body["version"] == 3

    offline_again = await h.client.post(
        f"/api/v1/admin/preset-papers/{valid_id}/offline",
        headers=h.admin_auth,
        json={"expected_version": 3},
    )
    assert offline_again.status_code == 409
    assert offline_again.json()["code"] == "PRESET_PAPER_STATE_INVALID"

    republish_ok = await _publish_paper(h, valid_id, 3)
    assert republish_ok["status"] == "published"
    assert republish_ok["version"] == 4

    offline_body = (
        await h.client.post(
            f"/api/v1/admin/preset-papers/{valid_id}/offline",
            headers=h.admin_auth,
            json={"expected_version": 4},
        )
    ).json()
    assert offline_body["status"] == "offline"
    assert offline_body["version"] == 5

    offline_update = _kp_payload(
        h,
        "下架后更新",
        _basic_ids(h, 5, 5),
        ratio=_basic_ratio(),
    )
    offline_update["expected_version"] = 5
    updated_offline = await h.client.put(
        f"/api/v1/admin/preset-papers/{valid_id}",
        headers=h.admin_auth,
        json=offline_update,
    )
    assert updated_offline.status_code == 200, updated_offline.text
    assert updated_offline.json()["version"] == 6
    assert updated_offline.json()["title"] == "下架后更新"

    audits = await _audit_actions(h)
    actions = {record.action for record in audits}
    assert {"create", "update", "publish", "offline"} <= actions
    assert all(
        record.actor_id == scope.admin
        for record in audits
        if record.action in {"create", "update", "publish", "offline"}
    )


async def test_publish_enforces_count_coverage_difficulty_duplicates_and_availability(
    preset_api: PresetHarness,
) -> None:
    h = preset_api

    count_draft = await _create_paper(
        h,
        _kp_payload(
            h,
            "数量覆盖不足",
            _basic_ids(h, 0, 3),
            ratio=_basic_ratio(),
        ),
    )
    count_resp = await h.client.post(
        f"/api/v1/admin/preset-papers/{count_draft['id']}/publish",
        headers=h.admin_auth,
        json={"expected_version": 1},
    )
    assert count_resp.status_code == 422, count_resp.text
    count_body = count_resp.json()
    assert count_body["code"] == "PRESET_PAPER_INVALID"
    count_codes = [issue["code"] for issue in count_body["details"]["issues"]]
    assert count_codes == ["count_mismatch", "coverage_missing"]
    assert (await _paper_row(h, UUID(str(count_draft["id"])))).status == "draft"

    coverage_draft = await _create_paper(
        h,
        _kp_payload(
            h,
            "覆盖不足",
            [
                h.q("loops_basic_00"),
                h.q("loops_basic_01"),
                h.q("loops_basic_02"),
                h.q("nested_00"),
                h.q("nested_01"),
            ],
            ratio=_basic_ratio(),
        ),
    )
    coverage_resp = await h.client.post(
        f"/api/v1/admin/preset-papers/{coverage_draft['id']}/publish",
        headers=h.admin_auth,
        json={"expected_version": 1},
    )
    assert coverage_resp.status_code == 422, coverage_resp.text
    coverage_codes = [
        issue["code"] for issue in coverage_resp.json()["details"]["issues"]
    ]
    assert coverage_codes == ["coverage_missing"]
    coverage_issues = coverage_resp.json()["details"]["issues"]
    assert (
        coverage_issues[0]["message"]
        == "考点覆盖不足：考点专项卷至少 4 题须命中考点「循环基础」，当前 3 题。"
    )

    difficulty_draft = await _create_paper(
        h,
        _kp_payload(
            h,
            "难度偏差",
            _basic_ids(h, 0, 5),
            ratio=_ratio(50, 35, 15),
        ),
    )
    difficulty_resp = await h.client.post(
        f"/api/v1/admin/preset-papers/{difficulty_draft['id']}/publish",
        headers=h.admin_auth,
        json={"expected_version": 1},
    )
    assert difficulty_resp.status_code == 422, difficulty_resp.text
    difficulty_issues = difficulty_resp.json()["details"]["issues"]
    assert [issue["code"] for issue in difficulty_issues] == ["difficulty_deviation"]
    assert (
        difficulty_issues[0]["message"]
        == "难度配比偏差过大：当前基础 5 题、提高 0 题、综合 0 题，"
        "目标比例为基础 50%、提高 35%、综合 15%。"
    )

    duplicate_items = [
        h.q("loops_basic_00"),
        h.q("loops_basic_00"),
        h.q("loops_basic_01"),
        h.q("loops_basic_02"),
        h.q("loops_basic_03"),
    ]
    duplicate_draft = await _create_paper(
        h,
        _kp_payload(h, "重复题", duplicate_items, ratio=_basic_ratio()),
    )
    duplicate_resp = await h.client.post(
        f"/api/v1/admin/preset-papers/{duplicate_draft['id']}/publish",
        headers=h.admin_auth,
        json={"expected_version": 1},
    )
    assert duplicate_resp.status_code == 422, duplicate_resp.text
    duplicate_issues = duplicate_resp.json()["details"]["issues"]
    assert [issue["code"] for issue in duplicate_issues] == ["duplicate_questions"]
    assert duplicate_issues[0]["message"] == "卷内存在 1 组重复或高度相似题目。"
    assert duplicate_issues[0]["details"]["pairs"] == [
        {
            "left_question_id": str(h.q("loops_basic_00")),
            "right_question_id": str(h.q("loops_basic_00")),
            "reason": "same_question",
        }
    ]

    solo_ids = [h.q(f"solo_{index:02d}") for index in range(5)]
    solo_draft = await _create_paper(
        h,
        _kp_payload(
            h,
            "无替换失效",
            solo_ids,
            kp="kp_solo",
            ratio=_basic_ratio(),
        ),
    )
    await _update_question(h, solo_ids[0], status="suspended")
    solo_resp = await h.client.post(
        f"/api/v1/admin/preset-papers/{solo_draft['id']}/publish",
        headers=h.admin_auth,
        json={"expected_version": 1},
    )
    assert solo_resp.status_code == 422, solo_resp.text
    solo_issues = solo_resp.json()["details"]["issues"]
    assert [issue["code"] for issue in solo_issues] == ["question_unavailable"]
    assert solo_issues[0]["question_ids"] == [str(solo_ids[0])]
    assert solo_issues[0]["message"] == "第 1 题不可用：题目未处于共享可用状态。"
    persisted = await _paper_row(h, UUID(str(solo_draft["id"])))
    assert persisted.status == "draft"
    assert persisted.version == 1
    assert persisted.last_validated_at is not None


async def test_copy_rejects_invalid_scope(preset_api: PresetHarness) -> None:
    h = preset_api
    scope = h.scope
    kp_paper = await _create_paper(
        h,
        _kp_payload(
            h,
            "考点复制源卷",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
        ),
    )
    async with h.app.state.session_factory() as session:
        await session.execute(
            update(KnowledgePointRecord)
            .where(KnowledgePointRecord.id == scope.kp_loops)
            .values(is_active=False)
        )
        await session.commit()
    kp_copy = await h.client.post(
        f"/api/v1/admin/preset-papers/{kp_paper['id']}/copy",
        headers=h.admin_auth,
    )
    assert kp_copy.status_code == 422, kp_copy.text
    assert kp_copy.json()["code"] == "PRESET_PAPER_SCOPE_INVALID"
    assert kp_copy.json()["message"] == "预置卷范围不可用：考点停用。"
    async with h.app.state.session_factory() as session:
        await session.execute(
            update(KnowledgePointRecord)
            .where(KnowledgePointRecord.id == scope.kp_loops)
            .values(is_active=True)
        )
        await session.commit()

    chapter_paper = await _create_paper(
        h,
        {
            "title": "章节复制源卷",
            "subject_id": str(scope.subject),
            "kind": "chapter",
            "chapter_id": str(scope.chapter_loops),
            "target_count": 5,
            "difficulty_ratio": _basic_ratio(),
            "items": _items(
                h,
                "loops_basic_00",
                "loops_basic_01",
                "loops_basic_02",
                "nested_00",
                "nested_01",
            ),
        },
    )
    async with h.app.state.session_factory() as session:
        await session.execute(
            update(ChapterRecord)
            .where(ChapterRecord.id == scope.chapter_loops)
            .values(is_active=False)
        )
        await session.commit()
    chapter_copy = await h.client.post(
        f"/api/v1/admin/preset-papers/{chapter_paper['id']}/copy",
        headers=h.admin_auth,
    )
    assert chapter_copy.status_code == 422, chapter_copy.text
    assert chapter_copy.json()["code"] == "PRESET_PAPER_SCOPE_INVALID"
    assert chapter_copy.json()["message"] == "预置卷范围不可用：章节停用。"


async def test_missing_primary_kp_is_unavailable_and_keeps_repair(
    preset_api: PresetHarness,
) -> None:
    h = preset_api
    published = await _create_and_publish(
        h,
        _kp_payload(
            h,
            "缺主考点上架卷",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
        ),
    )
    published_id = UUID(str(published["id"]))
    async with h.app.state.session_factory() as session:
        await session.execute(
            update(QuestionKnowledgePointRecord)
            .where(
                QuestionKnowledgePointRecord.question_id == h.q("loops_basic_00"),
                QuestionKnowledgePointRecord.is_primary.is_(True),
            )
            .values(is_primary=False)
        )
        await session.commit()
    started = await _start(
        h,
        str(published_id),
        key="preset-missing-primary-0001",
        append_weak_count=0,
    )
    assert started.status_code == 409, started.text
    assert started.json()["code"] == "PRESET_PAPER_UNAVAILABLE"
    row = await _paper_row(h, published_id)
    assert row.status == "maintenance"
    assert row.version == 3
    assert await _attempt_rows(h) == []

    draft = await _create_paper(
        h,
        _kp_payload(
            h,
            "缺主考点草稿",
            _basic_ids(h, 5, 5),
            ratio=_basic_ratio(),
        ),
    )
    draft_id = UUID(str(draft["id"]))
    async with h.app.state.session_factory() as session:
        await session.execute(
            update(QuestionKnowledgePointRecord)
            .where(
                QuestionKnowledgePointRecord.question_id == h.q("loops_basic_05"),
                QuestionKnowledgePointRecord.is_primary.is_(True),
            )
            .values(is_primary=False)
        )
        await session.commit()
    validated = await h.client.post(
        f"/api/v1/admin/preset-papers/{draft_id}/validate",
        headers=h.admin_auth,
    )
    assert validated.status_code == 200, validated.text
    body = validated.json()
    assert body["status"] == "draft"
    assert body["version"] == 1
    assert body["invalid_count"] == 1
    assert body["validation"]["passed"] is False
    assert any(
        issue["code"] == "question_unavailable"
        and issue["message"] == "第 1 题不可用：题目缺少主考点。"
        for issue in body["validation"]["issues"]
    ), body["validation"]["issues"]


async def test_copy_delete_ordering_and_audit(preset_api: PresetHarness) -> None:
    h = preset_api
    scope = h.scope
    base = await _create_paper(
        h,
        _kp_payload(
            h,
            "复制源卷",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
        ),
    )
    base_id = str(base["id"])

    copied_resp = await h.client.post(
        f"/api/v1/admin/preset-papers/{base_id}/copy",
        headers=h.admin_auth,
    )
    assert copied_resp.status_code == 201, copied_resp.text
    copied = copied_resp.json()
    assert copied["id"] != base_id
    assert copied["title"] == "复制源卷（副本）"
    assert copied["status"] == "draft"
    assert copied["version"] == 1
    assert copied["sort_no"] == 0
    assert copied["validation"]["passed"] is True
    assert [item["question_id"] for item in copied["items"]] == [
        item["question_id"] for item in base["items"]  # type: ignore[index]
    ]

    long_title = "长" * 128
    long_paper = await _create_paper(
        h,
        _kp_payload(h, long_title, _basic_ids(h, 5, 5), ratio=_basic_ratio()),
    )
    long_copy = (
        await h.client.post(
            f"/api/v1/admin/preset-papers/{long_paper['id']}/copy",
            headers=h.admin_auth,
            json={},
        )
    ).json()
    assert long_copy["title"] == "长" * 124 + "（副本）"
    assert len(long_copy["title"]) == 128

    named_copy = (
        await h.client.post(
            f"/api/v1/admin/preset-papers/{base_id}/copy",
            headers=h.admin_auth,
            json={"title": "  自定义副本  "},
        )
    ).json()
    assert named_copy["title"] == "自定义副本"

    bad_copy = await h.client.post(
        f"/api/v1/admin/preset-papers/{base_id}/copy",
        headers=h.admin_auth,
        json={"title": "   "},
    )
    assert bad_copy.status_code == 422
    assert bad_copy.json()["code"] == "VALIDATION_ERROR"

    missing_copy = await h.client.post(
        f"/api/v1/admin/preset-papers/{uuid4()}/copy",
        headers=h.admin_auth,
    )
    assert missing_copy.status_code == 404
    assert missing_copy.json()["code"] == "PRESET_PAPER_NOT_FOUND"

    sort_late = await _create_paper(
        h,
        _kp_payload(
            h,
            "排序靠后",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
            sort_no=9,
        ),
    )
    sort_early = await _create_paper(
        h,
        _kp_payload(
            h,
            "排序靠前",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
            sort_no=2,
        ),
    )
    for draft in (sort_late, sort_early):
        await _publish_paper(h, str(draft["id"]), 1)
    shelf = (
        await h.client.get("/api/v1/preset-papers", headers=h.first_auth)
    ).json()
    shelf_titles = [item["title"] for item in shelf["items"]]
    assert shelf_titles.index("排序靠前") < shelf_titles.index("排序靠后")
    assert "复制源卷（副本）" not in shelf_titles

    deleted_resp = await h.client.delete(
        f"/api/v1/admin/preset-papers/{base_id}",
        headers=h.admin_auth,
    )
    assert deleted_resp.status_code == 204
    deleted_get = await h.client.get(
        f"/api/v1/admin/preset-papers/{base_id}",
        headers=h.admin_auth,
    )
    assert deleted_get.status_code == 404
    assert deleted_get.json()["code"] == "PRESET_PAPER_NOT_FOUND"
    assert await _item_rows(h, UUID(base_id)) == []

    published = (
        await h.client.get(
            f"/api/v1/admin/preset-papers/{sort_early['id']}",
            headers=h.admin_auth,
        )
    ).json()
    assert published["status"] == "published"
    blocked_delete = await h.client.delete(
        f"/api/v1/admin/preset-papers/{sort_early['id']}",
        headers=h.admin_auth,
    )
    assert blocked_delete.status_code == 409
    assert blocked_delete.json()["code"] == "PRESET_PAPER_IN_USE"

    start = await _start(
        h,
        str(sort_early["id"]),
        key="preset-delete-attempt-key-01",
        append_weak_count=0,
    )
    assert start.status_code == 201, start.text
    offline = (
        await h.client.post(
            f"/api/v1/admin/preset-papers/{sort_early['id']}/offline",
            headers=h.admin_auth,
            json={"expected_version": published["version"]},
        )
    ).json()
    assert offline["status"] == "offline"
    blocked_attempt_delete = await h.client.delete(
        f"/api/v1/admin/preset-papers/{sort_early['id']}",
        headers=h.admin_auth,
    )
    assert blocked_attempt_delete.status_code == 409
    assert blocked_attempt_delete.json()["code"] == "PRESET_PAPER_IN_USE"

    audits = await _audit_actions(h)
    actions = [record.action for record in audits]
    assert "create" in actions
    assert "copy" in actions
    assert "delete" in actions
    delete_audit = next(record for record in audits if record.action == "delete")
    assert delete_audit.actor_id == scope.admin
    assert delete_audit.target_id == UUID(base_id)
    copy_audits = [record for record in audits if record.action == "copy"]
    assert {record.actor_id for record in copy_audits} == {scope.admin}


async def test_shelf_filters_search_visibility_and_detail(
    preset_api: PresetHarness,
) -> None:
    h = preset_api
    scope = h.scope

    await _create_and_publish(
        h,
        _kp_payload(
            h,
            "循环 100%_冲刺",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
            sort_no=5,
        ),
    )
    await _create_and_publish(
        h,
        _kp_payload(
            h,
            "循环提高综合",
            [h.q(f"loops_mid_{index:02d}") for index in range(5)],
            ratio=_ratio(0, 100, 0),
            sort_no=2,
            target=5,
        ),
    )
    chapter_paper = await _create_and_publish(
        h,
        {
            "title": "章节综合覆盖",
            "subject_id": str(scope.subject),
            "kind": "chapter",
            "chapter_id": str(scope.chapter_loops),
            "target_count": 5,
            "difficulty_ratio": _basic_ratio(),
            "sort_no": 4,
            "items": _items(
                h,
                "loops_basic_00",
                "loops_basic_01",
                "loops_basic_02",
                "nested_00",
                "nested_01",
            ),
        },
    )
    await _create_and_publish(
        h,
        {
            "title": "期末模拟五题",
            "subject_id": str(scope.subject),
            "kind": "mock",
            "target_count": 5,
            "difficulty_ratio": _ratio(50, 35, 15),
            "sort_no": 3,
            "items": _items(
                h,
                "loops_basic_00",
                "loops_basic_01",
                "loops_mid_00",
                "loops_mid_01",
                "funcs_adv_00",
            ),
        },
    )
    await _create_and_publish(
        h,
        _kp_payload(
            h,
            "循环 1000 冲刺",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
            sort_no=0,
        ),
    )

    draft_only = await _create_paper(
        h,
        _kp_payload(
            h,
            "草稿不可见",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
        ),
    )
    offline_paper = await _create_and_publish(
        h,
        _kp_payload(
            h,
            "已下架不可见",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
        ),
    )
    await h.client.post(
        f"/api/v1/admin/preset-papers/{offline_paper['id']}/offline",
        headers=h.admin_auth,
        json={"expected_version": offline_paper["version"]},
    )

    shelf_resp = await h.client.get(
        "/api/v1/preset-papers",
        headers=h.first_auth,
        params={"size": 50},
    )
    assert shelf_resp.status_code == 200, shelf_resp.text
    shelf = shelf_resp.json()
    assert shelf["total"] == 5
    titles = [item["title"] for item in shelf["items"]]
    assert titles == [
        "循环 1000 冲刺",
        "循环提高综合",
        "期末模拟五题",
        "章节综合覆盖",
        "循环 100%_冲刺",
    ]
    assert "草稿不可见" not in titles
    assert "已下架不可见" not in titles

    by_title = {item["title"]: item for item in shelf["items"]}
    basic_card = by_title["循环 100%_冲刺"]
    assert basic_card["subject"] == {
        "id": str(scope.subject),
        "code": "python",
        "name": "Python 程序设计",
    }
    assert basic_card["kind"] == "kp_drill"
    assert basic_card["target_count"] == 5
    assert basic_card["est_minutes"] == 10
    assert basic_card["difficulty_ratio"] == _ratio(100, 0, 0)
    assert basic_card["dominant_difficulty"] == "basic"
    assert basic_card["sort_no"] == 5
    assert basic_card["attempt_count"] == 0
    assert basic_card["completed"] is False
    assert basic_card["latest_attempt"] is None
    assert basic_card["latest_score"] is None
    assert basic_card["active_exercise_id"] is None
    assert by_title["循环提高综合"]["dominant_difficulty"] == "intermediate"
    assert by_title["章节综合覆盖"]["kind"] == "chapter"
    assert by_title["期末模拟五题"]["kind"] == "mock"

    by_kind = await h.client.get(
        "/api/v1/preset-papers",
        headers=h.first_auth,
        params={"kind": "chapter"},
    )
    assert [item["title"] for item in by_kind.json()["items"]] == ["章节综合覆盖"]
    by_difficulty = await h.client.get(
        "/api/v1/preset-papers",
        headers=h.first_auth,
        params={"difficulty": "intermediate"},
    )
    assert [item["title"] for item in by_difficulty.json()["items"]] == ["循环提高综合"]
    by_subject = await h.client.get(
        "/api/v1/preset-papers",
        headers=h.first_auth,
        params={"subject_id": str(scope.subject_other)},
    )
    assert by_subject.json() == {"items": [], "total": 0, "page": 1, "size": 12}

    search_percent = await h.client.get(
        "/api/v1/preset-papers",
        headers=h.first_auth,
        params={"search": "100%_"},
    )
    assert [item["title"] for item in search_percent.json()["items"]] == [
        "循环 100%_冲刺"
    ]
    search_plain = await h.client.get(
        "/api/v1/preset-papers",
        headers=h.first_auth,
        params={"search": "循环"},
    )
    assert search_plain.json()["total"] == 3

    page_one = (
        await h.client.get(
            "/api/v1/preset-papers",
            headers=h.first_auth,
            params={"page": 1, "size": 2},
        )
    ).json()
    page_two = (
        await h.client.get(
            "/api/v1/preset-papers",
            headers=h.first_auth,
            params={"page": 2, "size": 2},
        )
    ).json()
    assert page_one["total"] == 5
    assert len(page_one["items"]) == 2
    assert len(page_two["items"]) == 2
    assert page_one["page"] == 1
    assert page_two["page"] == 2

    detail_resp = await h.client.get(
        f"/api/v1/preset-papers/{chapter_paper['id']}",
        headers=h.first_auth,
    )
    assert detail_resp.status_code == 200, detail_resp.text
    detail = detail_resp.json()
    assert detail["id"] == str(chapter_paper["id"])
    assert detail["title"] == "章节综合覆盖"
    assert detail["scope"]["chapter"] == {
        "id": str(scope.chapter_loops),
        "code": "loops",
        "name": "循环结构",
    }
    assert detail["scope"]["knowledge_points"] == [
        {
            "id": str(scope.kp_loops),
            "code": "loop-basic",
            "name": "循环基础",
        },
        {
            "id": str(scope.kp_nested),
            "code": "loop-nested",
            "name": "嵌套循环",
        },
    ]
    assert detail["replaced_count"] == 0
    assert detail["last_validated_at"] is not None
    detail_items = detail["items"]
    assert [item["seq"] for item in detail_items] == [1, 2, 3, 4, 5]
    for item in detail_items:
        assert set(item) == {
            "seq",
            "question_id",
            "type",
            "stem",
            "options",
            "difficulty",
            "bloom_level",
            "knowledge_point_code",
            "knowledge_point_name",
        }
        assert "answer" not in item
        assert "analysis" not in item
        assert "error_cause_hint" not in item
    assert detail_items[3]["knowledge_point_code"] == "loop-nested"

    for invisible in (
        draft_only["id"],
        offline_paper["id"],
        uuid4(),
    ):
        response = await h.client.get(
            f"/api/v1/preset-papers/{invisible}",
            headers=h.first_auth,
        )
        assert response.status_code == 404
        assert response.json()["code"] == "PRESET_PAPER_NOT_FOUND"
    start_invisible = await _start(
        h,
        str(draft_only["id"]),
        key="preset-start-draft-key-0001",
        append_weak_count=0,
    )
    assert start_invisible.status_code == 404
    assert start_invisible.json()["code"] == "PRESET_PAPER_NOT_FOUND"


async def test_start_submit_abandon_progress_and_history(
    preset_api: PresetHarness,
) -> None:
    h = preset_api
    paper = await _create_and_publish(
        h,
        _kp_payload(
            h,
            "完成进度卷",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
        ),
    )
    paper_id = str(paper["id"])

    started = await _start(
        h,
        paper_id,
        key="preset-progress-key-0001",
        append_weak_count=0,
    )
    assert started.status_code == 201, started.text
    start_body = started.json()
    assert start_body["source"] == "preset_paper"
    assert start_body["mode"] == "preset"
    assert start_body["item_count"] == 5
    assert start_body["append_requested"] == 0
    assert start_body["appended_count"] == 0
    assert start_body["replaced_count"] == 0
    assert start_body["offline_mode"] is True
    exercise_id = start_body["exercise_id"]

    async with h.app.state.session_factory() as session:
        exercise = await session.get(ExerciseRecord, UUID(exercise_id))
        assert exercise is not None
        assert exercise.source == "preset_paper"
        assert exercise.status == "ongoing"
        assert exercise.offline_mode is True
        assert exercise.kp_scope_hash is None
        assert exercise.total_count == 5
        assert exercise.submitted_at is None
        assert exercise.correct_count is None
        params = exercise.params_snapshot
        assert params["source"] == "preset_paper"
        assert params["paper_id"] == paper_id
        assert params["paper_title"] == "完成进度卷"
        assert params["paper_kind"] == "kp_drill"
        assert params["paper_version"] == 2
        assert params["mode"] == "preset"
        assert params["append_requested"] == 0
        assert params["appended_count"] == 0
        assert params["replaced_count"] == 0
        assert params["source_counts"] == {"preset": 5, "personal_weak": 0}
        assert len(params["item_sources"]) == 5
        assert [entry["seq"] for entry in params["item_sources"]] == [1, 2, 3, 4, 5]
        assert all(entry["source"] == "preset" for entry in params["item_sources"])
        assert datetime.fromisoformat(str(params["generated_at"]))

        item_rows = list(
            await session.scalars(
                select(ExerciseItemRecord)
                .where(ExerciseItemRecord.exercise_id == exercise.id)
                .order_by(ExerciseItemRecord.seq)
            )
        )
        assert [row.seq for row in item_rows] == [1, 2, 3, 4, 5]
        assert [row.question_id for row in item_rows] == _basic_ids(h, 0, 5)
        for row in item_rows:
            snapshot = row.snapshot
            assert snapshot["paper_source"] == "preset"
            assert snapshot["disclaimer"] == "AI 生成，仅供练习参考"
            assert snapshot["type"] == "single_choice"
            assert snapshot["answer"] == {
                "correct_keys": ["A"],
                "blank_answers": [],
                "judge_value": None,
                "reference_points": [],
            }
            assert snapshot["knowledge_point_codes"][0] == "loop-basic"
            assert snapshot["subject_code"] == "python"

        attempts = await _attempt_rows(h)
        assert len(attempts) == 1
        attempt = attempts[0]
        assert attempt.paper_id == UUID(paper_id)
        assert attempt.user_id == h.scope.first_user
        assert attempt.exercise_id == UUID(exercise_id)
        assert attempt.paper_version == 2
        assert attempt.mode == "preset"
        assert attempt.append_requested == 0
        assert attempt.appended_count == 0
        assert attempt.replaced_count == 0
        assert attempt.item_count == 5
        assert attempt.source_counts == {"preset": 5, "personal_weak": 0}
        assert attempt.correct_count is None
        assert attempt.correct_rate is None
        assert attempt.finished_at is None

    shelf_started = (
        await h.client.get("/api/v1/preset-papers", headers=h.first_auth)
    ).json()["items"][0]
    assert shelf_started["attempt_count"] == 1
    assert shelf_started["completed"] is False
    assert shelf_started["active_exercise_id"] == exercise_id
    assert shelf_started["latest_score"] is None
    assert shelf_started["latest_attempt"]["exercise_id"] == exercise_id
    assert shelf_started["latest_attempt"]["mode"] == "preset"
    assert shelf_started["latest_attempt"]["exercise_status"] == "ongoing"
    assert shelf_started["latest_attempt"]["correct_count"] is None
    assert shelf_started["latest_attempt"]["submitted_at"] is None
    assert (
        await h.client.get(
            "/api/v1/preset-papers", headers=h.second_auth
        )
    ).json()["items"][0]["attempt_count"] == 0

    detail = await h.client.get(
        f"/api/v1/exercises/{exercise_id}", headers=h.first_auth
    )
    assert detail.status_code == 200, detail.text
    detail_items = detail.json()["items"]
    assert len(detail_items) == 5
    assert all(item["paper_source"] == "preset" for item in detail_items)
    assert [item["seq"] for item in detail_items] == [1, 2, 3, 4, 5]

    async with h.app.state.session_factory() as session:
        await session.execute(
            update(ExerciseRecord)
            .where(ExerciseRecord.id == UUID(exercise_id))
            .values(started_at=datetime.now(UTC) - timedelta(seconds=3))
        )
        await session.commit()

    submit_payload = {
        "answers": [
            {
                "item_id": detail_items[index]["id"],
                "answer": {"keys": ["A"] if index < 3 else ["B"]},
            }
            for index in range(5)
        ]
    }
    submitted = await h.client.post(
        f"/api/v1/exercises/{exercise_id}/submit",
        headers={
            **h.first_auth,
            "Idempotency-Key": "preset-submit-key-00001",
        },
        json=submit_payload,
    )
    assert submitted.status_code == 200, submitted.text
    result = submitted.json()
    assert result["correct_count"] == 3
    assert result["total"] == 5
    result_page = await h.client.get(
        f"/api/v1/exercises/{exercise_id}/result",
        headers=h.first_auth,
    )
    assert result_page.status_code == 200, result_page.text
    assert result_page.json()["correct_count"] == 3
    async with h.app.state.session_factory() as session:
        task_count = int(
            await session.scalar(
                select(func.count()).select_from(GenerationTaskRecord)
            )
            or 0
        )
        assert task_count == 0

    attempts = await _attempt_rows(h)
    assert len(attempts) == 1
    attempt = attempts[0]
    assert attempt.correct_count == 3
    assert attempt.correct_rate == Decimal("0.600")
    assert attempt.finished_at is not None
    assert attempt.duration_ms is not None
    assert attempt.duration_ms >= 2500

    shelf_done = (
        await h.client.get("/api/v1/preset-papers", headers=h.first_auth)
    ).json()["items"][0]
    assert shelf_done["attempt_count"] == 1
    assert shelf_done["completed"] is True
    assert shelf_done["active_exercise_id"] is None
    assert shelf_done["latest_score"]["correct_count"] == 3
    assert shelf_done["latest_score"]["item_count"] == 5
    assert shelf_done["latest_score"]["correct_rate"] == 0.6
    assert shelf_done["latest_score"]["submitted_at"] is not None
    assert shelf_done["latest_attempt"]["exercise_status"] == "submitted"
    assert shelf_done["latest_attempt"]["correct_count"] == 3
    assert shelf_done["latest_attempt"]["correct_rate"] == 0.6
    assert shelf_done["latest_attempt"]["submitted_at"] is not None

    detail_done = (
        await h.client.get(
            f"/api/v1/preset-papers/{paper_id}", headers=h.first_auth
        )
    ).json()
    assert detail_done["attempt_count"] == 1
    assert detail_done["completed"] is True
    assert detail_done["latest_score"]["correct_count"] == 3

    history = await h.client.get(
        "/api/v1/exercises",
        headers=h.first_auth,
        params={"page": 1, "size": 20},
    )
    assert history.status_code == 200, history.text
    history_items = history.json()["items"]
    assert history_items[0]["id"] == exercise_id
    assert history_items[0]["source"] == "preset_paper"
    assert history_items[0]["status"] == "submitted"

    second = await _start(
        h,
        paper_id,
        key="preset-progress-key-0002",
        append_weak_count=0,
    )
    assert second.status_code == 201, second.text
    second_id = second.json()["exercise_id"]
    assert second_id != exercise_id
    abandoned = await h.client.post(
        f"/api/v1/exercises/{second_id}/abandon",
        headers=h.first_auth,
    )
    assert abandoned.status_code == 200, abandoned.text
    assert abandoned.json()["status"] == "abandoned"

    attempts = await _attempt_rows(h)
    assert len(attempts) == 2
    assert {str(item.exercise_id) for item in attempts} == {exercise_id, second_id}
    abandoned_attempt = next(
        item for item in attempts if str(item.exercise_id) == second_id
    )
    assert abandoned_attempt.correct_count is None
    assert abandoned_attempt.correct_rate is None
    assert abandoned_attempt.finished_at is None
    assert abandoned_attempt.duration_ms is None

    shelf_abandoned = (
        await h.client.get("/api/v1/preset-papers", headers=h.first_auth)
    ).json()["items"][0]
    assert shelf_abandoned["attempt_count"] == 2
    assert shelf_abandoned["completed"] is True
    assert shelf_abandoned["active_exercise_id"] is None
    assert shelf_abandoned["latest_attempt"]["exercise_id"] == second_id
    assert shelf_abandoned["latest_attempt"]["exercise_status"] == "abandoned"
    assert shelf_abandoned["latest_attempt"]["correct_count"] is None
    assert shelf_abandoned["latest_score"]["correct_count"] == 3


async def test_start_idempotency_validation_conflict_expiry_and_concurrency(
    preset_api: PresetHarness,
) -> None:
    h = preset_api
    first_paper = await _create_and_publish(
        h,
        _kp_payload(
            h,
            "幂等卷",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
        ),
    )
    paper_id = str(first_paper["id"])

    missing = await _start(h, paper_id, key=None, append_weak_count=0)
    assert missing.status_code == 400
    assert missing.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"
    invalid = await _start(h, paper_id, key="short", append_weak_count=0)
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "IDEMPOTENCY_KEY_INVALID"

    for bad_body in (11, -1, 1.5, "5"):
        bad = await _start(
            h,
            paper_id,
            key="preset-idem-bad-body-0001",
            append_weak_count=bad_body,  # type: ignore[arg-type]
        )
        assert bad.status_code == 422, bad.text
        assert bad.json()["code"] == "VALIDATION_ERROR"

    key = "preset-idem-key-00000001"
    created = await _start(h, paper_id, key=key, append_weak_count=0)
    assert created.status_code == 201, created.text
    created_body = created.json()
    replay = await _start(h, paper_id, key=key, append_weak_count=0)
    assert replay.status_code == 201, replay.text
    assert replay.json() == created_body
    conflict = await _start(h, paper_id, key=key, append_weak_count=1)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    assert len(await _attempt_rows(h)) == 1
    async with h.app.state.session_factory() as session:
        record = await session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.user_id == h.scope.first_user,
                IdempotencyRecord.operation == PRESET_START_OPERATION,
                IdempotencyRecord.idempotency_key == key,
            )
        )
        assert record is not None
        assert record.resource_type == "exercise"
        assert str(record.resource_id) == created_body["exercise_id"]
        assert record.response_snapshot["exercise_id"] == created_body["exercise_id"]

    async with h.app.state.session_factory() as session:
        await session.execute(
            update(IdempotencyRecord)
            .where(
                IdempotencyRecord.user_id == h.scope.first_user,
                IdempotencyRecord.operation == PRESET_START_OPERATION,
                IdempotencyRecord.idempotency_key == key,
            )
            .values(expires_at=datetime.now(UTC) - timedelta(hours=1))
        )
        await session.commit()
    expired_replay = await _start(h, paper_id, key=key, append_weak_count=0)
    assert expired_replay.status_code == 201, expired_replay.text
    assert expired_replay.json()["exercise_id"] != created_body["exercise_id"]
    assert len(await _attempt_rows(h)) == 2

    second_key = "preset-idem-key-00000002"
    second = await _start(h, paper_id, key=second_key, append_weak_count=0)
    assert second.status_code == 201, second.text
    assert second.json()["exercise_id"] != created_body["exercise_id"]
    assert len(await _attempt_rows(h)) == 3

    concurrent_key = "preset-idem-key-00000003"
    first_resp, second_resp = await asyncio.gather(
        _start(h, paper_id, key=concurrent_key, append_weak_count=0),
        _start(h, paper_id, key=concurrent_key, append_weak_count=0),
    )
    assert first_resp.status_code == 201, first_resp.text
    assert second_resp.status_code == 201, second_resp.text
    assert first_resp.json() == second_resp.json()
    assert len(await _attempt_rows(h)) == 4
    async with h.app.state.session_factory() as session:
        exercise_count = int(
            await session.scalar(
                select(func.count())
                .select_from(ExerciseRecord)
                .where(ExerciseRecord.source == "preset_paper")
            )
            or 0
        )
    assert exercise_count == 4


async def test_hybrid_append_excludes_recent_and_duplicates_and_respects_scope(
    preset_api: PresetHarness,
) -> None:
    h = preset_api
    scope = h.scope
    paper = await _create_and_publish(
        h,
        _kp_payload(
            h,
            "混合追加卷",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
        ),
    )
    paper_id = str(paper["id"])

    remaining = [
        *_basic_ids(h, 5, 7),
        h.q("loops_mid_00"),
        h.q("loops_mid_01"),
        h.q("loops_mid_02"),
        h.q("loops_mid_03"),
        h.q("loops_mid_04"),
        h.q("loops_judge_00"),
        h.q("loops_judge_01"),
        h.q("loops_judge_02"),
    ]
    available_judge = h.q("loops_judge_00")
    hash_duplicate = h.q("loops_basic_05")
    cosine_duplicate = h.q("loops_mid_00")
    recent_ids = [
        value
        for value in remaining
        if value not in {available_judge, hash_duplicate, cosine_duplicate}
    ]
    for question_id in recent_ids:
        await _add_recent_answer(
            h,
            user_id=scope.first_user,
            question_id=question_id,
        )

    preset_first = _basic_ids(h, 0, 5)[0]
    embedding = [1.0] + [0.0] * 1023
    await _update_question(h, preset_first, embedding=embedding)
    await _update_question(h, cosine_duplicate, embedding=embedding)
    await _update_question(
        h,
        hash_duplicate,
        normalized_stem_hash=hashlib.sha256(
            "预置卷测试题 loops_basic_00".encode()
        ).hexdigest(),
    )

    hybrid = await _start(
        h,
        paper_id,
        key="preset-hybrid-key-000001",
        append_weak_count=5,
    )
    assert hybrid.status_code == 201, hybrid.text
    hybrid_body = hybrid.json()
    assert hybrid_body["mode"] == "hybrid"
    assert hybrid_body["append_requested"] == 5
    assert hybrid_body["appended_count"] == 2
    assert hybrid_body["item_count"] == 7
    exercise_id = hybrid_body["exercise_id"]

    async with h.app.state.session_factory() as session:
        rows = list(
            await session.scalars(
                select(ExerciseItemRecord)
                .where(ExerciseItemRecord.exercise_id == UUID(exercise_id))
                .order_by(ExerciseItemRecord.seq)
            )
        )
        assert [row.seq for row in rows] == [1, 2, 3, 4, 5, 6, 7]
        assert [row.question_id for row in rows[:5]] == _basic_ids(h, 0, 5)
        assert {row.question_id for row in rows[5:]} == {
            available_judge,
            h.q("short_00"),
        }
        assert all(
            row.snapshot["paper_source"] == "preset" for row in rows[:5]
        )
        assert all(
            row.snapshot["paper_source"] == "personal_weak"
            for row in rows[5:]
        )
        short_row = next(
            row for row in rows[5:] if row.question_id == h.q("short_00")
        )
        assert short_row.snapshot["type"] == "short_answer"
        assert short_row.snapshot["answer"]["reference_answer"] == "参考答案内容"
        selected_ids = {row.question_id for row in rows}
        assert selected_ids.isdisjoint(set(recent_ids))
        assert hash_duplicate not in selected_ids
        assert cosine_duplicate not in selected_ids
        exercise = await session.get(ExerciseRecord, UUID(exercise_id))
        assert exercise is not None
        params = exercise.params_snapshot
        assert params["mode"] == "hybrid"
        assert params["append_requested"] == 5
        assert params["appended_count"] == 2
        assert params["source_counts"] == {"preset": 5, "personal_weak": 2}
        assert [entry["source"] for entry in params["item_sources"]] == [
            "preset",
            "preset",
            "preset",
            "preset",
            "preset",
            "personal_weak",
            "personal_weak",
        ]
    attempts = await _attempt_rows(h)
    assert attempts[0].mode == "hybrid"
    assert attempts[0].append_requested == 5
    assert attempts[0].appended_count == 2
    assert attempts[0].item_count == 7
    assert attempts[0].source_counts == {"preset": 5, "personal_weak": 2}

    pure = await _start(
        h,
        paper_id,
        key="preset-hybrid-key-000002",
        append_weak_count=0,
    )
    assert pure.status_code == 201, pure.text
    assert pure.json()["mode"] == "preset"
    assert pure.json()["appended_count"] == 0
    assert pure.json()["item_count"] == 5

    funcs_paper = await _create_and_publish(
        h,
        _kp_payload(
            h,
            "函数专项",
            [h.q(f"funcs_basic_{index:02d}") for index in range(5)],
            kp="kp_funcs",
            ratio=_basic_ratio(),
        ),
    )
    funcs_start = await _start(
        h,
        str(funcs_paper["id"]),
        key="preset-hybrid-key-000003",
        append_weak_count=5,
        auth=h.second_auth,
    )
    assert funcs_start.status_code == 201, funcs_start.text
    funcs_body = funcs_start.json()
    assert funcs_body["mode"] == "hybrid"
    assert funcs_body["appended_count"] == 3
    assert funcs_body["item_count"] == 8
    async with h.app.state.session_factory() as session:
        rows = list(
            await session.scalars(
                select(ExerciseItemRecord)
                .where(
                    ExerciseItemRecord.exercise_id
                    == UUID(funcs_body["exercise_id"])
                )
                .order_by(ExerciseItemRecord.seq)
            )
        )
        assert [row.seq for row in rows] == list(range(1, 9))
        assert {row.question_id for row in rows[5:]} == {
            h.q("funcs_mid_00"),
            h.q("funcs_mid_01"),
            h.q("funcs_adv_00"),
        }
        assert all(
            row.snapshot["paper_source"] == "personal_weak"
            for row in rows[5:]
        )
        assert all(
            row.snapshot["primary_knowledge_point_code"] == "func-def"
            for row in rows
        )

    type_paper = await _create_and_publish(
        h,
        {
            "title": "单选题型专练",
            "subject_id": str(scope.subject),
            "kind": "type_drill",
            "question_type": "single_choice",
            "target_count": 5,
            "difficulty_ratio": _basic_ratio(),
            "items": _items(
                h,
                "loops_basic_10",
                "loops_basic_11",
                "funcs_basic_00",
                "funcs_basic_01",
                "solo_00",
            ),
        },
    )
    type_start = await _start(
        h,
        str(type_paper["id"]),
        key="preset-hybrid-key-000004",
        append_weak_count=5,
        auth=h.second_auth,
    )
    assert type_start.status_code == 201, type_start.text
    type_body = type_start.json()
    assert type_body["mode"] == "hybrid"
    assert type_body["appended_count"] == 5
    assert type_body["item_count"] == 10
    async with h.app.state.session_factory() as session:
        rows = list(
            await session.scalars(
                select(ExerciseItemRecord)
                .where(
                    ExerciseItemRecord.exercise_id
                    == UUID(type_body["exercise_id"])
                )
                .order_by(ExerciseItemRecord.seq)
            )
        )
        assert all(
            row.snapshot["type"] == "single_choice" for row in rows
        )
        assert all(
            row.snapshot["paper_source"] == "personal_weak"
            for row in rows[5:]
        )


async def test_validity_repair_replacement_and_revision(
    preset_api: PresetHarness,
) -> None:
    h = preset_api
    paper = await _create_and_publish(
        h,
        _kp_payload(
            h,
            "修复替换卷",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
        ),
    )
    paper_id = UUID(str(paper["id"]))
    suspended = _basic_ids(h, 0, 5)[0]
    await _update_question(h, suspended, status="suspended")

    detail_resp = await h.client.get(
        f"/api/v1/preset-papers/{paper_id}", headers=h.first_auth
    )
    assert detail_resp.status_code == 200, detail_resp.text
    detail = detail_resp.json()
    assert detail["replaced_count"] == 1
    detail_items = detail["items"]
    assert detail_items[0]["seq"] == 1
    new_question_id = UUID(detail_items[0]["question_id"])
    assert new_question_id != suspended
    allowed_replacements = set(_basic_ids(h, 5, 7)) | {
        h.q(f"loops_judge_{index:02d}") for index in range(3)
    } | {h.q("short_00")}
    assert new_question_id in allowed_replacements
    assert detail_items[0]["knowledge_point_code"] == "loop-basic"
    assert detail_items[0]["difficulty"] == "basic"

    row = await _paper_row(h, paper_id)
    assert row.version == 3
    assert row.last_validated_at is not None
    assert row.status == "published"
    items = await _item_rows(h, paper_id)
    assert items[0].question_id == new_question_id
    assert items[0].question_version == 1
    assert items[0].add_way == "replaced"

    audits = await _audit_actions(h)
    auto_audit = next(
        record for record in audits if record.action == "auto_replace"
    )
    assert auto_audit.actor_id is None
    assert auto_audit.target_id == paper_id
    assert auto_audit.after["invalid_count"] == 0
    assert auto_audit.after["replacements"] == [
        {
            "seq": 1,
            "old_question_id": str(suspended),
            "new_question_id": str(new_question_id),
        }
    ]
    assert auto_audit.before["status"] == "published"
    assert auto_audit.before["version"] == 2

    second_open = await h.client.get(
        f"/api/v1/preset-papers/{paper_id}", headers=h.first_auth
    )
    assert second_open.json()["replaced_count"] == 0

    admin_detail = (
        await h.client.get(
            f"/api/v1/admin/preset-papers/{paper_id}", headers=h.admin_auth
        )
    ).json()
    assert admin_detail["validation"]["passed"] is True
    assert admin_detail["items"][0]["add_way"] == "replaced"
    assert admin_detail["items"][0]["question_id"] == str(new_question_id)

    draft = await _create_paper(
        h,
        _kp_payload(
            h,
            "修订失效卷",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
        ),
    )
    draft_id = UUID(str(draft["id"]))
    revised = h.q("loops_basic_00")
    await _update_question(h, revised, version=5, quality_score=Decimal("5.00"))
    validate_resp = await h.client.post(
        f"/api/v1/admin/preset-papers/{draft_id}/validate",
        headers=h.admin_auth,
    )
    assert validate_resp.status_code == 200, validate_resp.text
    validated = validate_resp.json()
    assert validated["status"] == "draft"
    assert validated["version"] == 2
    assert validated["replaced_count"] == 1
    assert validated["invalid_count"] == 0
    assert validated["items"][0]["question_id"] != str(revised)
    assert validated["items"][0]["add_way"] == "replaced"
    assert validated["validation"]["passed"] is True
    audit_validates = [
        record
        for record in await _audit_actions(h)
        if record.action == "validate"
    ]
    assert len(audit_validates) == 1
    assert audit_validates[0].actor_id == h.scope.admin
    assert audit_validates[0].after["replaced_count"] == 1
    assert audit_validates[0].after["passed"] is True


async def test_publish_repairs_draft_and_auto_offline_without_candidates(
    preset_api: PresetHarness,
) -> None:
    h = preset_api
    scope = h.scope
    repairable = await _create_paper(
        h,
        _kp_payload(
            h,
            "发布前修复",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
        ),
    )
    repairable_id = UUID(str(repairable["id"]))
    broken = h.q("loops_basic_00")
    await _update_question(h, broken, status="suspended")
    publish_resp = await h.client.post(
        f"/api/v1/admin/preset-papers/{repairable_id}/publish",
        headers=h.admin_auth,
        json={"expected_version": 1},
    )
    assert publish_resp.status_code == 200, publish_resp.text
    published = publish_resp.json()
    assert published["status"] == "published"
    assert published["version"] == 3
    assert published["replaced_count"] == 1
    assert published["validation"]["passed"] is True
    assert published["items"][0]["question_id"] != str(broken)
    assert published["items"][0]["add_way"] == "replaced"

    solo_paper = await _create_and_publish(
        h,
        _kp_payload(
            h,
            "自动下架卷",
            [h.q(f"solo_{index:02d}") for index in range(5)],
            kp="kp_solo",
            ratio=_basic_ratio(),
        ),
    )
    solo_id = UUID(str(solo_paper["id"]))
    solo_broken = h.q("solo_00")
    await _update_question(h, solo_broken, status="suspended")

    unavailable = await h.client.get(
        f"/api/v1/preset-papers/{solo_id}", headers=h.first_auth
    )
    assert unavailable.status_code == 409, unavailable.text
    assert unavailable.json()["code"] == "PRESET_PAPER_UNAVAILABLE"
    assert (
        unavailable.json()["message"]
        == "该预置卷存在无法替换的失效题，已自动下架待维护。"
    )
    row = await _paper_row(h, solo_id)
    assert row.status == "maintenance"
    assert row.version == 3
    assert row.last_validated_at is not None
    audits = await _audit_actions(h)
    maintenance_audit = [
        record
        for record in audits
        if record.action == "auto_replace"
        and record.target_id == solo_id
    ]
    assert len(maintenance_audit) == 1
    assert maintenance_audit[0].actor_id is None
    assert maintenance_audit[0].after["invalid_count"] == 1
    assert maintenance_audit[0].after["status"] == "maintenance"
    assert maintenance_audit[0].after["replacements"] == []

    shelf = (
        await h.client.get(
            "/api/v1/preset-papers",
            headers=h.first_auth,
            params={"size": 50},
        )
    ).json()
    assert str(solo_id) not in {
        item["id"] for item in shelf["items"]
    }
    not_found = await h.client.get(
        f"/api/v1/preset-papers/{solo_id}", headers=h.first_auth
    )
    assert not_found.status_code == 404
    assert not_found.json()["code"] == "PRESET_PAPER_NOT_FOUND"

    validate_resp = await h.client.post(
        f"/api/v1/admin/preset-papers/{solo_id}/validate",
        headers=h.admin_auth,
    )
    assert validate_resp.status_code == 200, validate_resp.text
    validated = validate_resp.json()
    assert validated["status"] == "maintenance"
    assert validated["replaced_count"] == 0
    assert validated["invalid_count"] == 1
    assert _issue_codes(validated) == ["question_unavailable"]

    publish_maintenance = await h.client.post(
        f"/api/v1/admin/preset-papers/{solo_id}/publish",
        headers=h.admin_auth,
        json={"expected_version": 3},
    )
    assert publish_maintenance.status_code == 422, publish_maintenance.text
    assert publish_maintenance.json()["code"] == "PRESET_PAPER_INVALID"
    still = await _paper_row(h, solo_id)
    assert still.status == "maintenance"

    solo2_paper = await _create_and_publish(
        h,
        _kp_payload(
            h,
            "开练自动下架卷",
            [h.q(f"solo2_{index:02d}") for index in range(5)],
            kp="kp_solo2",
            ratio=_basic_ratio(),
        ),
    )
    solo2_id = UUID(str(solo2_paper["id"]))
    await _update_question(h, h.q("solo2_00"), status="suspended")
    start_unavailable = await _start(
        h,
        str(solo2_id),
        key="preset-unavailable-key-0001",
        append_weak_count=0,
    )
    assert start_unavailable.status_code == 409, start_unavailable.text
    assert start_unavailable.json()["code"] == "PRESET_PAPER_UNAVAILABLE"
    solo2_row = await _paper_row(h, solo2_id)
    assert solo2_row.status == "maintenance"
    async with h.app.state.session_factory() as session:
        preset_exercises = int(
            await session.scalar(
                select(func.count())
                .select_from(ExerciseRecord)
                .where(ExerciseRecord.source == "preset_paper")
            )
            or 0
        )
        preset_attempts = int(
            await session.scalar(
                select(func.count()).select_from(PresetPaperAttemptRecord)
            )
            or 0
        )
        records = int(
            await session.scalar(
                select(func.count())
                .select_from(IdempotencyRecord)
                .where(IdempotencyRecord.operation == PRESET_START_OPERATION)
            )
            or 0
        )
    assert preset_exercises == 0
    assert preset_attempts == 0
    assert records == 0

    scope_invalid_paper = await _create_and_publish(
        h,
        _kp_payload(
            h,
            "范围失效卷",
            _basic_ids(h, 5, 5),
            ratio=_basic_ratio(),
            sort_no=2,
        ),
    )
    scope_invalid_id = UUID(str(scope_invalid_paper["id"]))
    async with h.app.state.session_factory() as session:
        await session.execute(
            update(KnowledgePointRecord)
            .where(KnowledgePointRecord.id == scope.kp_loops)
            .values(is_active=False)
        )
        await session.commit()
    scope_validate = await h.client.post(
        f"/api/v1/admin/preset-papers/{scope_invalid_id}/validate",
        headers=h.admin_auth,
    )
    assert scope_validate.status_code == 200, scope_validate.text
    scope_body = scope_validate.json()
    assert scope_body["status"] == "maintenance"
    assert scope_body["invalid_count"] == 0
    assert scope_body["validation"]["passed"] is False
    assert "scope_unavailable" in _issue_codes(scope_body)
    assert _issue_codes(scope_body).count("scope_unavailable") == 1


async def test_start_repairs_before_creating_exercise(
    preset_api: PresetHarness,
) -> None:
    h = preset_api
    paper = await _create_and_publish(
        h,
        _kp_payload(
            h,
            "开练修复卷",
            _basic_ids(h, 0, 5),
            ratio=_basic_ratio(),
        ),
    )
    paper_id = str(paper["id"])
    suspended = h.q("loops_basic_00")
    await _update_question(h, suspended, status="suspended")
    response = await _start(
        h,
        paper_id,
        key="preset-repair-start-00001",
        append_weak_count=0,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["replaced_count"] == 1
    assert body["item_count"] == 5

    async with h.app.state.session_factory() as session:
        rows = list(
            await session.scalars(
                select(ExerciseItemRecord)
                .where(
                    ExerciseItemRecord.exercise_id
                    == UUID(body["exercise_id"])
                )
                .order_by(ExerciseItemRecord.seq)
            )
        )
        assert len(rows) == 5
        assert rows[0].question_id != suspended
        allowed_replacements = set(_basic_ids(h, 5, 7)) | {
            h.q(f"loops_judge_{index:02d}") for index in range(3)
        } | {h.q("short_00")}
        assert rows[0].question_id in allowed_replacements
    attempts = await _attempt_rows(h)
    assert attempts[0].replaced_count == 1
    row = await _paper_row(h, UUID(paper_id))
    assert row.version == 3
    assert row.status == "published"


async def test_admin_questions_filters_exclusions_and_order(
    preset_api: PresetHarness,
) -> None:
    h = preset_api
    scope = h.scope

    default = await h.client.get(
        "/api/v1/admin/questions",
        headers=h.admin_auth,
        params={"subject_id": str(scope.subject), "size": 50},
    )
    assert default.status_code == 200, default.text
    body = default.json()
    assert body["total"] == 42
    question_ids = {item["question_id"] for item in body["items"]}
    assert str(h.q("private_00")) not in question_ids
    assert str(h.q("suspended_00")) not in question_ids
    assert str(h.q("deleted_00")) not in question_ids
    assert str(h.q("short_00")) in question_ids
    assert str(h.q("inactive_00")) not in question_ids
    assert str(h.q("other_00")) not in question_ids
    assert str(h.q("nested_dual")) in question_ids
    first_item = body["items"][0]
    assert set(first_item) == {
        "question_id",
        "type",
        "stem",
        "options",
        "answer",
        "analysis",
        "error_cause_hint",
        "difficulty",
        "bloom_level",
        "primary_knowledge_point",
        "version",
        "quality_score",
        "created_at",
    }
    assert first_item["primary_knowledge_point"]["code"]

    inactive_subject = await h.client.get(
        "/api/v1/admin/questions",
        headers=h.admin_auth,
        params={"subject_id": str(scope.subject_inactive)},
    )
    assert inactive_subject.status_code == 200
    assert inactive_subject.json()["total"] == 0

    missing_subject = await h.client.get(
        "/api/v1/admin/questions",
        headers=h.admin_auth,
    )
    assert missing_subject.status_code == 422

    forbidden = await h.client.get(
        "/api/v1/admin/questions",
        headers=h.first_auth,
        params={"subject_id": str(scope.subject)},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "ADMIN_REQUIRED"

    by_any_relation = await h.client.get(
        "/api/v1/admin/questions",
        headers=h.admin_auth,
        params={
            "subject_id": str(scope.subject),
            "knowledge_point_id": str(scope.kp_loops),
            "size": 50,
        },
    )
    any_ids = {
        item["question_id"] for item in by_any_relation.json()["items"]
    }
    assert str(h.q("nested_dual")) in any_ids
    expected_any = {
        str(h.q(f"loops_basic_{index:02d}")) for index in range(12)
    } | {
        str(h.q(f"loops_mid_{index:02d}")) for index in range(5)
    } | {
        str(h.q(f"loops_judge_{index:02d}")) for index in range(3)
    } | {str(h.q("nested_dual")), str(h.q("short_00"))}
    assert any_ids == expected_any

    by_type = await h.client.get(
        "/api/v1/admin/questions",
        headers=h.admin_auth,
        params={
            "subject_id": str(scope.subject),
            "question_type": "judge",
            "size": 50,
        },
    )
    assert {
        item["question_id"] for item in by_type.json()["items"]
    } == {str(h.q(f"loops_judge_{index:02d}")) for index in range(3)}

    for invalid_type in ("essay", "bogus"):
        bad_type = await h.client.get(
            "/api/v1/admin/questions",
            headers=h.admin_auth,
            params={
                "subject_id": str(scope.subject),
                "question_type": invalid_type,
            },
        )
        assert bad_type.status_code == 422, bad_type.text
        assert bad_type.json()["code"] == "VALIDATION_ERROR"

    by_difficulty = await h.client.get(
        "/api/v1/admin/questions",
        headers=h.admin_auth,
        params={
            "subject_id": str(scope.subject),
            "difficulty": "advanced",
        },
    )
    assert [item["question_id"] for item in by_difficulty.json()["items"]] == [
        str(h.q("funcs_adv_00"))
    ]

    search = await h.client.get(
        "/api/v1/admin/questions",
        headers=h.admin_auth,
        params={
            "subject_id": str(scope.subject),
            "search": "loops_judge_01",
        },
    )
    assert [item["question_id"] for item in search.json()["items"]] == [
        str(h.q("loops_judge_01"))
    ]
    search_escape = await h.client.get(
        "/api/v1/admin/questions",
        headers=h.admin_auth,
        params={
            "subject_id": str(scope.subject),
            "search": "%",
        },
    )
    assert search_escape.json()["total"] == 0

    paged = await h.client.get(
        "/api/v1/admin/questions",
        headers=h.admin_auth,
        params={"subject_id": str(scope.subject), "page": 2, "size": 5},
    )
    paged_body = paged.json()
    assert paged_body["total"] == 42
    assert paged_body["page"] == 2
    assert paged_body["size"] == 5
    assert len(paged_body["items"]) == 5
    assert {
        item["question_id"] for item in paged_body["items"]
    }.isdisjoint({item["question_id"] for item in body["items"][:5]})

    async with h.app.state.session_factory() as session:
        await session.execute(
            update(QuestionRecord)
            .where(
                QuestionRecord.id.in_(
                    [h.q("funcs_adv_00"), h.q("funcs_mid_00")]
                )
            )
            .values(quality_score=None)
        )
        await session.commit()
    ordered = await h.client.get(
        "/api/v1/admin/questions",
        headers=h.admin_auth,
        params={"subject_id": str(scope.subject), "size": 50},
    )
    ordered_ids = [item["question_id"] for item in ordered.json()["items"]]
    null_ids = {str(h.q("funcs_adv_00")), str(h.q("funcs_mid_00"))}
    assert set(ordered_ids[-2:]) == null_ids
    quality_scores = [
        item["quality_score"] for item in ordered.json()["items"][:-2]
    ]
    assert all(
        left is not None and right is not None and left >= right
        for left, right in zip(quality_scores, quality_scores[1:], strict=False)
    )


async def test_shelf_queries_are_constant_and_detail_repair_is_batched(
    preset_api: PresetHarness,
) -> None:
    h = preset_api
    scope = h.scope
    published_ids: list[UUID] = []
    for index in range(3):
        paper = await _create_and_publish(
            h,
            _kp_payload(
                h,
                f"查询计数卷{index}",
                _basic_ids(h, 0, 5),
                ratio=_basic_ratio(),
                sort_no=index,
            ),
        )
        published_ids.append(UUID(str(paper["id"])))
    await _start(
        h,
        str(published_ids[0]),
        key="preset-query-count-key-01",
        append_weak_count=0,
    )

    engine = h.app.state.engine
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
        async with h.app.state.session_factory() as session:
            store = SqlAlchemyPresetPaperStore(session)
            page = await store.list_shelf(
                user_id=scope.first_user,
                filters=PresetShelfFilters(),
                page=1,
                size=12,
                now=datetime.now(UTC),
            )
        shelf_queries = list(statements)
        assert len(page.items) == 3
        assert page.total == 3
        assert len(shelf_queries) == 3

        statements.clear()
        async with h.app.state.session_factory() as session:
            store = SqlAlchemyPresetPaperStore(session)
            detail = await store.get_detail(
                user_id=scope.first_user,
                paper_id=published_ids[0],
                now=datetime.now(UTC),
            )
        detail_queries = list(statements)
        assert len(detail.items) == 5
        assert detail.replaced_count == 0
        assert len(detail_queries) <= 16

        await _update_question(h, h.q("loops_basic_00"), status="suspended")
        statements.clear()
        async with h.app.state.session_factory() as session:
            store = SqlAlchemyPresetPaperStore(session)
            repaired = await store.get_detail(
                user_id=scope.first_user,
                paper_id=published_ids[0],
                now=datetime.now(UTC),
            )
        repair_queries = list(statements)
        assert repaired.replaced_count == 1
        assert len(repair_queries) <= 22
    finally:
        event.remove(
            engine.sync_engine,
            "before_cursor_execute",
            before_cursor_execute,
        )


async def test_workbook_service_unchanged_after_snapshot_extraction(
    preset_api: PresetHarness,
) -> None:
    h = preset_api
    scope = h.scope
    now = datetime.now(UTC)
    command = PaperRequest(
        subject_id=scope.subject,
        strategy=PaperStrategy.MASTERY_DRIVEN,
        total_count=5,
        chapter_ids=(),
        knowledge_point_ids=(scope.kp_loops,),
    )
    async with h.app.state.session_factory() as session:
        service = WorkbookService(
            store=SqlAlchemyWorkbookStore(session),
            clock=_FixedClock(now),
        )
        preview = await service.preview(
            user_id=scope.first_user,
            command=command,
        )
        assert len(preview.items) == 5
        assert preview.report.actual_count == 5
    async with h.app.state.session_factory() as session:
        service = WorkbookService(
            store=SqlAlchemyWorkbookStore(session),
            clock=_FixedClock(now),
        )
        created = await service.create(
            user_id=scope.first_user,
            idempotency_key="workbook-preset-regression-01",
            command=command,
            question_ids=tuple(item.question_id for item in preview.items),
        )
        exercise = await session.get(ExerciseRecord, created.exercise_id)
        assert exercise is not None
        assert exercise.source == "workbook"
        rows = list(
            await session.scalars(
                select(ExerciseItemRecord)
                .where(ExerciseItemRecord.exercise_id == created.exercise_id)
                .order_by(ExerciseItemRecord.seq)
            )
        )
        assert len(rows) == 5
        for row in rows:
            assert "paper_source" not in row.snapshot
            assert row.snapshot["disclaimer"] == "AI 生成，仅供练习参考"


class _FixedClock:
    def __init__(self, value: datetime) -> None:
        self._value = value

    def now(self) -> datetime:
        return self._value


def test_difficulty_enum_matches_schema() -> None:
    assert [value.value for value in Difficulty] == [
        "basic",
        "intermediate",
        "advanced",
    ]


@pytest.mark.asyncio
async def test_type_drill_papers_accept_reference_question_types(
    preset_api: PresetHarness,
) -> None:
    h = preset_api
    scope = h.scope
    now = datetime.now(UTC)
    created: dict[str, list[UUID]] = {"short_answer": [], "coding": []}
    async with h.app.state.session_factory() as session:
        records: list[QuestionRecord] = []
        links: list[QuestionKnowledgePointRecord] = []
        for question_type in ("short_answer", "coding"):
            for index in range(5):
                question_id = uuid4()
                created[question_type].append(question_id)
                records.append(
                    _question(
                        question_id,
                        subject_id=scope.subject,
                        owner_id=scope.admin,
                        question_type=question_type,
                        difficulty="basic",
                        bloom_level="understand",
                        stem=f"题型专练 {question_type} {index}",
                        created_at=now - timedelta(seconds=index + 1),
                    )
                )
                links.append(
                    QuestionKnowledgePointRecord(
                        question_id=question_id,
                        knowledge_point_id=scope.kp_loops,
                        subject_id=scope.subject,
                        is_primary=True,
                    )
                )
        session.add_all(records)
        await session.flush()
        session.add_all(links)
        await session.commit()

    for question_type, label in (("short_answer", "简答题"), ("coding", "代码编写题")):
        payload = {
            "title": f"{label}题型专练",
            "subject_id": str(scope.subject),
            "kind": "type_drill",
            "question_type": question_type,
            "target_count": 5,
            "difficulty_ratio": _basic_ratio(),
            "items": [
                {"question_id": str(question_id)}
                for question_id in created[question_type]
            ],
        }
        paper = await _create_and_publish(h, payload)
        assert paper["kind"] == "type_drill"
        assert paper["question_type"] == question_type
        started = await _start(
            h,
            str(paper["id"]),
            key=f"preset-reference-{question_type}-0001",
            append_weak_count=0,
        )
        assert started.status_code == 201, started.text
        body = started.json()
        assert body["item_count"] == 5
        async with h.app.state.session_factory() as session:
            rows = list(
                await session.scalars(
                    select(ExerciseItemRecord)
                    .where(
                        ExerciseItemRecord.exercise_id
                        == UUID(body["exercise_id"])
                    )
                    .order_by(ExerciseItemRecord.seq)
                )
            )
            assert len(rows) == 5
            for row in rows:
                snapshot = row.snapshot
                assert snapshot["type"] == question_type
                answer = snapshot["answer"]
                assert isinstance(answer, dict)
                assert len(answer["reference_points"]) == 3
                assert answer["reference_answer"] == "参考答案内容"
