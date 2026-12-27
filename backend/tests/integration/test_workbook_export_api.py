from __future__ import annotations

import asyncio
import hashlib
import io
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote
from uuid import UUID, uuid4

import fitz
import httpx
import pytest
from docx import Document
from sqlalchemy import select

from app.application.export_worker import process_next_export_task
from app.core.config import Settings
from app.core.security import PasswordHasher
from app.infrastructure.db import UserRecord
from app.infrastructure.document_storage import LocalDocumentStorage
from app.infrastructure.export.pdf_renderer import create_pdf_renderer
from app.infrastructure.generation_models import (
    GenerationTaskRecord,
    IdempotencyRecord,
)
from app.infrastructure.generation_store import SqlAlchemyGenerationTaskStore
from app.infrastructure.knowledge_models import (
    ChapterRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.preset_models import PresetPaperRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.workbook_export_models import (
    WorkbookFileRecord,
    WorkbookRecord,
)
from app.infrastructure.workbook_export_store import SqlAlchemyWorkbookExportStore
from app.interfaces.http.app import create_app

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "export integration password"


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
class ExportScope:
    admin: UUID
    student: UUID
    other: UUID
    subject: UUID
    chapter: UUID
    kp: UUID
    questions: tuple[UUID, ...]


@dataclass(frozen=True)
class ExportHarness:
    client: httpx.AsyncClient
    app: object
    settings: Settings
    scope: ExportScope
    admin_auth: dict[str, str]
    student_auth: dict[str, str]
    other_auth: dict[str, str]
    storage: LocalDocumentStorage

    @property
    def sessions(self):
        return self.app.state.session_factory


def _question_record(
    question_id: UUID,
    *,
    subject_id: UUID,
    owner_id: UUID,
    index: int,
    now: datetime,
) -> QuestionRecord:
    stem = f"循环结构导出测试题 {index:02d}"
    return QuestionRecord(
        id=question_id,
        parent_question_id=None,
        subject_id=subject_id,
        type="single_choice",
        stem=stem,
        normalized_stem_hash=hashlib.sha256(stem.encode()).hexdigest(),
        options=[
            {"key": "A", "text": "选项 A"},
            {"key": "B", "text": "选项 B"},
            {"key": "C", "text": "选项 C"},
            {"key": "D", "text": "选项 D"},
        ],
        answer={
            "correct_keys": ["A"],
            "blank_answers": [],
            "judge_value": None,
            "reference_points": [],
        },
        analysis="本模块解析说明",
        error_cause_hint="错因提示",
        difficulty="basic",
        bloom_level="understand",
        self_assessed_difficulty="basic",
        payload={},
        owner_id=owner_id,
        visibility="public",
        source="ai",
        source_model="deepseek-flash",
        quality_score=Decimal("4.00"),
        quality_detail={"total": 4.0},
        status="active",
        version=1,
        embedding=None,
        embedding_model=None,
        embedding_dimension=None,
        is_deleted=False,
        created_by=owner_id,
        created_at=now - timedelta(seconds=100 - index),
        updated_at=now - timedelta(seconds=100 - index),
    )


def _exercise_item_payload(
    *,
    seq: int,
    question_id: UUID,
    paper_source: str | None,
    difficulty: str = "basic",
) -> dict[str, object]:
    return {
        "type": "single_choice",
        "stem": f"练习冻结题干 {seq}",
        "options": [
            {"key": "A", "text": "选项 A"},
            {"key": "B", "text": "选项 B"},
            {"key": "C", "text": "选项 C"},
            {"key": "D", "text": "选项 D"},
        ],
        "answer": {
            "correct_keys": ["A"],
            "blank_answers": [],
            "judge_value": None,
            "reference_points": [],
        },
        "analysis": "练习解析",
        "error_cause_hint": "错因提示",
        "difficulty": difficulty,
        "bloom_level": "understand",
        "self_assessed_difficulty": difficulty,
        "knowledge_point_codes": ["loops.for"],
        "primary_knowledge_point_code": "loops.for",
        "paper_source": paper_source,
    }


async def _sign_in(client: httpx.AsyncClient, login: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login",
        json={"login": login, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
async def export_api(
    empty_test_database: None,
    test_database_url: str,
    tmp_path: Path,
) -> AsyncIterator[ExportHarness]:
    migrate(test_database_url)
    settings = Settings.load().model_copy(
        update={
            "database_url": test_database_url,
            "storage_root": tmp_path / "storage",
            "llm_provider": "deterministic_fake",
            "embedding_provider": "deterministic_fake",
        }
    )
    app = create_app(settings)
    admin = uuid4()
    student = uuid4()
    other = uuid4()
    subject = uuid4()
    chapter = uuid4()
    kp = uuid4()
    now = datetime.now(UTC)
    password_hash = PasswordHasher().hash(PASSWORD)
    question_ids = [uuid4() for _ in range(8)]
    async with app.state.session_factory() as session:
        session.add_all(
            [
                UserRecord(
                    id=admin,
                    login="export-admin@example.com",
                    password_hash=password_hash,
                    role="admin",
                    status="active",
                ),
                UserRecord(
                    id=student,
                    login="export-student@example.com",
                    password_hash=password_hash,
                    role="student",
                    status="active",
                ),
                UserRecord(
                    id=other,
                    login="export-other@example.com",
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
                code="python-export",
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
        session.add_all(
            [
                _question_record(
                    question_id,
                    subject_id=subject,
                    owner_id=admin,
                    index=index,
                    now=now,
                )
                for index, question_id in enumerate(question_ids)
            ]
        )
        await session.flush()
        session.add_all(
            [
                QuestionKnowledgePointRecord(
                    question_id=question_id,
                    knowledge_point_id=kp,
                    subject_id=subject,
                    is_primary=True,
                )
                for question_id in question_ids
            ]
        )
        await session.commit()
    scope = ExportScope(
        admin=admin,
        student=student,
        other=other,
        subject=subject,
        chapter=chapter,
        kp=kp,
        questions=tuple(question_ids),
    )
    transport = httpx.ASGITransport(app=app)
    storage = LocalDocumentStorage(settings.storage_root)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        admin_auth = await _sign_in(client, "export-admin@example.com")
        student_auth = await _sign_in(client, "export-student@example.com")
        other_auth = await _sign_in(client, "export-other@example.com")
        yield ExportHarness(
            client=client,
            app=app,
            settings=settings,
            scope=scope,
            admin_auth=admin_auth,
            student_auth=student_auth,
            other_auth=other_auth,
            storage=storage,
        )
    await app.state.engine.dispose()


async def _publish_paper(
    h: ExportHarness,
    question_ids: list[UUID],
) -> UUID:
    payload = {
        "title": "循环结构专项",
        "subject_id": str(h.scope.subject),
        "kind": "type_drill",
        "intro": "不调用模型的预置练习卷",
        "target_count": len(question_ids),
        "question_type": "single_choice",
        "difficulty_ratio": {"basic": 100, "intermediate": 0, "advanced": 0},
        "items": [{"question_id": str(value)} for value in question_ids],
    }
    response = await h.client.post(
        "/api/v1/admin/preset-papers",
        headers=h.admin_auth,
        json=payload,
    )
    assert response.status_code == 201, response.text
    draft = response.json()
    publish = await h.client.post(
        f"/api/v1/admin/preset-papers/{draft['id']}/publish",
        headers=h.admin_auth,
        json={"expected_version": draft["version"]},
    )
    assert publish.status_code == 200, publish.text
    assert publish.json()["status"] == "published"
    return UUID(draft["id"])


async def _insert_exercise(
    h: ExportHarness,
    *,
    user_id: UUID,
    status: str,
    title: str = "循环专项开练",
    source: str = "preset_paper",
) -> UUID:
    exercise_id = uuid4()
    async with h.sessions() as session:
        session.add(
            ExerciseRecord(
                id=exercise_id,
                user_id=user_id,
                subject_id=h.scope.subject,
                source=source,
                params_snapshot={"paper_title": title},
                status=status,
                total_count=2,
                kp_scope_hash=None,
                offline_mode=True,
                started_at=datetime.now(UTC),
            )
        )
        await session.flush()
        session.add_all(
            [
                ExerciseItemRecord(
                    id=uuid4(),
                    exercise_id=exercise_id,
                    question_id=h.scope.questions[index],
                    snapshot=_exercise_item_payload(
                        seq=index + 1,
                        question_id=h.scope.questions[index],
                        paper_source="preset" if index == 0 else "personal_weak",
                        difficulty="basic" if index == 0 else "intermediate",
                    ),
                    seq=index + 1,
                )
                for index in range(2)
            ]
        )
        await session.commit()
    return exercise_id


async def _run_export_once(h: ExportHarness, *, use_real_pdf: bool) -> bool:
    renderer = create_pdf_renderer(h.settings) if use_real_pdf else None
    return await process_next_export_task(
        sessions=h.sessions,
        storage=h.storage,
        worker_id="export-test-worker",
        pdf_renderer=renderer,
    )


async def _create_export(
    h: ExportHarness,
    *,
    preset_paper_id: UUID | None = None,
    source: str = "preset_paper",
    source_id: UUID | None = None,
    formats: list[str] | None = None,
    key: str = "export-key-00000001",
    auth: dict[str, str] | None = None,
) -> httpx.Response:
    headers = dict(auth or h.student_auth)
    headers["Idempotency-Key"] = key
    body: dict[str, object] = {}
    if formats is not None:
        body["formats"] = formats
    if preset_paper_id is not None:
        return await h.client.post(
            f"/api/v1/preset-papers/{preset_paper_id}/export",
            headers=headers,
            json=body,
        )
    return await h.client.post(
        "/api/v1/workbooks",
        headers=headers,
        json={
            **body,
            "source": source,
            "source_id": str(source_id),
        },
    )


@pytest.mark.asyncio
async def test_preset_export_success_download_idempotency_and_isolation(
    export_api: ExportHarness,
) -> None:
    h = export_api
    paper_id = await _publish_paper(h, list(h.scope.questions[:5]))
    created = await _create_export(h, preset_paper_id=paper_id)
    assert created.status_code == 202, created.text
    body = created.json()
    workbook_id = body["workbook_id"]

    replay = await _create_export(h, preset_paper_id=paper_id)
    assert replay.status_code == 202
    assert replay.json() == body
    conflict = await _create_export(
        h, preset_paper_id=paper_id, formats=["docx"]
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_CONFLICT"
    active = await _create_export(
        h,
        preset_paper_id=paper_id,
        key="export-key-00000002",
    )
    assert active.status_code == 409
    assert active.json()["code"] == "EXPORT_ACTIVE_EXISTS"
    assert (await _create_export(h, preset_paper_id=paper_id, formats=[])).status_code == 422
    assert (
        await _create_export(h, preset_paper_id=paper_id, formats=["html"])
    ).status_code == 422
    missing_paper = await _create_export(
        h,
        preset_paper_id=uuid4(),
        formats=["docx"],
        key="missing-paper-000001",
    )
    assert missing_paper.status_code == 404
    assert missing_paper.json()["code"] == "PRESET_PAPER_NOT_FOUND"
    other_listing = await h.client.get("/api/v1/workbooks", headers=h.other_auth)
    assert other_listing.status_code == 200
    assert other_listing.json()["total"] == 0
    assert other_listing.json()["items"] == []
    missing_paper = await _create_export(
        h,
        preset_paper_id=uuid4(),
        formats=["docx"],
        key="missing-paper-000001",
    )
    assert missing_paper.status_code == 404
    assert missing_paper.json()["code"] == "PRESET_PAPER_NOT_FOUND"
    other_listing = await h.client.get("/api/v1/workbooks", headers=h.other_auth)
    assert other_listing.status_code == 200
    assert other_listing.json()["total"] == 0
    assert other_listing.json()["items"] == []

    listing = await h.client.get("/api/v1/workbooks", headers=h.student_auth)
    assert listing.status_code == 200
    item = listing.json()["items"][0]
    assert item["status"] == "pending"
    assert item["files"] == []
    assert "snapshot" not in item
    assert item["progress"] == {"done": 0, "total": 4}
    assert item["formats"] == ["docx", "pdf"]
    assert item["source"] == "preset_paper"

    not_ready = await h.client.get(
        f"/api/v1/workbooks/{workbook_id}/download",
        params={"kind": "question", "format": "docx"},
        headers=h.student_auth,
    )
    assert not_ready.status_code == 409
    assert not_ready.json()["code"] == "EXPORT_NOT_READY"

    other = await h.client.get(
        f"/api/v1/workbooks/{workbook_id}", headers=h.other_auth
    )
    assert other.status_code == 404
    assert other.json()["code"] == "WORKBOOK_NOT_FOUND"
    other_retry = await h.client.post(
        f"/api/v1/workbooks/{workbook_id}/retry", headers=h.other_auth
    )
    assert other_retry.status_code == 404
    assert other_retry.json()["code"] == "WORKBOOK_NOT_FOUND"

    renderer = create_pdf_renderer(h.settings)
    if renderer is None:
        pytest.skip("本机没有可用的 PDF 渲染器")
    processed = await _run_export_once(h, use_real_pdf=True)
    assert processed is True

    detail = await h.client.get(
        f"/api/v1/workbooks/{workbook_id}", headers=h.student_auth
    )
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["status"] == "succeeded"
    assert detail_body["progress"] == {"done": 4, "total": 4}
    assert detail_body["finished_at"] is not None
    assert len(detail_body["files"]) == 4
    assert {(f["kind"], f["format"]) for f in detail_body["files"]} == {
        ("question", "docx"),
        ("question", "pdf"),
        ("answer", "docx"),
        ("answer", "pdf"),
    }

    expected_date = datetime.now(UTC).astimezone(
        __import__("datetime").timezone(timedelta(hours=8))
    ).strftime("%Y-%m-%d")
    download = await h.client.get(
        f"/api/v1/workbooks/{workbook_id}/download",
        params={"kind": "question", "format": "docx"},
        headers=h.student_auth,
    )
    assert download.status_code == 200
    assert download.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    disposition = download.headers["content-disposition"]
    assert "filename*=UTF-8''" in disposition
    expected_name = (
        f"题目卷_Python 程序设计_{expected_date}_{workbook_id.replace('-', '')[:8]}.docx"
    )
    assert quote(expected_name, safe="") in disposition
    assert download.headers["cache-control"] == "private, no-store"
    document = Document(io.BytesIO(download.content))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                text += "\n" + "\n".join(p.text for p in cell.paragraphs)
    assert "循环结构专项" in text
    assert "答案：" not in text and "解析：" not in text and "考点：" not in text

    answer_download = await h.client.get(
        f"/api/v1/workbooks/{workbook_id}/download",
        params={"kind": "answer", "format": "pdf"},
        headers=h.student_auth,
    )
    assert answer_download.status_code == 200
    assert answer_download.headers["content-type"].startswith("application/pdf")
    pdf_doc = fitz.open(stream=answer_download.content, filetype="pdf")
    try:
        pdf_text = "\n".join(page.get_text() for page in pdf_doc)
    finally:
        pdf_doc.close()
    assert "答案卷" in pdf_text
    assert pdf_text.count("答案：") >= 5
    assert "解析：" in pdf_text and "考点：" in pdf_text

    assert (
        await h.client.get(
            f"/api/v1/workbooks/{workbook_id}/download",
            params={"kind": "answer", "format": "pdf"},
            headers=h.other_auth,
        )
    ).status_code == 404
    assert (
        await h.client.get(
            f"/api/v1/workbooks/{workbook_id}/download",
            params={"kind": "answer", "format": "pdf"},
        )
    ).status_code == 401

    retry_done = await h.client.post(
        f"/api/v1/workbooks/{workbook_id}/retry", headers=h.student_auth
    )
    assert retry_done.status_code == 409
    assert retry_done.json()["code"] == "WORKBOOK_STATE_INVALID"

    async with h.sessions() as session:
        idempotency = await session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.user_id == h.scope.student,
                IdempotencyRecord.idempotency_key == "export-key-00000001",
            )
        )
        assert idempotency is not None
        idempotency.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        await session.commit()
    renewed = await _create_export(h, preset_paper_id=paper_id)
    assert renewed.status_code == 202, renewed.text
    assert renewed.json()["workbook_id"] != workbook_id


@pytest.mark.asyncio
async def test_exercise_export_validation_snapshot_freeze_and_worker_docx(
    export_api: ExportHarness,
) -> None:
    h = export_api
    ongoing = await _insert_exercise(h, user_id=h.scope.student, status="ongoing")
    abandoned = await _insert_exercise(h, user_id=h.scope.student, status="abandoned")
    submitted = await _insert_exercise(h, user_id=h.scope.student, status="submitted")
    foreign = await _insert_exercise(h, user_id=h.scope.other, status="submitted")
    for index, (exercise_id, expected) in enumerate(
        ((ongoing, 409), (abandoned, 409), (foreign, 404))
    ):
        response = await _create_export(
            h,
            source="exercise",
            source_id=exercise_id,
            formats=["docx"],
            key=f"exercise-bad-{index}-{expected:04d}",
        )
        assert response.status_code == expected, response.text
        assert response.json()["code"] == (
            "WORKBOOK_SOURCE_INVALID" if expected == 409 else "EXERCISE_NOT_FOUND"
        )

    created = await _create_export(
        h,
        source="exercise",
        source_id=submitted,
        formats=["docx"],
        key="exercise-ok-00000001",
    )
    assert created.status_code == 202, created.text
    workbook_id = created.json()["workbook_id"]
    detail = (
        await h.client.get(
            f"/api/v1/workbooks/{workbook_id}", headers=h.student_auth
        )
    ).json()
    assert detail["source"] == "exercise"
    assert detail["title"] == "循环专项开练"
    assert detail["subject_name"] == "Python 程序设计"
    assert detail["item_count"] == 2
    assert detail["formats"] == ["docx"]
    assert detail["progress"] == {"done": 0, "total": 2}
    assert "snapshot" not in detail

    # 冻结后修改题库题目不影响已创建导出的快照。
    async with h.sessions() as session:
        record = await session.get(QuestionRecord, h.scope.questions[0])
        assert record is not None
        record.stem = "冻结后已被修改"
        record.is_deleted = True
        await session.commit()

    assert await _run_export_once(h, use_real_pdf=False) is True
    done = (
        await h.client.get(
            f"/api/v1/workbooks/{workbook_id}", headers=h.student_auth
        )
    ).json()
    assert done["status"] == "succeeded"
    assert {(f["kind"], f["format"]) for f in done["files"]} == {
        ("question", "docx"),
        ("answer", "docx"),
    }
    answer = await h.client.get(
        f"/api/v1/workbooks/{workbook_id}/download",
        params={"kind": "answer", "format": "docx"},
        headers=h.student_auth,
    )
    assert answer.status_code == 200
    document = Document(io.BytesIO(answer.content))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                text += "\n" + "\n".join(p.text for p in cell.paragraphs)
    assert "练习冻结题干 1" in text
    assert "冻结后已被修改" not in text
    assert "预置题" in text and "个人薄弱题" in text
    assert "基础 1 题 / 提高 1 题 / 综合 0 题" in text
    assert "第 1 空" not in text
    missing_file = await h.client.get(
        f"/api/v1/workbooks/{workbook_id}/download",
        params={"kind": "answer", "format": "pdf"},
        headers=h.student_auth,
    )
    assert missing_file.status_code == 404
    assert missing_file.json()["code"] == "WORKBOOK_FILE_NOT_FOUND"


@pytest.mark.asyncio
async def test_ongoing_workbook_exercise_exports_but_other_ongoing_sources_stay_blocked(
    export_api: ExportHarness,
) -> None:
    h = export_api
    ongoing_workbook = await _insert_exercise(
        h,
        user_id=h.scope.student,
        status="ongoing",
        title="自动组卷练习册",
        source="workbook",
    )
    created = await _create_export(
        h,
        source="exercise",
        source_id=ongoing_workbook,
        formats=["docx"],
        key="workbook-ongoing-0001",
    )
    assert created.status_code == 202, created.text
    detail = (
        await h.client.get(
            f"/api/v1/workbooks/{created.json()['workbook_id']}",
            headers=h.student_auth,
        )
    ).json()
    assert detail["title"] == "自动组卷练习册"
    assert detail["item_count"] == 2
    assert await _run_export_once(h, use_real_pdf=False) is True

    for index, source in enumerate(("generation", "recommendation", "preset_paper")):
        blocked_exercise = await _insert_exercise(
            h,
            user_id=h.scope.student,
            status="ongoing",
            source=source,
        )
        blocked = await _create_export(
            h,
            source="exercise",
            source_id=blocked_exercise,
            formats=["docx"],
            key=f"other-ongoing-{index}-0001",
        )
        assert blocked.status_code == 409, (source, blocked.text)
        assert blocked.json()["code"] == "WORKBOOK_SOURCE_INVALID"

    submitted_workbook = await _insert_exercise(
        h,
        user_id=h.scope.student,
        status="submitted",
        source="workbook",
    )
    submitted = await _create_export(
        h,
        source="exercise",
        source_id=submitted_workbook,
        formats=["docx"],
        key="workbook-submitted-0001",
    )
    assert submitted.status_code == 202, submitted.text


@pytest.mark.asyncio
async def test_preset_repair_replacement_and_unavailable_creation(
    export_api: ExportHarness,
) -> None:
    h = export_api
    paper_id = await _publish_paper(h, list(h.scope.questions[:5]))
    async with h.sessions() as session:
        deleted_question = await session.get(QuestionRecord, h.scope.questions[0])
        assert deleted_question is not None
        deleted_question.is_deleted = True
        await session.commit()
    created = await _create_export(
        h,
        preset_paper_id=paper_id,
        formats=["docx"],
        key="repair-export-000001",
    )
    assert created.status_code == 202, created.text
    workbook_id = created.json()["workbook_id"]
    listing = await h.client.get("/api/v1/workbooks", headers=h.student_auth)
    item = next(
        row for row in listing.json()["items"] if row["id"] == workbook_id
    )
    assert item["replaced_count"] == 1
    async with h.sessions() as session:
        paper = await session.get(PresetPaperRecord, paper_id)
        assert paper is not None
        assert paper.status == "published"
        assert paper.version == 3
    assert await _run_export_once(h, use_real_pdf=False) is True
    done = (
        await h.client.get(
            f"/api/v1/workbooks/{workbook_id}", headers=h.student_auth
        )
    ).json()
    assert done["status"] == "succeeded"

    # 单独一门课程停用考点后，发布卷导出前修复将转待维护并提交，随后返回 409。
    async with h.sessions() as session:
        kp = await session.get(KnowledgePointRecord, h.scope.kp)
        assert kp is not None
        kp.is_active = False
        await session.commit()
    unavailable = await _create_export(
        h,
        preset_paper_id=paper_id,
        formats=["docx"],
        key="unavailable-00000001",
    )
    assert unavailable.status_code == 409, unavailable.text
    assert unavailable.json()["code"] == "PRESET_PAPER_UNAVAILABLE"
    async with h.sessions() as session:
        paper = await session.get(PresetPaperRecord, paper_id)
        assert paper is not None
        assert paper.status == "maintenance"
        workbook_count = len(
            list(
                await session.scalars(
                    select(WorkbookRecord).where(
                        WorkbookRecord.user_id == h.scope.student
                    )
                )
            )
        )
        assert workbook_count == 1


@pytest.mark.asyncio
async def test_worker_failure_retry_expiry_and_generation_isolation(
    export_api: ExportHarness,
) -> None:
    h = export_api
    paper_id = await _publish_paper(h, list(h.scope.questions[:5]))
    created = await _create_export(
        h,
        preset_paper_id=paper_id,
        formats=["pdf"],
        key="failure-export-0001",
    )
    assert created.status_code == 202, created.text
    workbook_id = created.json()["workbook_id"]
    task_id = UUID(created.json()["task_id"])

    # 导出任务不进入生成接口与生成 Worker 队列。
    assert (
        await h.client.get(
            f"/api/v1/generation-tasks/{task_id}", headers=h.student_auth
        )
    ).status_code == 404
    assert (
        await h.client.delete(
            f"/api/v1/generation-tasks/{task_id}", headers=h.student_auth
        )
    ).status_code == 404
    async with h.sessions() as session:
        claimed = await SqlAlchemyGenerationTaskStore(session).claim_task(
            "generation-test", global_limit=5, timeout_seconds=30
        )
        assert claimed is None
        task = await session.get(GenerationTaskRecord, task_id)
        assert task is not None and task.status == "pending"

    # PDF 渲染器缺失时任务失败并给出固定中文提示。
    assert await _run_export_once(h, use_real_pdf=False) is True
    failed = (
        await h.client.get(
            f"/api/v1/workbooks/{workbook_id}", headers=h.student_auth
        )
    ).json()
    assert failed["status"] == "failed"
    assert failed["error_code"] == "EXPORT_FAILED"
    assert failed["error_message"] == "PDF 渲染器不可用，请检查运行环境"
    assert failed["files"] == []
    download_failed = await h.client.get(
        f"/api/v1/workbooks/{workbook_id}/download",
        params={"kind": "question", "format": "pdf"},
        headers=h.student_auth,
    )
    assert download_failed.status_code == 409
    assert download_failed.json()["code"] == "EXPORT_FAILED"

    retry = await h.client.post(
        f"/api/v1/workbooks/{workbook_id}/retry", headers=h.student_auth
    )
    assert retry.status_code == 202, retry.text
    assert retry.json()["workbook_id"] == workbook_id
    async with h.sessions() as session:
        task = await session.get(GenerationTaskRecord, task_id)
        assert task is not None
        assert task.status == "pending"
        assert task.progress == {"done": 0, "total": 2}
    renderer = create_pdf_renderer(h.settings)
    if renderer is None:
        pytest.skip("本机没有可用的 PDF 渲染器")
    assert await _run_export_once(h, use_real_pdf=True) is True
    done = (
        await h.client.get(
            f"/api/v1/workbooks/{workbook_id}", headers=h.student_auth
        )
    ).json()
    assert done["status"] == "succeeded"
    assert len(done["files"]) == 2

    # 超时恢复：仅保留 pending 记录，随后模拟运行中心跳过期并重试。
    second = await _create_export(
        h,
        preset_paper_id=paper_id,
        formats=["docx"],
        key="expiry-export-00001",
    )
    assert second.status_code == 202, second.text
    second_workbook = second.json()["workbook_id"]
    second_task = UUID(second.json()["task_id"])
    async with h.sessions() as session:
        task = await session.get(GenerationTaskRecord, second_task)
        assert task is not None
        task.status = "running"
        task.worker_id = "crashed-worker"
        task.started_at = datetime.now(UTC) - timedelta(seconds=120)
        task.heartbeat_at = datetime.now(UTC) - timedelta(seconds=90)
        task.timeout_at = datetime.now(UTC) - timedelta(seconds=30)
        await session.commit()
    async with h.sessions() as session:
        expired = await SqlAlchemyWorkbookExportStore(
            session
        ).expire_stale_exports(
            now=datetime.now(UTC), heartbeat_timeout_seconds=30
        )
        assert len(expired) == 1
    expired_detail = (
        await h.client.get(
            f"/api/v1/workbooks/{second_workbook}", headers=h.student_auth
        )
    ).json()
    assert expired_detail["status"] == "failed"
    assert expired_detail["error_message"] == "导出超时，请重试"
    retry_expired = await h.client.post(
        f"/api/v1/workbooks/{second_workbook}/retry", headers=h.student_auth
    )
    assert retry_expired.status_code == 202
    assert await _run_export_once(h, use_real_pdf=False) is True
    recovered = (
        await h.client.get(
            f"/api/v1/workbooks/{second_workbook}", headers=h.student_auth
        )
    ).json()
    assert recovered["status"] == "succeeded"
    assert len(recovered["files"]) == 2
    async with h.sessions() as session:
        files = list(
            await session.scalars(
                select(WorkbookFileRecord).where(
                    WorkbookFileRecord.workbook_id == UUID(second_workbook)
                )
            )
        )
        assert len(files) == 2

@pytest.mark.asyncio
async def test_concurrent_retry_only_creates_one_pending_task(
    export_api: ExportHarness,
) -> None:
    h = export_api
    paper_id = await _publish_paper(h, list(h.scope.questions[:5]))
    created = await _create_export(
        h,
        preset_paper_id=paper_id,
        formats=["pdf"],
        key="concurrent-retry-001",
    )
    assert created.status_code == 202, created.text
    workbook_id = created.json()["workbook_id"]
    assert await _run_export_once(h, use_real_pdf=False) is True
    failed = (
        await h.client.get(
            f"/api/v1/workbooks/{workbook_id}", headers=h.student_auth
        )
    ).json()
    assert failed["status"] == "failed"
    assert failed["error_message"] == "PDF 渲染器不可用，请检查运行环境"

    responses = await asyncio.gather(
        h.client.post(
            f"/api/v1/workbooks/{workbook_id}/retry", headers=h.student_auth
        ),
        h.client.post(
            f"/api/v1/workbooks/{workbook_id}/retry", headers=h.student_auth
        ),
    )
    assert sorted(response.status_code for response in responses) == [202, 409]
    rejected = next(response for response in responses if response.status_code == 409)
    assert rejected.json()["code"] == "WORKBOOK_STATE_INVALID"

@pytest.mark.asyncio
async def test_preset_export_maps_malformed_content_to_source_invalid(
    export_api: ExportHarness,
) -> None:
    h = export_api
    paper_id = await _publish_paper(h, list(h.scope.questions[:5]))
    async with h.sessions() as session:
        broken = await session.get(QuestionRecord, h.scope.questions[0])
        assert broken is not None
        broken.answer = {
            "correct_keys": ["Z"],
            "blank_answers": [],
            "judge_value": None,
            "reference_points": [],
        }
        await session.commit()
    response = await _create_export(
        h,
        preset_paper_id=paper_id,
        formats=["docx"],
        key="malformed-preset-001",
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "WORKBOOK_SOURCE_INVALID"
    async with h.sessions() as session:
        count = len(
            list(
                await session.scalars(
                    select(WorkbookRecord).where(
                        WorkbookRecord.user_id == h.scope.student
                    )
                )
            )
        )
        assert count == 0


def _reference_exercise_payload(
    *,
    seq: int,
    question_type: str,
) -> dict[str, object]:
    if question_type == "coding":
        stem = "def sum_even(nums):\n    pass"
        answer = {
            "reference_points": ["遍历输入列表", "筛选偶数", "返回累加和"],
            "reference_answer": (
                "def sum_even(nums):\n"
                "    return sum(n for n in nums if n % 2 == 0)"
            ),
        }
        difficulty = "intermediate"
    else:
        stem = "说明 break 与 continue 的区别。"
        answer = {
            "reference_points": [
                "break 结束整个循环",
                "continue 跳过本次循环剩余语句",
                "区分二者适用场景",
            ],
            "reference_answer": "break 结束整个循环；continue 跳过本次循环剩余语句。",
        }
        difficulty = "basic"
    return {
        "type": question_type,
        "stem": stem,
        "options": [],
        "answer": answer,
        "analysis": "参考评分题解析",
        "error_cause_hint": "边界遗漏",
        "difficulty": difficulty,
        "bloom_level": "understand",
        "self_assessed_difficulty": difficulty,
        "knowledge_point_codes": ["loops.for"],
        "primary_knowledge_point_code": "loops.for",
        "paper_source": "preset",
    }


@pytest.mark.asyncio
async def test_exercise_export_renders_reference_questions_in_answer_docx(
    export_api: ExportHarness,
) -> None:
    h = export_api
    exercise_id = uuid4()
    async with h.sessions() as session:
        session.add(
            ExerciseRecord(
                id=exercise_id,
                user_id=h.scope.student,
                subject_id=h.scope.subject,
                source="preset_paper",
                params_snapshot={"paper_title": "参考评分题练习"},
                status="submitted",
                total_count=2,
                kp_scope_hash=None,
                offline_mode=True,
                started_at=datetime.now(UTC),
                submitted_at=datetime.now(UTC),
            )
        )
        await session.flush()
        session.add_all(
            [
                ExerciseItemRecord(
                    id=uuid4(),
                    exercise_id=exercise_id,
                    question_id=h.scope.questions[index],
                    snapshot=_reference_exercise_payload(
                        seq=index + 1,
                        question_type=question_type,
                    ),
                    seq=index + 1,
                )
                for index, question_type in enumerate(("short_answer", "coding"))
            ]
        )
        await session.commit()

    created = await _create_export(
        h,
        source="exercise",
        source_id=exercise_id,
        formats=["docx"],
        key="exercise-reference-0001",
    )
    assert created.status_code == 202, created.text
    workbook_id = created.json()["workbook_id"]
    assert await _run_export_once(h, use_real_pdf=False) is True
    detail = (
        await h.client.get(
            f"/api/v1/workbooks/{workbook_id}", headers=h.student_auth
        )
    ).json()
    assert detail["status"] == "succeeded"
    assert {(f["kind"], f["format"]) for f in detail["files"]} == {
        ("question", "docx"),
        ("answer", "docx"),
    }

    question = await h.client.get(
        f"/api/v1/workbooks/{workbook_id}/download",
        params={"kind": "question", "format": "docx"},
        headers=h.student_auth,
    )
    assert question.status_code == 200
    question_doc = Document(io.BytesIO(question.content))
    question_text = "\n".join(
        paragraph.text
        for table in question_doc.tables
        for row in table.rows
        for cell in row.cells
        for paragraph in cell.paragraphs
    )
    assert "参考要点：" not in question_text
    assert "参考答案：" not in question_text
    assert "参考代码：" not in question_text

    answer = await h.client.get(
        f"/api/v1/workbooks/{workbook_id}/download",
        params={"kind": "answer", "format": "docx"},
        headers=h.student_auth,
    )
    assert answer.status_code == 200
    answer_doc = Document(io.BytesIO(answer.content))
    answer_paragraphs = [
        paragraph
        for table in answer_doc.tables
        for row in table.rows
        for cell in row.cells
        for paragraph in cell.paragraphs
    ]
    answer_text = "\n".join(paragraph.text for paragraph in answer_paragraphs)
    assert answer_text.count("参考要点：") == 2
    assert answer_text.count("参考答案：") == 1
    assert answer_text.count("参考代码：") == 1
    assert "break 结束整个循环" in answer_text
    assert "return sum(n for n in nums if n % 2 == 0)" in answer_text
    assert any(
        any(run.font.name == "Consolas" for run in paragraph.runs)
        and "return sum(n for n in nums if n % 2 == 0)" in paragraph.text
        for paragraph in answer_paragraphs
    )
