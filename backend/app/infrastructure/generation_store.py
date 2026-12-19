"""生成任务、模型用量与幂等记录的 PostgreSQL 仓储。"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select, text, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.generation_ports import (
    CreateGenerationTaskCommand,
    GenerationActiveScopeExists,
    GenerationCountNotSupported,
    GenerationJobLost,
    GenerationScopeInvalid,
    GenerationTaskCreated,
    GenerationTaskNotCancellable,
    GenerationTaskNotFound,
    GenerationTaskView,
    GenerationTypeNotSupported,
    IdempotencyKeyConflict,
    ModelUsage,
)
from app.domain.generation import TaskStatus, TaskType
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import QuestionType
from app.infrastructure.generation_models import (
    GenerationTaskRecord,
    IdempotencyRecord,
    ModelUsageRecord,
)
from app.infrastructure.knowledge_models import (
    AuditLogRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.question_models import ExerciseRecord

IDEMPOTENCY_OPERATION = "generation.create"
IDEMPOTENCY_TTL = timedelta(hours=24)
GENERATION_CLAIM_LOCK = 7_465_432_109_321


class SqlAlchemyGenerationTaskStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_task(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        request_hash: str,
        command: CreateGenerationTaskCommand,
        global_limit: int,
    ) -> GenerationTaskCreated:
        async with self._session.begin():
            now = datetime.now(UTC)
            idempotency = await self._session.scalar(
                select(IdempotencyRecord)
                .where(
                    IdempotencyRecord.user_id == user_id,
                    IdempotencyRecord.operation == IDEMPOTENCY_OPERATION,
                    IdempotencyRecord.idempotency_key == idempotency_key,
                )
                .with_for_update()
            )
            if idempotency is not None and idempotency.expires_at > now:
                if idempotency.request_hash != request_hash:
                    raise IdempotencyKeyConflict()
                existing = await self._session.get(
                    GenerationTaskRecord, idempotency.resource_id
                )
                if existing is None:
                    raise GenerationTaskNotFound()
                queued, position = await self._queue_state(existing, global_limit)
                return GenerationTaskCreated(
                    task_id=existing.id,
                    exercise_id=self._exercise_id(existing),
                    status=TaskStatus(existing.status),
                    queued=queued,
                    queue_position=position,
                )

            target_count, params, scope_hash = await self._prepare_command(command)
            active_exercise = await self._session.scalar(
                select(ExerciseRecord)
                .where(
                    ExerciseRecord.user_id == user_id,
                    ExerciseRecord.kp_scope_hash == scope_hash,
                    ExerciseRecord.status.in_(["preparing", "ongoing"]),
                )
                .with_for_update()
            )
            if active_exercise is not None:
                active_task = await self._session.scalar(
                    select(GenerationTaskRecord)
                    .where(
                        func.jsonb_extract_path_text(
                            GenerationTaskRecord.params, "exercise_id"
                        )
                        == str(active_exercise.id),
                        GenerationTaskRecord.status.in_(["pending", "running"]),
                    )
                    .order_by(GenerationTaskRecord.created_at.desc())
                    .limit(1)
                )
                if active_task is not None:
                    raise GenerationActiveScopeExists(
                        active_exercise.id, active_task.id
                    )
                raise GenerationScopeInvalid("该考点范围已有未完成的练习")

            exercise_id = uuid4()
            task_id = uuid4()
            exercise = ExerciseRecord(
                id=exercise_id,
                user_id=user_id,
                subject_id=command.subject_id,
                source="generation",
                params_snapshot=params,
                status="preparing",
                total_count=target_count,
                kp_scope_hash=scope_hash,
                correct_count=None,
                started_at=now,
                submitted_at=None,
                offline_mode=False,
                created_at=now,
                updated_at=now,
            )
            task = GenerationTaskRecord(
                id=task_id,
                user_id=user_id,
                task_type=TaskType.GENERATE.value,
                task_group="generation",
                status=TaskStatus.PENDING.value,
                params={**params, "exercise_id": str(exercise_id)},
                progress={
                    "stage": "retrieving",
                    "target": target_count,
                    "succeeded": 0,
                    "failed": 0,
                    "details": [],
                },
                result=None,
                error_code=None,
                error_message=None,
                idempotency_key=idempotency_key,
                model=command.model,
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
            self._session.add(exercise)
            self._session.add(task)
            await self._session.flush()

            snapshot: dict[str, object] = {
                "task_id": str(task.id),
                "exercise_id": str(exercise.id),
            }
            if idempotency is None:
                self._session.add(
                    IdempotencyRecord(
                        id=uuid4(),
                        user_id=user_id,
                        operation=IDEMPOTENCY_OPERATION,
                        idempotency_key=idempotency_key,
                        request_hash=request_hash,
                        resource_type="generation_task",
                        resource_id=task.id,
                        response_snapshot=snapshot,
                        created_at=now,
                        expires_at=now + IDEMPOTENCY_TTL,
                    )
                )
            else:
                idempotency.request_hash = request_hash
                idempotency.resource_id = task.id
                idempotency.response_snapshot = snapshot
                idempotency.created_at = now
                idempotency.expires_at = now + IDEMPOTENCY_TTL
            self._session.add(
                AuditLogRecord(
                    id=uuid4(),
                    actor_id=user_id,
                    action="generation_task_created",
                    target_type="generation_task",
                    target_id=task.id,
                    before=None,
                    after={
                        "status": task.status,
                        "exercise_id": str(exercise.id),
                        "target_count": target_count,
                    },
                )
            )
            queued, position = await self._queue_state(task, global_limit)
            return GenerationTaskCreated(
                task_id=task.id,
                exercise_id=exercise.id,
                status=TaskStatus(task.status),
                queued=queued,
                queue_position=position,
            )

    async def get_task_for_user(
        self,
        task_id: UUID,
        user_id: UUID,
    ) -> GenerationTaskView:
        async with self._session.begin():
            record = await self._session.scalar(
                select(GenerationTaskRecord).where(
                    GenerationTaskRecord.id == task_id,
                    GenerationTaskRecord.user_id == user_id,
                )
            )
            if record is None:
                raise GenerationTaskNotFound()
            return self._map_task(record)

    async def cancel_task(self, task_id: UUID, user_id: UUID) -> GenerationTaskView:
        async with self._session.begin():
            task = await self._session.scalar(
                select(GenerationTaskRecord)
                .where(
                    GenerationTaskRecord.id == task_id,
                    GenerationTaskRecord.user_id == user_id,
                )
                .with_for_update()
            )
            if task is None:
                raise GenerationTaskNotFound()
            if task.status == TaskStatus.CANCELLED.value:
                return self._map_task(task)
            if task.status not in {
                TaskStatus.PENDING.value,
                TaskStatus.RUNNING.value,
            }:
                raise GenerationTaskNotCancellable()
            now = datetime.now(UTC)
            task.status = TaskStatus.CANCELLED.value
            task.finished_at = now
            exercise = await self._session.get(
                ExerciseRecord, self._exercise_id(task)
            )
            if exercise is not None:
                exercise.status = "abandoned"
                exercise.updated_at = now
            return self._map_task(task)

    async def claim_task(
        self,
        worker_id: str,
        *,
        global_limit: int,
        timeout_seconds: float,
    ) -> GenerationTaskView | None:
        async with self._session.begin():
            await self._session.execute(
                text("SELECT pg_advisory_xact_lock(:lock_key)"),
                {"lock_key": GENERATION_CLAIM_LOCK},
            )
            running = (
                await self._session.scalar(
                    select(func.count())
                    .select_from(GenerationTaskRecord)
                    .where(GenerationTaskRecord.status == TaskStatus.RUNNING.value)
                )
                or 0
            )
            if int(running) >= global_limit:
                return None
            task = await self._session.scalar(
                select(GenerationTaskRecord)
                .where(GenerationTaskRecord.status == TaskStatus.PENDING.value)
                .order_by(
                    GenerationTaskRecord.created_at,
                    GenerationTaskRecord.id,
                )
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if task is None:
                return None
            now = datetime.now(UTC)
            task.status = TaskStatus.RUNNING.value
            task.worker_id = worker_id
            task.attempts += 1
            task.started_at = task.started_at or now
            task.heartbeat_at = now
            task.timeout_at = now + timedelta(seconds=timeout_seconds)
            await self._session.flush()
            return self._map_task(task)

    async def heartbeat(
        self,
        task_id: UUID,
        worker_id: str,
        progress: dict[str, object],
    ) -> None:
        async with self._session.begin():
            task = await self._task_for_worker(task_id, worker_id)
            task.heartbeat_at = datetime.now(UTC)
            task.progress = {**task.progress, **progress}

    async def expire_stale_tasks(self, heartbeat_before: datetime) -> int:
        async with self._session.begin():
            tasks = list(
                await self._session.scalars(
                    select(GenerationTaskRecord)
                    .where(
                        GenerationTaskRecord.status == TaskStatus.RUNNING.value,
                        func.coalesce(
                            GenerationTaskRecord.heartbeat_at,
                            GenerationTaskRecord.started_at,
                            GenerationTaskRecord.created_at,
                        )
                        < heartbeat_before,
                    )
                    .with_for_update(skip_locked=True)
                )
            )
            now = datetime.now(UTC)
            for task in tasks:
                succeeded = task.progress.get("succeeded", 0)
                success_count = succeeded if isinstance(succeeded, int) else 0
                if success_count > 0:
                    task.status = TaskStatus.PARTIALLY_SUCCEEDED.value
                    exercise_state = "ongoing"
                    actual_count = success_count
                else:
                    task.status = TaskStatus.FAILED.value
                    exercise_state = "abandoned"
                    actual_count = 0
                task.error_code = "GENERATION_HEARTBEAT_EXPIRED"
                task.error_message = "处理进程心跳超时，任务已终止"
                task.finished_at = now
                exercise = await self._session.get(
                    ExerciseRecord, self._exercise_id(task)
                )
                if exercise is not None:
                    exercise.status = exercise_state
                    exercise.total_count = actual_count
                    exercise.updated_at = now
            return len(tasks)

    async def record_usage(self, usage: ModelUsage) -> None:
        async with self._session.begin():
            self._session.add(
                ModelUsageRecord(
                    id=uuid4(),
                    user_id=usage.user_id,
                    task_id=usage.task_id,
                    feature=usage.feature,
                    model=usage.model,
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    cached_input_tokens=usage.cached_input_tokens,
                    estimated=usage.estimated,
                    cost_yuan=Decimal(str(usage.cost_yuan)),
                    latency_ms=usage.latency_ms,
                    status=usage.status,
                    error_code=usage.error_code,
                )
            )
            if usage.task_id is not None:
                await self._session.execute(
                    update(GenerationTaskRecord)
                    .where(GenerationTaskRecord.id == usage.task_id)
                    .values(
                        tokens_in=GenerationTaskRecord.tokens_in + usage.input_tokens,
                        tokens_out=GenerationTaskRecord.tokens_out
                        + usage.output_tokens,
                        cached_tokens_in=GenerationTaskRecord.cached_tokens_in
                        + usage.cached_input_tokens,
                        cost_yuan=GenerationTaskRecord.cost_yuan
                        + Decimal(str(usage.cost_yuan)),
                    )
                )

    async def finish_task(
        self,
        task_id: UUID,
        worker_id: str,
        *,
        status: TaskStatus,
        result: dict[str, object] | None,
        error_code: str | None,
        error_message: str | None,
    ) -> None:
        async with self._session.begin():
            task = await self._task_for_worker(task_id, worker_id)
            task.status = status.value
            task.result = result
            task.error_code = error_code
            task.error_message = error_message
            task.finished_at = datetime.now(UTC)

    async def _prepare_command(
        self,
        command: CreateGenerationTaskCommand,
    ) -> tuple[int, dict[str, object], str]:
        if command.model != "deepseek-flash":
            raise GenerationScopeInvalid("当前只允许使用 deepseek-flash")
        subject = await self._session.get(SubjectRecord, command.subject_id)
        if subject is None or not subject.is_active:
            raise GenerationScopeInvalid("所属课程不存在或已停用")
        point_ids = tuple(sorted(set(command.knowledge_point_ids)))
        if not point_ids:
            raise GenerationScopeInvalid("至少需要选择一个考点")
        points = list(
            await self._session.scalars(
                select(KnowledgePointRecord).where(
                    KnowledgePointRecord.id.in_(point_ids),
                    KnowledgePointRecord.subject_id == command.subject_id,
                    KnowledgePointRecord.is_active.is_(True),
                )
            )
        )
        if len(points) != len(point_ids):
            raise GenerationScopeInvalid("所选考点不存在、已停用或不属于该课程")
        point_by_id = {point.id: point for point in points}
        primary = point_by_id[point_ids[0]]

        normalized_counts: dict[QuestionType, int] = {}
        for raw_type, count in command.question_counts.items():
            try:
                question_type = QuestionType(raw_type)
            except ValueError:
                raise GenerationTypeNotSupported() from None
            if question_type is not QuestionType.SINGLE_CHOICE:
                raise GenerationTypeNotSupported()
            if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
                raise GenerationCountNotSupported()
            normalized_counts[question_type] = count
        target_count = normalized_counts.get(QuestionType.SINGLE_CHOICE, 0)
        if not 1 <= target_count <= 5:
            raise GenerationCountNotSupported()
        if sum(normalized_counts.values()) != target_count:
            raise GenerationCountNotSupported()

        difficulty = (
            Difficulty(primary.reference_difficulty)
            if command.difficulty is None
            else Difficulty(command.difficulty)
        )
        allowed_blooms = {BloomLevel(value) for value in primary.bloom_levels}
        requested_blooms = tuple(dict.fromkeys(command.bloom_levels))
        if requested_blooms:
            if any(level not in allowed_blooms for level in requested_blooms):
                raise GenerationScopeInvalid("目标认知层次不属于主考点允许范围")
            bloom_levels = tuple(
                level for level in BloomLevel if level in requested_blooms
            )
        else:
            bloom_levels = (BloomLevel(primary.bloom_levels[0]),)

        scope_text = ",".join(str(value) for value in point_ids)
        scope_hash = hashlib.sha256(scope_text.encode("utf-8")).hexdigest()
        params: dict[str, object] = {
            "subject_id": str(command.subject_id),
            "knowledge_point_ids": [str(value) for value in point_ids],
            "primary_knowledge_point_id": str(primary.id),
            "question_counts": {"single_choice": target_count},
            "difficulty": difficulty.value,
            "difficulty_mode": "auto" if command.difficulty is None else "fixed",
            "bloom_levels": [level.value for level in bloom_levels],
        }
        return target_count, params, scope_hash

    async def _queue_state(
        self,
        task: GenerationTaskRecord,
        global_limit: int,
    ) -> tuple[bool, int | None]:
        if task.status != TaskStatus.PENDING.value:
            return False, None
        running = (
            await self._session.scalar(
                select(func.count())
                .select_from(GenerationTaskRecord)
                .where(GenerationTaskRecord.status == TaskStatus.RUNNING.value)
            )
            or 0
        )
        if int(running) < global_limit:
            return False, None
        position = (
            await self._session.scalar(
                select(func.count())
                .select_from(GenerationTaskRecord)
                .where(
                    GenerationTaskRecord.status == TaskStatus.PENDING.value,
                    tuple_(
                        GenerationTaskRecord.created_at,
                        GenerationTaskRecord.id,
                    )
                    <= (task.created_at, task.id),
                )
            )
            or 1
        )
        return True, max(1, int(position))

    async def _task_for_worker(
        self,
        task_id: UUID,
        worker_id: str,
    ) -> GenerationTaskRecord:
        task = await self._session.scalar(
            select(GenerationTaskRecord)
            .where(
                GenerationTaskRecord.id == task_id,
                GenerationTaskRecord.worker_id == worker_id,
                GenerationTaskRecord.status == TaskStatus.RUNNING.value,
            )
            .with_for_update()
        )
        if task is None:
            raise GenerationJobLost()
        return task

    @staticmethod
    def _exercise_id(task: GenerationTaskRecord) -> UUID:
        raw = task.params.get("exercise_id")
        if not isinstance(raw, str):
            raise GenerationScopeInvalid("生成任务缺少练习会话标识")
        return UUID(raw)

    @classmethod
    def _map_task(cls, record: GenerationTaskRecord) -> GenerationTaskView:
        return GenerationTaskView(
            id=record.id,
            user_id=record.user_id,
            exercise_id=cls._exercise_id(record),
            task_type=TaskType(record.task_type),
            task_group=record.task_group,
            status=TaskStatus(record.status),
            params=dict(record.params),
            progress=dict(record.progress),
            result=None if record.result is None else dict(record.result),
            error_code=record.error_code,
            error_message=record.error_message,
            model=record.model,
            tokens_in=record.tokens_in,
            tokens_out=record.tokens_out,
            cached_tokens_in=record.cached_tokens_in,
            cost_yuan=float(record.cost_yuan),
            attempts=record.attempts,
            worker_id=record.worker_id,
            heartbeat_at=record.heartbeat_at,
            timeout_at=record.timeout_at,
            created_at=record.created_at,
            started_at=record.started_at,
            finished_at=record.finished_at,
        )
