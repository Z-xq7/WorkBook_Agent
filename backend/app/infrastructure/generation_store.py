"""生成任务、模型用量与幂等记录的 PostgreSQL 仓储。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, text, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.application.generation_ports import (
    CreateGenerationTaskCommand,
    GenerationActiveScopeExists,
    GenerationCountNotSupported,
    GenerationJobLost,
    GenerationPointContext,
    GenerationScopeContext,
    GenerationScopeInvalid,
    GenerationTaskCreated,
    GenerationTaskNotCancellable,
    GenerationTaskNotFound,
    GenerationTaskView,
    GenerationTypeNotSupported,
    IdempotencyKeyConflict,
    ModelUsage,
    SupplementExerciseClosed,
)
from app.application.recommendation_ports import (
    CreateRecommendationTaskCommand,
    RecommendationPathUnavailable,
    RecommendationPointNotFound,
)
from app.application.variant_ports import (
    CreateVariantTaskCommand,
    VariantCauseRequired,
    VariantSourceTypeUnsupported,
    VariantSourceUnavailable,
)
from app.domain.generation import TaskStage, TaskStatus, TaskStepStatus, TaskType
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import (
    GeneratedQuestion,
    QuestionType,
    normalize_question_stem,
)
from app.domain.recommendation import (
    recommend,
    recommendation_question_counts,
)
from app.domain.variant import (
    VariantCause,
    build_variant_plan,
    is_variant_type_supported,
)
from app.infrastructure.generation_models import (
    GenerationTaskRecord,
    IdempotencyRecord,
    ModelUsageRecord,
    TaskStepRecord,
)
from app.infrastructure.knowledge_models import (
    AuditLogRecord,
    KnowledgePointRecord,
    SubjectRecord,
)
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.wrong_review_models import WrongQuestionRecord

IDEMPOTENCY_OPERATION = "generation.create"
VARIANT_IDEMPOTENCY_OPERATION = "variant.create"
RECOMMENDATION_IDEMPOTENCY_OPERATION = "recommendation.create"
IDEMPOTENCY_TTL = timedelta(hours=24)
GENERATION_CLAIM_LOCK = 7_465_432_109_321
GENERATION_TASK_TYPES = (TaskType.GENERATE.value, TaskType.VARIANT.value)


@dataclass(frozen=True, slots=True)
class _TaskDraft:
    user_id: UUID
    idempotency_key: str
    idempotency_operation: str
    request_hash: str
    audit_action: str
    subject_id: UUID
    source: str
    task_type: TaskType
    target_count: int
    params: dict[str, object]
    exercise_params: dict[str, object]
    scope_hash: str | None
    model: str
    global_limit: int


_OBJECTIVE_QUESTION_TYPES: tuple[QuestionType, ...] = (
    QuestionType.SINGLE_CHOICE,
    QuestionType.MULTIPLE_CHOICE,
    QuestionType.JUDGE,
    QuestionType.FILL_BLANK,
    QuestionType.CODE_FILL,
)


def _supplement_exercise_id(params: object) -> UUID | None:
    """从任务参数读取补题标记对应的现有练习 ID；普通任务返回 None。"""

    if not isinstance(params, dict):
        return None
    raw = params.get("supplement_exercise_id")
    if not isinstance(raw, str):
        return None
    try:
        return UUID(raw)
    except ValueError:
        return None


def _int_value(value: object, default: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return value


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
            idempotency, replay = await self._begin_task_creation(
                user_id=user_id,
                operation=IDEMPOTENCY_OPERATION,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                global_limit=global_limit,
                now=now,
            )
            if replay is not None:
                return replay
            target_count, params, scope_hash = await self._prepare_command(command)
            return await self._create_task_records(
                _TaskDraft(
                    user_id=user_id,
                    idempotency_key=idempotency_key,
                    idempotency_operation=IDEMPOTENCY_OPERATION,
                    request_hash=request_hash,
                    audit_action="generation_task_created",
                    subject_id=command.subject_id,
                    source="generation",
                    task_type=TaskType.GENERATE,
                    target_count=target_count,
                    params=params,
                    exercise_params=params,
                    scope_hash=scope_hash,
                    model=command.model,
                    global_limit=global_limit,
                ),
                idempotency=idempotency,
                now=now,
            )

    async def create_variant_task(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        request_hash: str,
        command: CreateVariantTaskCommand,
        global_limit: int,
    ) -> GenerationTaskCreated:
        async with self._session.begin():
            now = datetime.now(UTC)
            idempotency, replay = await self._begin_task_creation(
                user_id=user_id,
                operation=VARIANT_IDEMPOTENCY_OPERATION,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                global_limit=global_limit,
                now=now,
            )
            if replay is not None:
                return replay
            draft = await self._prepare_variant_command(
                user_id=user_id,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                command=command,
                global_limit=global_limit,
            )
            return await self._create_task_records(
                draft,
                idempotency=idempotency,
                now=now,
            )

    async def create_recommendation_task(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        request_hash: str,
        command: CreateRecommendationTaskCommand,
        model: str,
        global_limit: int,
    ) -> GenerationTaskCreated:
        # 延迟导入避免推荐仓储与生成仓储在模块加载期互相引用
        from app.infrastructure.recommendation_store import (
            load_recommendation_points,
        )

        async with self._session.begin():
            now = datetime.now(UTC)
            idempotency, replay = await self._begin_task_creation(
                user_id=user_id,
                operation=RECOMMENDATION_IDEMPOTENCY_OPERATION,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                global_limit=global_limit,
                now=now,
            )
            if replay is not None:
                return replay
            points = await load_recommendation_points(
                self._session,
                user_id=user_id,
                subject_id=None,
                now=now,
            )
            if not any(point.kp_id == command.kp_id for point in points):
                raise RecommendationPointNotFound()
            items = recommend(points, now=now)
            item = next(
                (value for value in items if value.kp_id == command.kp_id),
                None,
            )
            option = (
                None
                if item is None
                else next(
                    (
                        candidate
                        for candidate in item.paths
                        if candidate.path == command.path
                    ),
                    None,
                )
            )
            if item is None or option is None or not option.applicable:
                raise RecommendationPathUnavailable()
            if option.scope_kp_id is None or option.bloom_level is None:
                raise RecommendationPathUnavailable()
            generation_command = CreateGenerationTaskCommand(
                subject_id=item.subject_id,
                knowledge_point_ids=(option.scope_kp_id,),
                question_counts=recommendation_question_counts(),
                difficulty=None,
                bloom_levels=(option.bloom_level,),
                model=model,
            )
            target_count, params, scope_hash = await self._prepare_command(
                generation_command
            )
            task_params: dict[str, object] = {
                **params,
                "recommendation_context": {
                    "target_kp_id": str(item.kp_id),
                    "path": option.path.value,
                    "scope_kp_id": str(option.scope_kp_id),
                },
            }
            return await self._create_task_records(
                _TaskDraft(
                    user_id=user_id,
                    idempotency_key=idempotency_key,
                    idempotency_operation=RECOMMENDATION_IDEMPOTENCY_OPERATION,
                    request_hash=request_hash,
                    audit_action="recommendation_task_created",
                    subject_id=item.subject_id,
                    source="recommendation",
                    task_type=TaskType.GENERATE,
                    target_count=target_count,
                    params=task_params,
                    exercise_params=task_params,
                    scope_hash=scope_hash,
                    model=model,
                    global_limit=global_limit,
                ),
                idempotency=idempotency,
                now=now,
            )

    async def _begin_task_creation(
        self,
        *,
        user_id: UUID,
        operation: str,
        idempotency_key: str,
        request_hash: str,
        global_limit: int,
        now: datetime,
    ) -> tuple[IdempotencyRecord | None, GenerationTaskCreated | None]:
        lock_key = int.from_bytes(
            hashlib.sha256(f"{user_id}:generation-task-create".encode()).digest()[:8],
            "big",
            signed=True,
        )
        await self._session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": lock_key},
        )
        idempotency = await self._session.scalar(
            select(IdempotencyRecord)
            .where(
                IdempotencyRecord.user_id == user_id,
                IdempotencyRecord.operation == operation,
                IdempotencyRecord.idempotency_key == idempotency_key,
            )
            .with_for_update()
        )
        if idempotency is None or idempotency.expires_at <= now:
            return idempotency, None
        if idempotency.request_hash != request_hash:
            raise IdempotencyKeyConflict()
        existing = await self._session.get(
            GenerationTaskRecord, idempotency.resource_id
        )
        if existing is None:
            raise GenerationTaskNotFound()
        queued, position = await self._queue_state(existing, global_limit)
        return idempotency, GenerationTaskCreated(
            task_id=existing.id,
            exercise_id=self._exercise_id(existing),
            status=TaskStatus(existing.status),
            queued=queued,
            queue_position=position,
        )

    async def _create_task_records(
        self,
        draft: _TaskDraft,
        *,
        idempotency: IdempotencyRecord | None,
        now: datetime,
    ) -> GenerationTaskCreated:
        await self._ensure_generation_task_group_available(draft)
        exercise_id = uuid4()
        task_id = uuid4()
        exercise = ExerciseRecord(
            id=exercise_id,
            user_id=draft.user_id,
            subject_id=draft.subject_id,
            source=draft.source,
            params_snapshot=draft.exercise_params,
            status="preparing",
            total_count=draft.target_count,
            kp_scope_hash=draft.scope_hash,
            correct_count=None,
            started_at=now,
            submitted_at=None,
            offline_mode=False,
            created_at=now,
            updated_at=now,
        )
        task = GenerationTaskRecord(
            id=task_id,
            user_id=draft.user_id,
            task_type=draft.task_type.value,
            task_group="generation",
            status=TaskStatus.PENDING.value,
            params={**draft.params, "exercise_id": str(exercise_id)},
            progress={
                "stage": "retrieving",
                "target": draft.target_count,
                "succeeded": 0,
                "failed": 0,
                "details": [],
            },
            result=None,
            error_code=None,
            error_message=None,
            idempotency_key=draft.idempotency_key,
            model=draft.model,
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
        self._session.add_all([exercise, task])
        await self._session.flush()
        snapshot: dict[str, object] = {
            "task_id": str(task.id),
            "exercise_id": str(exercise.id),
        }
        if idempotency is None:
            self._session.add(
                IdempotencyRecord(
                    id=uuid4(),
                    user_id=draft.user_id,
                    operation=draft.idempotency_operation,
                    idempotency_key=draft.idempotency_key,
                    request_hash=draft.request_hash,
                    resource_type="generation_task",
                    resource_id=task.id,
                    response_snapshot=snapshot,
                    created_at=now,
                    expires_at=now + IDEMPOTENCY_TTL,
                )
            )
        else:
            idempotency.operation = draft.idempotency_operation
            idempotency.request_hash = draft.request_hash
            idempotency.resource_id = task.id
            idempotency.response_snapshot = snapshot
            idempotency.created_at = now
            idempotency.expires_at = now + IDEMPOTENCY_TTL
        self._session.add(
            AuditLogRecord(
                id=uuid4(),
                actor_id=draft.user_id,
                action=draft.audit_action,
                target_type="generation_task",
                target_id=task.id,
                before=None,
                after={
                    "status": task.status,
                    "exercise_id": str(exercise.id),
                    "target_count": draft.target_count,
                },
            )
        )
        queued, position = await self._queue_state(task, draft.global_limit)
        return GenerationTaskCreated(
            task_id=task.id,
            exercise_id=exercise.id,
            status=TaskStatus(task.status),
            queued=queued,
            queue_position=position,
        )

    async def _ensure_generation_task_group_available(
        self,
        draft: _TaskDraft,
    ) -> None:
        active_task = await self._session.scalar(
            select(GenerationTaskRecord)
            .where(
                GenerationTaskRecord.user_id == draft.user_id,
                GenerationTaskRecord.task_group == "generation",
                GenerationTaskRecord.status.in_(["pending", "running"]),
            )
            .order_by(GenerationTaskRecord.created_at.desc())
            .limit(1)
            .with_for_update()
        )
        if active_task is not None:
            existing_exercise_id = self._exercise_id(active_task)
            message = "已有进行中的生成任务"
            if draft.scope_hash is not None:
                active_exercise = await self._session.get(
                    ExerciseRecord,
                    existing_exercise_id,
                )
                if (
                    active_exercise is not None
                    and active_exercise.kp_scope_hash == draft.scope_hash
                ):
                    message = "该考点范围已有进行中的练习"
            raise GenerationActiveScopeExists(
                existing_exercise_id,
                active_task.id,
                message,
            )
        if draft.scope_hash is None:
            return
        active_exercise = await self._session.scalar(
            select(ExerciseRecord)
            .where(
                ExerciseRecord.user_id == draft.user_id,
                ExerciseRecord.kp_scope_hash == draft.scope_hash,
                ExerciseRecord.status.in_(["preparing", "ongoing"]),
            )
            .with_for_update()
        )
        if active_exercise is not None:
            raise GenerationScopeInvalid("该考点范围已有未完成的练习")

    async def _prepare_variant_command(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        request_hash: str,
        command: CreateVariantTaskCommand,
        global_limit: int,
    ) -> _TaskDraft:
        wrong = await self._session.scalar(
            select(WrongQuestionRecord)
            .where(
                WrongQuestionRecord.id == command.wrong_id,
                WrongQuestionRecord.user_id == user_id,
            )
            .with_for_update()
        )
        if wrong is None:
            raise LookupError("错题不存在")
        question = await self._session.get(QuestionRecord, wrong.question_id)
        if (
            question is None
            or question.is_deleted
            or question.status not in {"auto_passed", "active"}
        ):
            raise VariantSourceUnavailable("原题已不可用")
        try:
            question_type = QuestionType(question.type)
        except ValueError as error:
            raise VariantSourceTypeUnsupported() from error
        if not is_variant_type_supported(question_type):
            raise VariantSourceTypeUnsupported()
        item = await self._session.get(
            ExerciseItemRecord,
            wrong.last_exercise_item_id,
        )
        if item is None:
            raise VariantSourceUnavailable("原题快照不存在")
        snapshot = dict(item.snapshot)
        try:
            snapshot_type = QuestionType(str(snapshot["type"]))
            difficulty = Difficulty(str(snapshot["difficulty"]))
            bloom_level = BloomLevel(str(snapshot["bloom_level"]))
        except (KeyError, ValueError) as error:
            raise VariantSourceUnavailable("原题快照无效") from error
        if snapshot_type is not question_type:
            raise VariantSourceTypeUnsupported("原题快照题型与当前题型不一致")
        primary_point = await self._session.scalar(
            select(KnowledgePointRecord)
            .join(
                QuestionKnowledgePointRecord,
                QuestionKnowledgePointRecord.knowledge_point_id
                == KnowledgePointRecord.id,
            )
            .where(
                QuestionKnowledgePointRecord.question_id == question.id,
                QuestionKnowledgePointRecord.is_primary.is_(True),
                KnowledgePointRecord.subject_id == question.subject_id,
                KnowledgePointRecord.is_active.is_(True),
            )
        )
        if primary_point is None:
            raise VariantSourceUnavailable("原题缺少可用主考点")
        cause = command.error_cause
        if cause is None and wrong.error_cause:
            try:
                cause = VariantCause(wrong.error_cause)
            except ValueError as error:
                raise VariantCauseRequired() from error
        if cause is None:
            raise VariantCauseRequired()
        plan = build_variant_plan(
            cause,
            count=command.count,
            difficulty=difficulty,
        )
        context: dict[str, object] = {
            "wrong_id": str(wrong.id),
            "parent_question_id": str(question.id),
            "error_cause": cause.value,
            "strategy": plan.strategy.value,
            "default_count": plan.default_count,
            "effective_count": plan.effective_count,
        }
        params: dict[str, object] = {
            "subject_id": str(question.subject_id),
            "knowledge_point_ids": [str(primary_point.id)],
            "primary_knowledge_point_id": str(primary_point.id),
            "question_counts": {question_type.value: plan.effective_count},
            "difficulty": difficulty.value,
            "difficulty_mode": "fixed",
            "bloom_levels": [bloom_level.value],
            "variant_context": context,
            "parent_question_snapshot": snapshot,
        }
        if command.error_cause is not None:
            wrong.error_cause = command.error_cause.value
        return _TaskDraft(
            user_id=user_id,
            idempotency_key=idempotency_key,
            idempotency_operation=VARIANT_IDEMPOTENCY_OPERATION,
            request_hash=request_hash,
            audit_action="variant_task_created",
            subject_id=question.subject_id,
            source="variant",
            task_type=TaskType.VARIANT,
            target_count=plan.effective_count,
            params=params,
            exercise_params={
                **params,
                "wrong_id": str(wrong.id),
                "parent_question_id": str(question.id),
                "error_cause": cause.value,
                "strategy": plan.strategy.value,
            },
            scope_hash=None,
            model="deepseek-flash",
            global_limit=global_limit,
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
                    GenerationTaskRecord.task_type.in_(GENERATION_TASK_TYPES),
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
                    GenerationTaskRecord.task_type.in_(GENERATION_TASK_TYPES),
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
                if _supplement_exercise_id(task.params) is not None:
                    exercise.total_count = await self._item_count(exercise.id)
                    exercise.updated_at = now
                    progress = task.progress
                    requested = _int_value(progress.get("target"), 0)
                    succeeded = _int_value(progress.get("succeeded"), 0)
                    self._append_supplement_record(
                        exercise,
                        task_id=task.id,
                        requested=requested,
                        succeeded=succeeded,
                        failed=max(0, requested - succeeded),
                        status=TaskStatus.CANCELLED.value,
                        error_code=None,
                        error_message="补题已取消",
                        now=now,
                    )
                else:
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
                    .where(
                        GenerationTaskRecord.status == TaskStatus.RUNNING.value,
                        GenerationTaskRecord.task_type.in_(GENERATION_TASK_TYPES),
                    )
                )
                or 0
            )
            if int(running) >= global_limit:
                return None
            task = await self._session.scalar(
                select(GenerationTaskRecord)
                .where(
                    GenerationTaskRecord.status == TaskStatus.PENDING.value,
                    GenerationTaskRecord.task_type.in_(GENERATION_TASK_TYPES),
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
            now = datetime.now(UTC)
            task.status = TaskStatus.RUNNING.value
            task.worker_id = worker_id
            task.attempts += 1
            task.started_at = task.started_at or now
            task.heartbeat_at = now
            task.timeout_at = now + timedelta(seconds=timeout_seconds)
            await self._session.flush()
            return self._map_task(task)

    async def set_runtime_model(
        self,
        task_id: UUID,
        worker_id: str,
        model: str,
    ) -> None:
        async with self._session.begin():
            task = await self._task_for_worker(task_id, worker_id)
            if task.model != model:
                task.model = model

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
                        GenerationTaskRecord.task_type.in_(GENERATION_TASK_TYPES),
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
                    if _supplement_exercise_id(task.params) is not None:
                        exercise.total_count = await self._item_count(exercise.id)
                        exercise.updated_at = now
                        requested = _int_value(task.progress.get("target"), 0)
                        self._append_supplement_record(
                            exercise,
                            task_id=task.id,
                            requested=requested,
                            succeeded=success_count,
                            failed=max(0, requested - success_count),
                            status=task.status,
                            error_code=task.error_code,
                            error_message=task.error_message,
                            now=now,
                        )
                    else:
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
                    model_source=usage.model_source,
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

    async def load_scope(self, task: GenerationTaskView) -> GenerationScopeContext:
        async with self._session.begin():
            subject_id = UUID(str(task.params["subject_id"]))
            subject = await self._session.get(SubjectRecord, subject_id)
            if subject is None:
                raise GenerationScopeInvalid("任务所属课程不存在")
            raw_ids = task.params.get("knowledge_point_ids")
            if not isinstance(raw_ids, list):
                raise GenerationScopeInvalid("任务缺少考点范围")
            point_ids = [UUID(str(value)) for value in raw_ids]
            if not point_ids:
                raise GenerationScopeInvalid("任务缺少考点范围")
            unique_ids = sorted(set(point_ids))
            points = list(
                await self._session.scalars(
                    select(KnowledgePointRecord).where(
                        KnowledgePointRecord.id.in_(unique_ids),
                        KnowledgePointRecord.subject_id == subject_id,
                    )
                )
            )
            by_id = {point.id: point for point in points}
            if len(by_id) != len(unique_ids):
                raise GenerationScopeInvalid("任务考点范围已失效")
            return GenerationScopeContext(
                subject_id=subject_id,
                subject_code=subject.code,
                points=tuple(
                    GenerationPointContext(
                        id=point_id,
                        code=by_id[point_id].code,
                        name=by_id[point_id].name,
                        reference_difficulty=Difficulty(
                            by_id[point_id].reference_difficulty
                        ),
                        bloom_levels=tuple(
                            BloomLevel(level)
                            for level in by_id[point_id].bloom_levels
                        ),
                    )
                    for point_id in point_ids
                ),
            )

    async def ensure_variant_source_available(
        self,
        task: GenerationTaskView,
    ) -> None:
        async with self._session.begin():
            raw_context = task.params.get("variant_context")
            if not isinstance(raw_context, dict):
                raise VariantSourceUnavailable("任务缺少原题上下文")
            try:
                parent_id = UUID(str(raw_context["parent_question_id"]))
                subject_id = UUID(str(task.params["subject_id"]))
            except (KeyError, ValueError) as error:
                raise VariantSourceUnavailable("任务原题信息无效") from error
            parent = await self._session.get(QuestionRecord, parent_id)
            if (
                parent is None
                or parent.subject_id != subject_id
                or parent.is_deleted
                or parent.status not in {"auto_passed", "active"}
            ):
                raise VariantSourceUnavailable("原题已不可用")

    async def exact_stem_exists(
        self,
        *,
        subject_id: UUID,
        owner_id: UUID,
        normalized_stem_hash: str,
    ) -> bool:
        async with self._session.begin():
            found = await self._session.scalar(
                select(QuestionRecord.id)
                .where(
                    QuestionRecord.subject_id == subject_id,
                    QuestionRecord.normalized_stem_hash == normalized_stem_hash,
                    QuestionRecord.is_deleted.is_(False),
                    self._visible_candidate_pool(owner_id),
                )
                .limit(1)
            )
            return found is not None

    async def similar_question_exists(
        self,
        *,
        subject_id: UUID,
        owner_id: UUID,
        primary_point_id: UUID,
        query_vector: tuple[float, ...],
        embedding_model: str,
        embedding_dimension: int,
        threshold: float,
    ) -> bool:
        async with self._session.begin():
            distance = QuestionRecord.embedding.cosine_distance(list(query_vector))
            found = await self._session.scalar(
                select(QuestionRecord.id)
                .join(
                    QuestionKnowledgePointRecord,
                    QuestionKnowledgePointRecord.question_id == QuestionRecord.id,
                )
                .where(
                    QuestionRecord.subject_id == subject_id,
                    QuestionRecord.is_deleted.is_(False),
                    QuestionRecord.embedding.is_not(None),
                    QuestionRecord.embedding_model == embedding_model,
                    QuestionRecord.embedding_dimension == embedding_dimension,
                    QuestionKnowledgePointRecord.is_primary.is_(True),
                    QuestionKnowledgePointRecord.knowledge_point_id
                    == primary_point_id,
                    distance <= 1.0 - threshold,
                    self._visible_candidate_pool(owner_id),
                )
                .limit(1)
            )
            return found is not None

    async def record_step(
        self,
        task_id: UUID,
        worker_id: str,
        *,
        question_index: int,
        stage: TaskStage,
        status: TaskStepStatus,
        gate: str | None,
        attempt: int,
        detail: dict[str, object],
    ) -> None:
        async with self._session.begin():
            task = await self._task_for_worker(task_id, worker_id)
            now = datetime.now(UTC)
            task.heartbeat_at = now
            task.progress = {**task.progress, "stage": stage.value}
            step = await self._step_for_update(task_id, question_index)
            if step is None:
                step = TaskStepRecord(
                    id=uuid4(),
                    task_id=task_id,
                    question_index=question_index,
                    stage=stage.value,
                    status=status.value,
                    gate=gate,
                    attempt=attempt,
                    detail=detail,
                    created_at=now,
                    updated_at=now,
                )
                self._session.add(step)
            else:
                step.stage = stage.value
                step.status = status.value
                step.gate = gate
                step.attempt = attempt
                step.detail = detail
                step.updated_at = now

    async def persist_accepted_question(
        self,
        task_id: UUID,
        worker_id: str,
        *,
        user_id: UUID,
        subject_id: UUID,
        primary_knowledge_point_id: UUID,
        question_index: int,
        question: GeneratedQuestion,
        embedding: tuple[float, ...] | None,
        embedding_model: str | None,
        embedding_dimension: int | None,
        quality_score: float,
        quality_detail: dict[str, object],
        source_model: str,
        attempt: int,
        step_detail: dict[str, object],
        parent_question_id: UUID | None = None,
    ) -> UUID:
        async with self._session.begin():
            task = await self._task_for_worker(task_id, worker_id)
            if task.user_id != user_id:
                raise GenerationScopeInvalid("生成任务归属不一致")
            exercise_id = self._exercise_id(task)
            exercise = await self._session.scalar(
                select(ExerciseRecord)
                .where(ExerciseRecord.id == exercise_id)
                .with_for_update()
            )
            if exercise is None or exercise.subject_id != subject_id:
                raise GenerationScopeInvalid("生成任务缺少有效练习会话")
            if (
                _supplement_exercise_id(task.params) is not None
                and exercise.status != "ongoing"
            ):
                raise SupplementExerciseClosed()
            if parent_question_id is not None:
                parent = await self._session.get(
                    QuestionRecord,
                    parent_question_id,
                )
                if (
                    parent is None
                    or parent.subject_id != subject_id
                    or parent.is_deleted
                    or parent.status not in {"auto_passed", "active"}
                ):
                    raise VariantSourceUnavailable("原题已不可用")
            points = list(
                await self._session.scalars(
                    select(KnowledgePointRecord).where(
                        KnowledgePointRecord.subject_id == subject_id,
                        KnowledgePointRecord.code.in_(question.knowledge_point_codes),
                    )
                )
            )
            point_by_code = {point.code: point for point in points}
            if len(point_by_code) != len(question.knowledge_point_codes):
                raise GenerationScopeInvalid("模型返回了不存在的考点编号")
            primary_point = point_by_code.get(
                question.primary_knowledge_point_code
            )
            if primary_point is None or primary_point.id != primary_knowledge_point_id:
                raise GenerationScopeInvalid("模型返回的主考点与目标不一致")

            question_id = uuid4()
            now = datetime.now(UTC)
            stem_hash = hashlib.sha256(
                normalize_question_stem(question.stem).encode("utf-8")
            ).hexdigest()
            disclaimer = "AI 生成，仅供练习参考"
            snapshot: dict[str, object] = {
                **question.model_dump(mode="json"),
                "quality_score": quality_score,
                "quality_detail": quality_detail,
                "source_model": source_model,
                "disclaimer": disclaimer,
            }
            self._session.add(
                QuestionRecord(
                    id=question_id,
                    parent_question_id=parent_question_id,
                    subject_id=subject_id,
                    type=question.type.value,
                    stem=question.stem,
                    normalized_stem_hash=stem_hash,
                    options=[
                        option.model_dump(mode="json") for option in question.options
                    ],
                    answer=question.answer.model_dump(mode="json"),
                    analysis=question.analysis,
                    error_cause_hint=question.error_cause_hint,
                    difficulty=question.difficulty.value,
                    bloom_level=question.bloom_level.value,
                    self_assessed_difficulty=question.self_assessed_difficulty.value,
                    payload={"disclaimer": disclaimer},
                    owner_id=user_id,
                    visibility="private",
                    source="ai",
                    source_model=source_model,
                    quality_score=Decimal(str(quality_score)),
                    quality_detail=quality_detail,
                    status="auto_passed",
                    version=1,
                    embedding=None if embedding is None else list(embedding),
                    embedding_model=embedding_model if embedding is not None else None,
                    embedding_dimension=(
                        embedding_dimension if embedding is not None else None
                    ),
                    is_deleted=False,
                    created_by=user_id,
                    created_at=now,
                    updated_at=now,
                )
            )
            await self._session.flush()
            for code in question.knowledge_point_codes:
                self._session.add(
                    QuestionKnowledgePointRecord(
                        question_id=question_id,
                        knowledge_point_id=point_by_code[code].id,
                        subject_id=subject_id,
                        is_primary=code == question.primary_knowledge_point_code,
                    )
                )
            max_seq = (
                await self._session.scalar(
                    select(func.coalesce(func.max(ExerciseItemRecord.seq), 0)).where(
                        ExerciseItemRecord.exercise_id == exercise_id
                    )
                )
                or 0
            )
            self._session.add(
                ExerciseItemRecord(
                    id=uuid4(),
                    exercise_id=exercise_id,
                    question_id=question_id,
                    snapshot=snapshot,
                    seq=int(max_seq) + 1,
                    answer=None,
                    is_correct=None,
                    error_cause=None,
                    duration_ms=None,
                )
            )
            if exercise.status == "preparing":
                exercise.status = "ongoing"
            exercise.updated_at = now

            progress = dict(task.progress)
            previous = progress.get("succeeded", 0)
            succeeded = (previous if isinstance(previous, int) else 0) + 1
            progress["succeeded"] = succeeded
            progress["stage"] = TaskStage.PERSISTING.value
            task.progress = progress
            task.heartbeat_at = now
            result = dict(task.result or {})
            raw_ids = result.get("question_ids", [])
            question_ids = list(raw_ids) if isinstance(raw_ids, list) else []
            question_ids.append(str(question_id))
            result["question_ids"] = question_ids
            task.result = result

            step = await self._step_for_update(task_id, question_index)
            step_detail = {
                **step_detail,
                "question_id": str(question_id),
            }
            if step is None:
                self._session.add(
                    TaskStepRecord(
                        id=uuid4(),
                        task_id=task_id,
                        question_index=question_index,
                        stage=TaskStage.PERSISTING.value,
                        status=TaskStepStatus.PASSED.value,
                        gate=None,
                        attempt=attempt,
                        detail=step_detail,
                        created_at=now,
                        updated_at=now,
                    )
                )
            else:
                step.stage = TaskStage.PERSISTING.value
                step.status = TaskStepStatus.PASSED.value
                step.gate = None
                step.attempt = attempt
                step.detail = step_detail
                step.updated_at = now
            return question_id

    async def finalize_task(
        self,
        task_id: UUID,
        worker_id: str,
        *,
        status: TaskStatus,
        result: dict[str, object],
        error_code: str | None,
        error_message: str | None,
    ) -> None:
        async with self._session.begin():
            task = await self._task_for_worker(task_id, worker_id)
            now = datetime.now(UTC)
            task.status = status.value
            task.result = result
            task.error_code = error_code
            task.error_message = error_message
            task.finished_at = now
            supplement_id = _supplement_exercise_id(task.params)
            if supplement_id is not None:
                exercise = await self._session.scalar(
                    select(ExerciseRecord)
                    .where(
                        ExerciseRecord.id == self._exercise_id(task)
                    )
                    .with_for_update()
                )
            else:
                exercise = await self._session.get(
                    ExerciseRecord, self._exercise_id(task)
                )
            if exercise is not None:
                if supplement_id is not None:
                    exercise.total_count = await self._item_count(exercise.id)
                    exercise.updated_at = now
                    requested = _int_value(
                        result.get("target"),
                        _int_value(task.progress.get("target"), 0),
                    )
                    succeeded = _int_value(result.get("succeeded"), 0)
                    failed = _int_value(
                        result.get("failed"), max(0, requested - succeeded)
                    )
                    self._append_supplement_record(
                        exercise,
                        task_id=task.id,
                        requested=requested,
                        succeeded=succeeded,
                        failed=failed,
                        status=status.value,
                        error_code=error_code,
                        error_message=error_message,
                        now=now,
                    )
                else:
                    raw_succeeded = result.get("succeeded", 0)
                    actual = (
                        raw_succeeded
                        if isinstance(raw_succeeded, int)
                        and not isinstance(raw_succeeded, bool)
                        else 0
                    )
                    exercise.total_count = actual
                    exercise.status = "ongoing" if actual > 0 else "abandoned"
                    exercise.updated_at = now

    async def _item_count(self, exercise_id: UUID) -> int:
        count = await self._session.scalar(
            select(func.count())
            .select_from(ExerciseItemRecord)
            .where(ExerciseItemRecord.exercise_id == exercise_id)
        )
        return int(count or 0)

    @staticmethod
    def _append_supplement_record(
        exercise: ExerciseRecord,
        *,
        task_id: UUID,
        requested: int,
        succeeded: int,
        failed: int,
        status: str,
        error_code: str | None,
        error_message: str | None,
        now: datetime,
    ) -> None:
        raw_params = exercise.params_snapshot
        params: dict[str, object] = (
            dict(raw_params) if isinstance(raw_params, dict) else {}
        )
        raw_supplements = params.get("supplements")
        supplements: list[object] = (
            list(raw_supplements) if isinstance(raw_supplements, list) else []
        )
        supplements.append(
            {
                "task_id": str(task_id),
                "requested": requested,
                "succeeded": succeeded,
                "failed": failed,
                "status": status,
                "error_code": error_code,
                "error_message": error_message,
                "finished_at": now.isoformat(),
            }
        )
        params["supplements"] = supplements
        exercise.params_snapshot = params

    async def _step_for_update(
        self,
        task_id: UUID,
        question_index: int,
    ) -> TaskStepRecord | None:
        return await self._session.scalar(
            select(TaskStepRecord)
            .where(
                TaskStepRecord.task_id == task_id,
                TaskStepRecord.question_index == question_index,
            )
            .with_for_update()
        )

    @staticmethod
    def _visible_candidate_pool(owner_id: UUID) -> ColumnElement[bool]:
        return or_(
            and_(
                QuestionRecord.status == "active",
                QuestionRecord.visibility == "public",
            ),
            and_(
                QuestionRecord.status == "auto_passed",
                QuestionRecord.visibility == "private",
                QuestionRecord.owner_id == owner_id,
            ),
        )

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
            if question_type not in _OBJECTIVE_QUESTION_TYPES:
                raise GenerationTypeNotSupported()
            if (
                isinstance(count, bool)
                or not isinstance(count, int)
                or not 1 <= count <= 20
            ):
                raise GenerationCountNotSupported()
            normalized_counts[question_type] = count
        target_count = sum(normalized_counts.values())
        if not 5 <= target_count <= 20:
            raise GenerationCountNotSupported()
        ordered_counts = {
            question_type.value: normalized_counts[question_type]
            for question_type in _OBJECTIVE_QUESTION_TYPES
            if question_type in normalized_counts
        }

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
            "question_counts": ordered_counts,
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
                .where(
                    GenerationTaskRecord.status == TaskStatus.RUNNING.value,
                    GenerationTaskRecord.task_type.in_(GENERATION_TASK_TYPES),
                )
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
                    GenerationTaskRecord.task_type.in_(GENERATION_TASK_TYPES),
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
                GenerationTaskRecord.task_type.in_(GENERATION_TASK_TYPES),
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
