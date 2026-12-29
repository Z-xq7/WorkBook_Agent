"""练习册导出记录、幂等、重试与题源快照存储。"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.exercise_ports import ExerciseNotFound
from app.application.export_ports import (
    ExportActiveExists,
    ExportFailed,
    ExportNotReady,
    WorkbookDownloadTarget,
    WorkbookExportCreatedView,
    WorkbookExportFileView,
    WorkbookExportItemView,
    WorkbookExportPage,
    WorkbookFileNotFound,
    WorkbookNotFound,
    WorkbookSourceInvalid,
    WorkbookStateInvalid,
    WrongQuestionNotFound,
)
from app.application.generation_ports import (
    GenerationJobLost,
    IdempotencyKeyConflict,
)
from app.domain.export import (
    ExportFormat,
    ExportItemSnapshot,
    ExportKind,
    ExportSnapshot,
    ExportSnapshotInvalid,
    ExportSource,
    build_item_snapshot,
    expected_file_count,
    export_storage_key,
    format_difficulty_counts,
    normalize_formats,
    sanitize_export_text,
)
from app.domain.knowledge import Difficulty
from app.infrastructure.generation_models import (
    GenerationTaskRecord,
    IdempotencyRecord,
)
from app.infrastructure.knowledge_models import SubjectRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionRecord,
)
from app.infrastructure.workbook_export_models import (
    WorkbookFileRecord,
    WorkbookRecord,
)
from app.infrastructure.wrong_review_models import WrongQuestionRecord

WORKBOOK_EXPORT_OPERATION = "workbook.export"
IDEMPOTENCY_TTL = timedelta(hours=24)
_RUNNING_STATES = ("pending", "running")


def _lock_key(user_id: UUID, idempotency_key: str) -> int:
    digest = hashlib.sha256(
        f"workbook.export:{user_id}:{idempotency_key}".encode()
    ).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def _user_lock_key(user_id: UUID) -> int:
    digest = hashlib.sha256(f"workbook.export.user:{user_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def _created_from_mapping(raw: object) -> WorkbookExportCreatedView:
    if not isinstance(raw, Mapping):
        raise ValueError("导出幂等快照无效")
    try:
        return WorkbookExportCreatedView(
            workbook_id=UUID(str(raw["workbook_id"])),
            task_id=UUID(str(raw["task_id"])),
        )
    except (KeyError, ValueError) as error:
        raise ValueError("导出幂等快照无效") from error


def _created_mapping(view: WorkbookExportCreatedView) -> dict[str, object]:
    return {"workbook_id": str(view.workbook_id), "task_id": str(view.task_id)}


def _progress_map(
    raw: Mapping[str, object],
    source: str,
    formats: Sequence[str],
) -> dict[str, int]:
    fallback_total = expected_file_count(source, len(formats))
    done = raw.get("done", 0)
    total = raw.get("total", fallback_total)
    done_value = done if isinstance(done, int) and not isinstance(done, bool) else 0
    total_value = (
        total if isinstance(total, int) and not isinstance(total, bool) else fallback_total
    )
    return {"done": max(0, done_value), "total": max(1, total_value)}


def _formats_from_workbook(workbook: WorkbookRecord) -> tuple[str, ...]:
    formats: list[str] = []
    for raw in workbook.formats:
        try:
            format_value = ExportFormat(str(raw))
        except ValueError:
            continue
        if format_value.value not in formats:
            formats.append(format_value.value)
    return tuple(formats)


def _map_export_item(
    workbook: WorkbookRecord,
    task: GenerationTaskRecord,
    files: Sequence[WorkbookFileRecord],
) -> WorkbookExportItemView:
    formats = _formats_from_workbook(workbook)
    file_views = (
        tuple(
            WorkbookExportFileView(
                kind=file.kind,
                format=file.format,
                size_bytes=file.size_bytes,
                created_at=file.created_at,
            )
            for file in files
        )
        if task.status == "succeeded"
        else ()
    )
    return WorkbookExportItemView(
        id=workbook.id,
        task_id=task.id,
        source=workbook.source,
        source_id=workbook.source_id,
        title=workbook.title,
        subject_name=workbook.subject_name,
        item_count=workbook.item_count,
        replaced_count=workbook.replaced_count,
        formats=formats,
        status=task.status,
        progress=_progress_map(task.progress, workbook.source, formats),
        error_code=task.error_code,
        error_message=task.error_message,
        files=file_views,
        created_at=workbook.created_at,
        finished_at=task.finished_at,
    )


class SqlAlchemyWorkbookExportStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find_idempotency(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> WorkbookExportCreatedView | None:
        async with self._session.begin():
            record = await self._session.scalar(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.user_id == user_id,
                    IdempotencyRecord.operation == WORKBOOK_EXPORT_OPERATION,
                    IdempotencyRecord.idempotency_key == idempotency_key,
                )
            )
            if record is None or record.expires_at <= now:
                return None
            if record.request_hash != request_hash:
                raise IdempotencyKeyConflict()
            return _created_from_mapping(record.response_snapshot)

    async def freeze_exercise(
        self,
        *,
        user_id: UUID,
        exercise_id: UUID,
    ) -> tuple[ExportSnapshot, UUID]:
        async with self._session.begin():
            exercise = await self._session.scalar(
                select(ExerciseRecord).where(
                    ExerciseRecord.id == exercise_id,
                    ExerciseRecord.user_id == user_id,
                )
            )
            if exercise is None:
                raise ExerciseNotFound()
            if not (
                exercise.status == "submitted"
                or (exercise.source == "workbook" and exercise.status == "ongoing")
            ):
                raise WorkbookSourceInvalid("仅已提交的练习可以导出")
            subject = await self._session.get(SubjectRecord, exercise.subject_id)
            if subject is None:
                raise ExerciseNotFound()
            records = list(
                await self._session.scalars(
                    select(ExerciseItemRecord)
                    .where(ExerciseItemRecord.exercise_id == exercise.id)
                    .order_by(ExerciseItemRecord.seq)
                )
            )
            if not records:
                raise WorkbookSourceInvalid("当前练习内容不支持导出")
            items = []
            counts: Counter[str] = Counter()
            for record in records:
                snapshot = record.snapshot
                try:
                    item = build_item_snapshot(
                        seq=record.seq,
                        question_id=record.question_id,
                        paper_source=snapshot.get("paper_source"),
                        question_type=snapshot.get("type"),
                        stem=snapshot.get("stem"),
                        options=snapshot.get("options", []),
                        answer=snapshot.get("answer"),
                        analysis=snapshot.get("analysis"),
                        difficulty=snapshot.get("difficulty"),
                        bloom_level=snapshot.get("bloom_level"),
                        knowledge_point_codes=snapshot.get(
                            "knowledge_point_codes", []
                        ),
                        primary_knowledge_point_code=snapshot.get(
                            "primary_knowledge_point_code"
                        ),
                    )
                except ExportSnapshotInvalid:
                    raise WorkbookSourceInvalid("当前练习内容不支持导出") from None
                items.append(item)
                counts[item.difficulty] += 1
            raw_title = exercise.params_snapshot.get("paper_title")
            title = ""
            if isinstance(raw_title, str):
                try:
                    title = sanitize_export_text(raw_title, field="标题").strip()
                except ExportSnapshotInvalid:
                    title = ""
            if not title:
                title = f"{subject.name}练习册"
            title = title[:128]
            return (
                ExportSnapshot(
                    title=title,
                    subject_name=subject.name,
                    source=ExportSource.EXERCISE.value,
                    source_id=exercise.id,
                    replaced_count=0,
                    difficulty_mix=format_difficulty_counts(
                        {
                            difficulty.value: counts.get(difficulty.value, 0)
                            for difficulty in Difficulty
                        }
                    ),
                    items=tuple(items),
                ),
                subject.id,
            )

    async def freeze_wrong_questions(
        self,
        *,
        user_id: UUID,
        wrong_ids: tuple[UUID, ...],
    ) -> tuple[ExportSnapshot, UUID | None]:
        unique_ids = list(dict.fromkeys(wrong_ids))
        if not unique_ids:
            raise WorkbookSourceInvalid("当前错题内容不支持导出")
        async with self._session.begin():
            rows = list(
                (
                    await self._session.execute(
                        select(
                            WrongQuestionRecord,
                            ExerciseItemRecord,
                            QuestionRecord,
                        )
                        .join(
                            ExerciseItemRecord,
                            ExerciseItemRecord.id
                            == WrongQuestionRecord.last_exercise_item_id,
                        )
                        .join(
                            QuestionRecord,
                            QuestionRecord.id == WrongQuestionRecord.question_id,
                        )
                        .where(
                            WrongQuestionRecord.user_id == user_id,
                            WrongQuestionRecord.id.in_(unique_ids),
                        )
                        .order_by(
                            WrongQuestionRecord.last_wrong_at.desc(),
                            WrongQuestionRecord.id.desc(),
                        )
                    )
                ).all()
            )
            if len(rows) != len(unique_ids):
                raise WrongQuestionNotFound()
            items: list[ExportItemSnapshot] = []
            counts: Counter[str] = Counter()
            subject_ids: list[UUID] = []
            for seq, (_wrong, item_row, question) in enumerate(rows, start=1):
                snapshot = item_row.snapshot
                try:
                    item = build_item_snapshot(
                        seq=seq,
                        question_id=question.id,
                        paper_source=None,
                        question_type=snapshot.get("type"),
                        stem=snapshot.get("stem"),
                        options=snapshot.get("options", []),
                        answer=snapshot.get("answer"),
                        analysis=snapshot.get("analysis"),
                        difficulty=snapshot.get("difficulty"),
                        bloom_level=snapshot.get("bloom_level"),
                        knowledge_point_codes=snapshot.get(
                            "knowledge_point_codes", []
                        ),
                        primary_knowledge_point_code=snapshot.get(
                            "primary_knowledge_point_code"
                        ),
                    )
                except ExportSnapshotInvalid:
                    raise WorkbookSourceInvalid("当前错题内容不支持导出") from None
                items.append(item)
                counts[item.difficulty] += 1
                if question.subject_id not in subject_ids:
                    subject_ids.append(question.subject_id)
            if not items:
                raise WorkbookSourceInvalid("当前错题内容不支持导出")
            subject_id: UUID | None
            subject_name: str
            if len(subject_ids) == 1:
                subject = await self._session.get(SubjectRecord, subject_ids[0])
                if subject is None:
                    raise WorkbookSourceInvalid("当前错题内容不支持导出")
                subject_id = subject.id
                subject_name = subject.name
            else:
                subject_id = None
                subject_name = "多门课程"
            return (
                ExportSnapshot(
                    title="错题集",
                    subject_name=subject_name,
                    source=ExportSource.WRONG_QUESTIONS.value,
                    source_id=None,
                    replaced_count=0,
                    difficulty_mix=format_difficulty_counts(
                        {
                            difficulty.value: counts.get(difficulty.value, 0)
                            for difficulty in Difficulty
                        }
                    ),
                    items=tuple(items),
                ),
                subject_id,
            )

    async def create_export(
        self,
        *,
        user_id: UUID,
        subject_id: UUID | None,
        snapshot: ExportSnapshot,
        formats: Sequence[ExportFormat],
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> WorkbookExportCreatedView:
        try:
            async with self._session.begin():
                await self._session.execute(
                    text("SELECT pg_advisory_xact_lock(:lock_key)"),
                    {"lock_key": _user_lock_key(user_id)},
                )
                await self._session.execute(
                    text("SELECT pg_advisory_xact_lock(:lock_key)"),
                    {"lock_key": _lock_key(user_id, idempotency_key)},
                )
                existing = await self._session.scalar(
                    select(IdempotencyRecord)
                    .where(
                        IdempotencyRecord.user_id == user_id,
                        IdempotencyRecord.operation == WORKBOOK_EXPORT_OPERATION,
                        IdempotencyRecord.idempotency_key == idempotency_key,
                    )
                    .with_for_update()
                )
                if existing is not None and existing.expires_at > now:
                    if existing.request_hash != request_hash:
                        raise IdempotencyKeyConflict()
                    return _created_from_mapping(existing.response_snapshot)
                active_task = await self._session.scalar(
                    select(GenerationTaskRecord.id)
                    .where(
                        GenerationTaskRecord.user_id == user_id,
                        GenerationTaskRecord.task_group == "export",
                        GenerationTaskRecord.status.in_(_RUNNING_STATES),
                    )
                    .limit(1)
                )
                if active_task is not None:
                    raise ExportActiveExists()
                workbook_id = uuid4()
                task_id = uuid4()
                format_values = [fmt.value for fmt in formats]
                task = GenerationTaskRecord(
                    id=task_id,
                    user_id=user_id,
                    task_type="export",
                    task_group="export",
                    status="pending",
                    params={
                        "workbook_id": str(workbook_id),
                        "formats": format_values,
                    },
                    progress={
                        "done": 0,
                        "total": expected_file_count(
                            snapshot.source, len(format_values)
                        ),
                    },
                )
                self._session.add(task)
                await self._session.flush()
                workbook = WorkbookRecord(
                    id=workbook_id,
                    user_id=user_id,
                    subject_id=subject_id,
                    subject_name=snapshot.subject_name,
                    source=snapshot.source,
                    source_id=snapshot.source_id,
                    title=snapshot.title,
                    formats=format_values,
                    item_count=len(snapshot.items),
                    replaced_count=snapshot.replaced_count,
                    snapshot=snapshot.to_dict(),
                    task_id=task_id,
                    created_at=now,
                )
                self._session.add(workbook)
                await self._session.flush()
                created = WorkbookExportCreatedView(
                    workbook_id=workbook_id, task_id=task_id
                )
                if existing is None:
                    self._session.add(
                        IdempotencyRecord(
                            id=uuid4(),
                            user_id=user_id,
                            operation=WORKBOOK_EXPORT_OPERATION,
                            idempotency_key=idempotency_key,
                            request_hash=request_hash,
                            resource_type="workbook",
                            resource_id=workbook_id,
                            response_snapshot=_created_mapping(created),
                            created_at=now,
                            expires_at=now + IDEMPOTENCY_TTL,
                        )
                    )
                else:
                    existing.request_hash = request_hash
                    existing.resource_type = "workbook"
                    existing.resource_id = workbook_id
                    existing.response_snapshot = _created_mapping(created)
                    existing.created_at = now
                    existing.expires_at = now + IDEMPOTENCY_TTL
                return created
        except IntegrityError as error:
            raise ExportActiveExists() from error

    async def list_exports(
        self,
        *,
        user_id: UUID,
        page: int,
        size: int,
    ) -> WorkbookExportPage:
        total = int(
            await self._session.scalar(
                select(func.count())
                .select_from(WorkbookRecord)
                .where(WorkbookRecord.user_id == user_id)
            )
            or 0
        )
        rows = (
            await self._session.execute(
                select(WorkbookRecord, GenerationTaskRecord)
                .join(
                    GenerationTaskRecord,
                    GenerationTaskRecord.id == WorkbookRecord.task_id,
                )
                .where(WorkbookRecord.user_id == user_id)
                .order_by(
                    WorkbookRecord.created_at.desc(),
                    WorkbookRecord.id.desc(),
                )
                .offset((page - 1) * size)
                .limit(size)
            )
        ).all()
        files_by_workbook = await self._load_files([row[0].id for row in rows])
        return WorkbookExportPage(
            items=tuple(
                _map_export_item(
                    workbook,
                    task,
                    files_by_workbook.get(workbook.id, ()),
                )
                for workbook, task in rows
            ),
            total=total,
            page=page,
            size=size,
        )

    async def get_export(
        self,
        *,
        user_id: UUID,
        workbook_id: UUID,
    ) -> WorkbookExportItemView:
        row = (
            await self._session.execute(
                select(WorkbookRecord, GenerationTaskRecord)
                .join(
                    GenerationTaskRecord,
                    GenerationTaskRecord.id == WorkbookRecord.task_id,
                )
                .where(
                    WorkbookRecord.id == workbook_id,
                    WorkbookRecord.user_id == user_id,
                )
            )
        ).first()
        if row is None:
            raise WorkbookNotFound()
        workbook, task = row
        files = await self._load_files([workbook.id])
        return _map_export_item(workbook, task, files.get(workbook.id, ()))

    async def retry_export(
        self,
        *,
        user_id: UUID,
        workbook_id: UUID,
        now: datetime,
    ) -> WorkbookExportCreatedView:
        try:
            async with self._session.begin():
                await self._session.execute(
                    text("SELECT pg_advisory_xact_lock(:lock_key)"),
                    {"lock_key": _user_lock_key(user_id)},
                )
                workbook = await self._session.scalar(
                    select(WorkbookRecord)
                    .where(
                        WorkbookRecord.id == workbook_id,
                        WorkbookRecord.user_id == user_id,
                    )
                    .with_for_update()
                )
                if workbook is None:
                    raise WorkbookNotFound()
                task = await self._session.scalar(
                    select(GenerationTaskRecord)
                    .where(GenerationTaskRecord.id == workbook.task_id)
                    .with_for_update()
                )
                if task is None or task.task_type != "export":
                    raise WorkbookNotFound()
                if task.status != "failed":
                    raise WorkbookStateInvalid("仅失败的导出任务可以重试")
                active_task = await self._session.scalar(
                    select(GenerationTaskRecord.id)
                    .where(
                        GenerationTaskRecord.user_id == user_id,
                        GenerationTaskRecord.task_group == "export",
                        GenerationTaskRecord.status.in_(_RUNNING_STATES),
                        GenerationTaskRecord.id != task.id,
                    )
                    .limit(1)
                )
                if active_task is not None:
                    raise ExportActiveExists()
                formats = _formats_from_workbook(workbook)
                task.status = "pending"
                task.worker_id = None
                task.heartbeat_at = None
                task.timeout_at = None
                task.started_at = None
                task.finished_at = None
                task.result = None
                task.error_code = None
                task.error_message = None
                task.progress = {
                    "done": 0,
                    "total": expected_file_count(workbook.source, len(formats)),
                }
                await self._session.flush()
                return WorkbookExportCreatedView(
                    workbook_id=workbook.id, task_id=task.id
                )
        except IntegrityError as error:
            raise ExportActiveExists() from error

    async def get_download_target(
        self,
        *,
        user_id: UUID,
        workbook_id: UUID,
        kind: ExportKind,
        fmt: ExportFormat,
    ) -> WorkbookDownloadTarget:
        row = (
            await self._session.execute(
                select(WorkbookRecord, GenerationTaskRecord)
                .join(
                    GenerationTaskRecord,
                    GenerationTaskRecord.id == WorkbookRecord.task_id,
                )
                .where(
                    WorkbookRecord.id == workbook_id,
                    WorkbookRecord.user_id == user_id,
                )
            )
        ).first()
        if row is None:
            raise WorkbookNotFound()
        workbook, task = row
        if task.status in _RUNNING_STATES:
            raise ExportNotReady()
        if task.status == "failed":
            raise ExportFailed()
        if task.status != "succeeded":
            raise WorkbookStateInvalid("导出任务当前状态不可下载")
        file_record = await self._session.scalar(
            select(WorkbookFileRecord).where(
                WorkbookFileRecord.workbook_id == workbook.id,
                WorkbookFileRecord.kind == kind.value,
                WorkbookFileRecord.format == fmt.value,
            )
        )
        if file_record is None:
            raise WorkbookFileNotFound()
        return WorkbookDownloadTarget(
            workbook_id=workbook.id,
            kind=kind,
            format=fmt,
            storage_key=file_record.storage_key,
            title=workbook.title,
            subject_name=workbook.subject_name,
            created_at=file_record.created_at,
        )

    async def _load_files(
        self,
        workbook_ids: Sequence[UUID],
    ) -> dict[UUID, tuple[WorkbookFileRecord, ...]]:
        if not workbook_ids:
            return {}
        files = list(
            await self._session.scalars(
                select(WorkbookFileRecord)
                .where(WorkbookFileRecord.workbook_id.in_(workbook_ids))
                .order_by(
                    WorkbookFileRecord.created_at,
                    WorkbookFileRecord.id,
                )
            )
        )
        grouped: dict[UUID, list[WorkbookFileRecord]] = {}
        for file in files:
            grouped.setdefault(file.workbook_id, []).append(file)
        return {key: tuple(value) for key, value in grouped.items()}

    # ------------------------------------------------------------------
    # Worker 任务生命周期
    # ------------------------------------------------------------------
    async def claim_export_task(
        self,
        *,
        worker_id: str,
        timeout_seconds: float,
        now: datetime,
    ) -> tuple[GenerationTaskRecord, ExportSnapshot, tuple[ExportFormat, ...]] | None:
        async with self._session.begin():
            task = await self._session.scalar(
                select(GenerationTaskRecord)
                .where(
                    GenerationTaskRecord.task_type == "export",
                    GenerationTaskRecord.status == "pending",
                )
                .order_by(
                    GenerationTaskRecord.created_at,
                    GenerationTaskRecord.id,
                )
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if task is None:
                return None
            task.status = "running"
            task.worker_id = worker_id
            task.attempts += 1
            task.started_at = task.started_at or now
            task.heartbeat_at = now
            task.timeout_at = now + timedelta(seconds=timeout_seconds)
            await self._session.flush()
            workbook_id = UUID(str(task.params.get("workbook_id")))
            workbook = await self._session.get(WorkbookRecord, workbook_id)
            if workbook is None:
                task.status = "failed"
                task.error_code = "EXPORT_FAILED"
                task.error_message = "导出失败，请重试"
                task.finished_at = now
                return None
            from app.domain.export import parse_export_snapshot

            try:
                snapshot = parse_export_snapshot(workbook.snapshot)
                raw_formats = task.params.get("formats")
                formats = normalize_formats(
                    [str(value) for value in raw_formats]
                    if isinstance(raw_formats, list)
                    else None
                )
            except ValueError:
                task.status = "failed"
                task.error_code = "EXPORT_FAILED"
                task.error_message = "导出失败，请重试"
                task.result = None
                task.finished_at = now
                return None
            return task, snapshot, formats

    async def heartbeat(
        self,
        *,
        task_id: UUID,
        worker_id: str,
        now: datetime,
    ) -> None:
        async with self._session.begin():
            task = await self._owned_task(task_id, worker_id)
            task.heartbeat_at = now

    async def update_progress(
        self,
        *,
        task_id: UUID,
        worker_id: str,
        done: int,
        total: int,
        now: datetime,
    ) -> None:
        async with self._session.begin():
            task = await self._owned_task(task_id, worker_id)
            task.progress = {"done": done, "total": total}
            task.heartbeat_at = now

    async def complete_export(
        self,
        *,
        task_id: UUID,
        worker_id: str,
        artifacts: Sequence[tuple[UUID, ExportKind, ExportFormat, str, int]],
        result_files: Sequence[tuple[str, str]],
        now: datetime,
    ) -> None:
        async with self._session.begin():
            task = await self._owned_task(task_id, worker_id)
            workbook_id = UUID(str(task.params.get("workbook_id")))
            workbook = await self._session.scalar(
                select(WorkbookRecord)
                .where(WorkbookRecord.id == workbook_id)
                .with_for_update()
            )
            if workbook is None:
                raise GenerationJobLost()
            for _, kind, fmt, storage_key, size_bytes in artifacts:
                self._session.add(
                    WorkbookFileRecord(
                        id=uuid4(),
                        workbook_id=workbook_id,
                        kind=kind.value,
                        format=fmt.value,
                        storage_key=storage_key,
                        size_bytes=size_bytes,
                        created_at=now,
                    )
                )
            total = task.progress.get("total")
            total_value = (
                total
                if isinstance(total, int) and not isinstance(total, bool)
                else 2 * len(workbook.formats)
            )
            task.status = "succeeded"
            task.progress = {"done": total_value, "total": total_value}
            task.result = {
                "workbook_id": str(workbook_id),
                "files": [
                    {"kind": kind, "format": fmt} for kind, fmt in result_files
                ],
            }
            task.error_code = None
            task.error_message = None
            task.finished_at = now
            task.heartbeat_at = now

    async def fail_export(
        self,
        *,
        task_id: UUID,
        worker_id: str,
        message: str,
        now: datetime,
    ) -> None:
        async with self._session.begin():
            task = await self._owned_task(task_id, worker_id)
            task.status = "failed"
            task.error_code = "EXPORT_FAILED"
            task.error_message = message
            task.result = None
            task.finished_at = now

    async def expire_stale_exports(
        self,
        *,
        now: datetime,
        heartbeat_timeout_seconds: float,
    ) -> list[tuple[UUID, UUID, str, tuple[str, ...]]]:
        heartbeat_before = now - timedelta(seconds=heartbeat_timeout_seconds)
        async with self._session.begin():
            tasks = list(
                await self._session.scalars(
                    select(GenerationTaskRecord)
                    .where(
                        GenerationTaskRecord.task_type == "export",
                        GenerationTaskRecord.task_group == "export",
                        GenerationTaskRecord.status == "running",
                        (
                            func.coalesce(
                                GenerationTaskRecord.heartbeat_at,
                                GenerationTaskRecord.started_at,
                                GenerationTaskRecord.created_at,
                            )
                            < heartbeat_before
                        )
                        | (
                            GenerationTaskRecord.timeout_at.is_not(None)
                            & (GenerationTaskRecord.timeout_at < now)
                        ),
                    )
                    .with_for_update(skip_locked=True)
                )
            )
            expired: list[tuple[UUID, UUID, str, tuple[str, ...]]] = []
            for task in tasks:
                task.status = "failed"
                task.error_code = "EXPORT_FAILED"
                task.error_message = "导出超时，请重试"
                task.result = None
                task.finished_at = now
                workbook_id_raw = task.params.get("workbook_id")
                raw_formats = task.params.get("formats")
                if isinstance(workbook_id_raw, str):
                    try:
                        workbook_id = UUID(workbook_id_raw)
                        formats = (
                            tuple(str(value) for value in raw_formats)
                            if isinstance(raw_formats, list)
                            else ()
                        )
                        workbook = await self._session.get(
                            WorkbookRecord, workbook_id
                        )
                        source = workbook.source if workbook is not None else ""
                        expired.append(
                            (task.user_id, workbook_id, source, formats)
                        )
                    except ValueError:
                        continue
            return expired

    async def _owned_task(
        self,
        task_id: UUID,
        worker_id: str,
    ) -> GenerationTaskRecord:
        task = await self._session.scalar(
            select(GenerationTaskRecord)
            .where(
                GenerationTaskRecord.id == task_id,
                GenerationTaskRecord.worker_id == worker_id,
                GenerationTaskRecord.status == "running",
                GenerationTaskRecord.task_type == "export",
            )
            .with_for_update()
        )
        if task is None:
            raise GenerationJobLost()
        return task


def storage_key_for(
    *,
    user_id: UUID,
    workbook_id: UUID,
    kind: ExportKind,
    fmt: ExportFormat,
) -> str:
    return export_storage_key(
        user_id=user_id,
        workbook_id=workbook_id,
        kind=kind,
        fmt=fmt,
    )
