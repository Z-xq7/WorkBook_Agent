"""自动组卷的 PostgreSQL 数据加载、预览与确认落库。"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.exercise_ports import ExerciseNotFound
from app.application.generation_ports import (
    GenerationActiveScopeExists,
    IdempotencyKeyConflict,
)
from app.application.workbook_ports import (
    PaperCandidateFilter,
    PaperCandidateItemView,
    PaperCandidatePageView,
    PaperPreviewItemView,
    PaperPreviewView,
    PaperRequest,
    PaperScopeInvalid,
    PaperScopeView,
    PaperSubjectView,
    SubjectNotFound,
    SupplementInProgress,
    SupplementPointCountView,
    WorkbookCreatedView,
    WorkbookSupplementCreatedView,
)
from app.domain.attribution import AttributionConclusion
from app.domain.generation import TaskStatus, TaskType
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.paper import (
    POOL_RECENT_DAYS,
    TOTAL_COUNT_MAX,
    TOTAL_COUNT_MIN,
    BloomSubstitution,
    CandidateSource,
    DifficultyReport,
    KpAllocation,
    PaperCandidate,
    PaperConstraints,
    PaperItem,
    PaperPointState,
    PaperReport,
    PaperStrategy,
    PoolStats,
    UncoveredPoint,
    allocated_knowledge_point_ids,
    build_paper,
    evaluate_selection,
    is_duplicate_candidate,
)
from app.domain.paper_supplement import (
    SUPPLEMENT_BLOOM_LEVELS,
    SupplementPointGap,
    SupplementUnavailable,
    build_supplement_plan,
)
from app.domain.questions import ChoiceOption, QuestionType
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.exercise_snapshot import (
    DEFAULT_DISCLAIMER,
    OBJECTIVE_QUESTION_TYPES,
    QuestionSnapshotMeta,
    build_item_snapshot,
)
from app.infrastructure.generation_models import GenerationTaskRecord, IdempotencyRecord
from app.infrastructure.knowledge_models import (
    AuditLogRecord,
    ChapterRecord,
    KnowledgePointRecord,
    KnowledgeRelationRecord,
    SubjectRecord,
)
from app.infrastructure.mastery_models import MasteryRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)

WORKBOOK_IDEMPOTENCY_OPERATION = "workbook.create"
SUPPLEMENT_IDEMPOTENCY_OPERATION = "exercise.supplement"
IDEMPOTENCY_TTL = timedelta(hours=24)
GENERATION_GROUP_TASK_TYPES: tuple[str, ...] = (
    TaskType.GENERATE.value,
    TaskType.VARIANT.value,
)
_ACTIVE_TASK_STATUSES: tuple[str, ...] = (
    TaskStatus.PENDING.value,
    TaskStatus.RUNNING.value,
)
_DIFFICULTY_ORDER: tuple[Difficulty, ...] = (
    Difficulty.BASIC,
    Difficulty.INTERMEDIATE,
    Difficulty.ADVANCED,
)
_DIFFICULTY_RANK: dict[Difficulty, int] = {
    difficulty: index for index, difficulty in enumerate(_DIFFICULTY_ORDER)
}
_BLOOM_ORDER: tuple[BloomLevel, ...] = (
    BloomLevel.REMEMBER,
    BloomLevel.UNDERSTAND,
    BloomLevel.APPLY,
    BloomLevel.ANALYZE,
)
_BLOOM_RANK: dict[BloomLevel, int] = {
    level: index for index, level in enumerate(_BLOOM_ORDER)
}


@dataclass(frozen=True, slots=True)
class _LoadedPaperData:
    subject: PaperSubjectView
    scope: PaperScopeView
    scope_point_ids: tuple[UUID, ...]
    points: tuple[PaperPointState, ...]
    point_states_by_id: Mapping[UUID, PaperPointState]
    candidates: tuple[PaperCandidate, ...]
    question_meta: Mapping[UUID, QuestionSnapshotMeta]
    prerequisite_links: Mapping[UUID, UUID]
    relations: tuple[tuple[UUID, UUID], ...]


class SqlAlchemyWorkbookStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def preview(
        self,
        *,
        user_id: UUID,
        command: PaperRequest,
        seed: int | None,
        now: datetime,
    ) -> PaperPreviewView:
        async with self._session.begin():
            data = await load_paper_data(
                self._session,
                user_id=user_id,
                command=command,
                now=now,
            )
            plan = build_paper(
                points=data.points,
                candidates=data.candidates,
                constraints=PaperConstraints(
                    total_count=command.total_count,
                    scope_kp_ids=data.scope_point_ids,
                ),
                strategy=command.strategy,
                prerequisite_links=data.prerequisite_links,
                relations=data.relations,
                seed=seed,
            )
            items = tuple(
                _preview_item(item, data.question_meta) for item in plan.items
            )
            return PaperPreviewView(
                subject=data.subject,
                strategy=command.strategy,
                total_count=command.total_count,
                scope=data.scope,
                items=items,
                report=plan.report,
            )

    async def preview_selection(
        self,
        *,
        user_id: UUID,
        command: PaperRequest,
        question_ids: tuple[UUID, ...],
        now: datetime,
    ) -> PaperPreviewView:
        async with self._session.begin():
            data = await load_paper_data(
                self._session,
                user_id=user_id,
                command=command,
                now=now,
            )
            report = evaluate_selection(
                points=data.points,
                candidates=data.candidates,
                constraints=PaperConstraints(
                    total_count=command.total_count,
                    scope_kp_ids=data.scope_point_ids,
                ),
                selected_question_ids=question_ids,
                strategy=command.strategy,
                prerequisite_links=data.prerequisite_links,
            )
            items = tuple(
                _preview_item_view(
                    seq=seq,
                    question_id=question_id,
                    question_meta=data.question_meta,
                )
                for seq, question_id in enumerate(question_ids, start=1)
            )
            return PaperPreviewView(
                subject=data.subject,
                strategy=command.strategy,
                total_count=command.total_count,
                scope=data.scope,
                items=items,
                report=report,
            )

    async def list_candidates(
        self,
        *,
        user_id: UUID,
        command: PaperRequest,
        exclude_question_ids: tuple[UUID, ...],
        filters: PaperCandidateFilter,
        now: datetime,
    ) -> PaperCandidatePageView:
        async with self._session.begin():
            data = await load_paper_data(
                self._session,
                user_id=user_id,
                command=command,
                now=now,
            )
            constraints = PaperConstraints(
                total_count=command.total_count,
                scope_kp_ids=data.scope_point_ids,
            )
            allocated_ids = allocated_knowledge_point_ids(
                points=data.points,
                constraints=constraints,
                strategy=command.strategy,
                prerequisite_links=data.prerequisite_links,
            )
            kp_rank = {
                kp_id: index for index, kp_id in enumerate(allocated_ids)
            }
            selected_ids = set(exclude_question_ids)
            selected_candidates = tuple(
                candidate
                for candidate in data.candidates
                if candidate.question_id in selected_ids
            )
            keyword = (
                None
                if filters.keyword is None or not filters.keyword.strip()
                else filters.keyword.strip().casefold()
            )
            matched: list[tuple[PaperCandidate, QuestionSnapshotMeta]] = []
            for candidate in data.candidates:
                if candidate.primary_kp_id not in kp_rank:
                    continue
                if candidate.recently_answered:
                    continue
                if candidate.question_id in selected_ids:
                    continue
                if any(
                    is_duplicate_candidate(candidate, chosen)
                    for chosen in selected_candidates
                ):
                    continue
                meta = data.question_meta[candidate.question_id]
                if (
                    filters.knowledge_point_id is not None
                    and meta.primary_knowledge_point_id
                    != filters.knowledge_point_id
                ):
                    continue
                if (
                    filters.difficulty is not None
                    and meta.difficulty is not filters.difficulty
                ):
                    continue
                if (
                    filters.question_type is not None
                    and meta.type is not filters.question_type
                ):
                    continue
                if keyword is not None and keyword not in meta.stem.casefold():
                    continue
                matched.append((candidate, meta))
            matched.sort(
                key=lambda entry: (
                    kp_rank[entry[0].primary_kp_id],
                    _DIFFICULTY_RANK[entry[1].difficulty],
                    _BLOOM_RANK[entry[1].bloom_level],
                    (1, 0.0)
                    if entry[0].quality_score is None
                    else (0, -entry[0].quality_score),
                    -entry[0].created_at.timestamp(),
                    str(entry[0].question_id),
                )
            )
            total = len(matched)
            start = (filters.page - 1) * filters.size
            window = matched[start : start + filters.size]
            items = tuple(
                PaperCandidateItemView(
                    question_id=meta.question_id,
                    type=meta.type,
                    stem=meta.stem,
                    options=meta.options,
                    difficulty=meta.difficulty,
                    bloom_level=meta.bloom_level,
                    knowledge_point_id=meta.primary_knowledge_point_id,
                    knowledge_point_code=meta.primary_knowledge_point_code,
                    knowledge_point_name=meta.primary_knowledge_point_name,
                    source=meta.source,
                )
                for _candidate, meta in window
            )
            return PaperCandidatePageView(
                total=total,
                page=filters.page,
                size=filters.size,
                items=items,
            )

    async def create(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        request_hash: str,
        command: PaperRequest,
        question_ids: tuple[UUID, ...],
        selection_seed: int | None,
        now: datetime,
    ) -> WorkbookCreatedView:
        async with self._session.begin():
            lock_key = int.from_bytes(
                hashlib.sha256(
                    f"{user_id}:{WORKBOOK_IDEMPOTENCY_OPERATION}:{idempotency_key}".encode()
                ).digest()[:8],
                "big",
                signed=True,
            )
            await self._session.execute(
                text("SELECT pg_advisory_xact_lock(:lock_key)"),
                {"lock_key": lock_key},
            )
            existing_record = await self._session.scalar(
                select(IdempotencyRecord)
                .where(
                    IdempotencyRecord.user_id == user_id,
                    IdempotencyRecord.operation == WORKBOOK_IDEMPOTENCY_OPERATION,
                    IdempotencyRecord.idempotency_key == idempotency_key,
                )
                .with_for_update()
            )
            if existing_record is not None and existing_record.expires_at > now:
                if existing_record.request_hash != request_hash:
                    raise IdempotencyKeyConflict()
                return _created_from_snapshot(existing_record.response_snapshot)

            data = await load_paper_data(
                self._session,
                user_id=user_id,
                command=command,
                now=now,
            )
            report = evaluate_selection(
                points=data.points,
                candidates=data.candidates,
                constraints=PaperConstraints(
                    total_count=command.total_count,
                    scope_kp_ids=data.scope_point_ids,
                ),
                selected_question_ids=question_ids,
                strategy=command.strategy,
                prerequisite_links=data.prerequisite_links,
            )
            exercise_id = uuid4()
            params_snapshot: dict[str, object] = {
                "source": "workbook",
                "strategy": command.strategy.value,
                "constraints": {
                    "subject_id": str(command.subject_id),
                    "total_count": command.total_count,
                    "chapter_ids": [str(value) for value in data.scope.chapter_ids],
                    "knowledge_point_ids": [
                        str(value) for value in data.scope.knowledge_point_ids
                    ],
                },
                "report": _report_to_snapshot(report),
                "selection_seed": (
                    selection_seed
                    if command.strategy is PaperStrategy.RANDOM
                    else None
                ),
                "generated_at": now.isoformat(),
            }
            self._session.add(
                ExerciseRecord(
                    id=exercise_id,
                    user_id=user_id,
                    subject_id=command.subject_id,
                    source="workbook",
                    params_snapshot=params_snapshot,
                    status="ongoing",
                    total_count=len(question_ids),
                    kp_scope_hash=None,
                    correct_count=None,
                    started_at=now,
                    submitted_at=None,
                    offline_mode=True,
                    created_at=now,
                    updated_at=now,
                )
            )
            await self._session.flush()
            item_records: list[ExerciseItemRecord] = []
            for seq, question_id in enumerate(question_ids, start=1):
                meta = data.question_meta[question_id]
                item_records.append(
                    ExerciseItemRecord(
                        id=uuid4(),
                        exercise_id=exercise_id,
                        question_id=question_id,
                        snapshot=build_item_snapshot(meta),
                        seq=seq,
                        answer=None,
                        is_correct=None,
                        error_cause=None,
                        duration_ms=None,
                    )
                )
            self._session.add_all(item_records)
            view = WorkbookCreatedView(
                exercise_id=exercise_id,
                source="workbook",
                total_count=len(question_ids),
                item_count=len(question_ids),
                offline_mode=True,
                report=report,
            )
            response_snapshot = _created_to_snapshot(view)
            if existing_record is None:
                self._session.add(
                    IdempotencyRecord(
                        id=uuid4(),
                        user_id=user_id,
                        operation=WORKBOOK_IDEMPOTENCY_OPERATION,
                        idempotency_key=idempotency_key,
                        request_hash=request_hash,
                        resource_type="exercise",
                        resource_id=exercise_id,
                        response_snapshot=response_snapshot,
                        created_at=now,
                        expires_at=now + IDEMPOTENCY_TTL,
                    )
                )
            else:
                existing_record.request_hash = request_hash
                existing_record.resource_type = "exercise"
                existing_record.resource_id = exercise_id
                existing_record.response_snapshot = response_snapshot
                existing_record.created_at = now
                existing_record.expires_at = now + IDEMPOTENCY_TTL
            return view


    async def create_supplement(
        self,
        *,
        user_id: UUID,
        exercise_id: UUID,
        idempotency_key: str,
        request_hash: str,
        model: str,
        global_limit: int,
        now: datetime,
    ) -> WorkbookSupplementCreatedView:
        async with self._session.begin():
            lock_key = int.from_bytes(
                hashlib.sha256(
                    f"{user_id}:generation-task-create".encode()
                ).digest()[:8],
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
                    IdempotencyRecord.operation == SUPPLEMENT_IDEMPOTENCY_OPERATION,
                    IdempotencyRecord.idempotency_key == idempotency_key,
                )
                .with_for_update()
            )
            if idempotency is not None and idempotency.expires_at > now:
                if idempotency.request_hash != request_hash:
                    raise IdempotencyKeyConflict()
                return _supplement_from_snapshot(idempotency.response_snapshot)

            exercise = await self._session.scalar(
                select(ExerciseRecord)
                .where(
                    ExerciseRecord.id == exercise_id,
                    ExerciseRecord.user_id == user_id,
                )
                .with_for_update()
            )
            if exercise is None:
                raise ExerciseNotFound()
            if exercise.source != "workbook" or exercise.status != "ongoing":
                raise SupplementUnavailable()

            # 创建流程由用户级咨询锁串行化；此处不加任务行锁，避免与
            # Worker“任务行 → 练习行”的加锁顺序形成死锁。
            active_tasks = list(
                await self._session.scalars(
                    select(GenerationTaskRecord)
                    .where(
                        GenerationTaskRecord.user_id == user_id,
                        GenerationTaskRecord.task_group == "generation",
                        GenerationTaskRecord.status.in_(_ACTIVE_TASK_STATUSES),
                    )
                    .order_by(GenerationTaskRecord.created_at.desc())
                )
            )
            for active_task in active_tasks:
                raw_marker = active_task.params.get("supplement_exercise_id")
                if raw_marker == str(exercise.id):
                    raise SupplementInProgress()
            if active_tasks:
                active_task = active_tasks[0]
                existing_exercise_id = exercise.id
                raw_exercise_id = active_task.params.get("exercise_id")
                if isinstance(raw_exercise_id, str):
                    try:
                        existing_exercise_id = UUID(raw_exercise_id)
                    except ValueError:
                        existing_exercise_id = exercise.id
                raise GenerationActiveScopeExists(
                    existing_exercise_id,
                    active_task.id,
                    "已有进行中的生成任务，请等待完成或取消后再补题",
                )

            item_count = int(
                await self._session.scalar(
                    select(func.count())
                    .select_from(ExerciseItemRecord)
                    .where(ExerciseItemRecord.exercise_id == exercise.id)
                )
                or 0
            )
            target_count = _required_snapshot_target_count(
                exercise.params_snapshot
            )
            point_gaps, enforced, target_difficulty, actual_difficulty = (
                _snapshot_supplement_inputs(exercise.params_snapshot)
            )
            plan = build_supplement_plan(
                target_count=target_count,
                actual_count=item_count,
                point_gaps=point_gaps,
                difficulty_enforced=enforced,
                difficulty_target=target_difficulty,
                difficulty_actual=actual_difficulty,
            )
            plan_point_ids = list(dict.fromkeys(plan.knowledge_point_ids))
            available_points = list(
                await self._session.scalars(
                    select(KnowledgePointRecord.id).where(
                        KnowledgePointRecord.id.in_(plan_point_ids),
                        KnowledgePointRecord.subject_id == exercise.subject_id,
                        KnowledgePointRecord.is_active.is_(True),
                    )
                )
            )
            if len(set(available_points)) != len(plan_point_ids):
                raise SupplementUnavailable(
                    "补题目标考点已停用或不属于该课程，请重新组卷"
                )

            task_id = uuid4()
            question_counts = {
                question_type.value: count
                for question_type, count in plan.question_counts
            }
            task_params: dict[str, object] = {
                "subject_id": str(exercise.subject_id),
                "knowledge_point_ids": [
                    str(value) for value in plan.knowledge_point_ids
                ],
                "primary_knowledge_point_id": str(plan.knowledge_point_ids[0]),
                "question_counts": question_counts,
                "difficulty": plan.difficulty.value,
                "difficulty_mode": "fixed",
                "bloom_levels": [
                    level.value for level in SUPPLEMENT_BLOOM_LEVELS
                ],
                "question_type_sequence": [
                    question_type.value
                    for question_type in plan.question_type_sequence
                ],
                "exercise_id": str(exercise.id),
                "supplement_exercise_id": str(exercise.id),
            }
            task = GenerationTaskRecord(
                id=task_id,
                user_id=user_id,
                task_type=TaskType.GENERATE.value,
                task_group="generation",
                status=TaskStatus.PENDING.value,
                params=task_params,
                progress={
                    "stage": "retrieving",
                    "target": plan.requested_count,
                    "succeeded": 0,
                    "failed": 0,
                    "details": [],
                },
                result=None,
                error_code=None,
                error_message=None,
                idempotency_key=idempotency_key,
                model=model,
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
            self._session.add(task)
            await self._session.flush()
            queued, position = await self._supplement_queue_state(
                task,
                global_limit=global_limit,
            )
            view = WorkbookSupplementCreatedView(
                task_id=task.id,
                exercise_id=exercise.id,
                requested_count=plan.requested_count,
                status=TaskStatus(task.status),
                queued=queued,
                queue_position=position,
                knowledge_points=tuple(
                    SupplementPointCountView(
                        knowledge_point_id=item.kp_id,
                        kp_code=item.kp_code,
                        kp_name=item.kp_name,
                        count=item.count,
                    )
                    for item in plan.knowledge_point_counts
                ),
                difficulty=plan.difficulty,
                question_counts=question_counts,
            )
            snapshot = _supplement_created_to_snapshot(view)
            if idempotency is None:
                self._session.add(
                    IdempotencyRecord(
                        id=uuid4(),
                        user_id=user_id,
                        operation=SUPPLEMENT_IDEMPOTENCY_OPERATION,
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
                idempotency.resource_type = "generation_task"
                idempotency.resource_id = task.id
                idempotency.response_snapshot = snapshot
                idempotency.created_at = now
                idempotency.expires_at = now + IDEMPOTENCY_TTL
            self._session.add(
                AuditLogRecord(
                    id=uuid4(),
                    actor_id=user_id,
                    action="workbook_supplement_created",
                    target_type="generation_task",
                    target_id=task.id,
                    before=None,
                    after={
                        "exercise_id": str(exercise.id),
                        "requested_count": plan.requested_count,
                        "difficulty": plan.difficulty.value,
                    },
                )
            )
            return view

    async def _supplement_queue_state(
        self,
        task: GenerationTaskRecord,
        *,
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
                    GenerationTaskRecord.task_type.in_(GENERATION_GROUP_TASK_TYPES),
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
                    GenerationTaskRecord.task_type.in_(GENERATION_GROUP_TASK_TYPES),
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


async def load_paper_data(
    session: AsyncSession,
    *,
    user_id: UUID,
    command: PaperRequest,
    now: datetime,
) -> _LoadedPaperData:
    """固定十次查询批量加载组卷所需的课程、考点、候选题与学习数据。"""

    subject = await session.scalar(
        select(SubjectRecord).where(
            SubjectRecord.id == command.subject_id,
            SubjectRecord.is_active.is_(True),
        )
    )
    if subject is None:
        raise SubjectNotFound()

    chapter_rows = list(
        await session.scalars(
            select(ChapterRecord)
            .where(
                ChapterRecord.subject_id == subject.id,
                ChapterRecord.is_active.is_(True),
            )
            .order_by(
                ChapterRecord.sort_order,
                ChapterRecord.code,
                ChapterRecord.id,
            )
        )
    )
    chapter_by_id = {chapter.id: chapter for chapter in chapter_rows}

    point_rows = list(
        (
            await session.execute(
                select(KnowledgePointRecord, ChapterRecord)
                .join(
                    ChapterRecord,
                    ChapterRecord.id == KnowledgePointRecord.chapter_id,
                )
                .where(
                    KnowledgePointRecord.subject_id == subject.id,
                    KnowledgePointRecord.is_active.is_(True),
                    ChapterRecord.subject_id == subject.id,
                    ChapterRecord.is_active.is_(True),
                )
                .order_by(
                    ChapterRecord.sort_order,
                    ChapterRecord.code,
                    KnowledgePointRecord.sort_order,
                    KnowledgePointRecord.code,
                    KnowledgePointRecord.id,
                )
            )
        ).all()
    )
    point_by_id = {point.id: point for point, _chapter in point_rows}
    chapter_order = {
        chapter.id: index for index, chapter in enumerate(chapter_rows)
    }
    ordered_point_ids = [point.id for point, _chapter in point_rows]

    requested_chapter_ids = list(dict.fromkeys(command.chapter_ids))
    requested_kp_ids = list(dict.fromkeys(command.knowledge_point_ids))
    if any(chapter_id not in chapter_by_id for chapter_id in requested_chapter_ids):
        raise PaperScopeInvalid("所选章节不存在、已停用或不属于该课程")
    if any(kp_id not in point_by_id for kp_id in requested_kp_ids):
        raise PaperScopeInvalid("所选考点不存在、已停用或不属于该课程")
    if not requested_chapter_ids and not requested_kp_ids:
        scope_set = set(point_by_id)
    else:
        scope_set = set(requested_kp_ids)
        requested_chapter_set = set(requested_chapter_ids)
        scope_set.update(
            point.id
            for point, chapter in point_rows
            if chapter.id in requested_chapter_set
        )
    if not scope_set:
        raise PaperScopeInvalid("所选范围没有可用考点")
    scope_point_ids = tuple(
        kp_id for kp_id in ordered_point_ids if kp_id in scope_set
    )
    echo_chapter_ids = tuple(
        chapter_id
        for chapter_id in sorted(
            chapter_by_id,
            key=lambda value: chapter_order[value],
        )
        if chapter_id in set(requested_chapter_ids)
    )
    echo_kp_ids = tuple(
        kp_id for kp_id in ordered_point_ids if kp_id in set(requested_kp_ids)
    )

    visible_pool = or_(
        and_(
            QuestionRecord.status == "active",
            QuestionRecord.visibility == "public",
        ),
        and_(
            QuestionRecord.status == "auto_passed",
            QuestionRecord.visibility == "private",
            QuestionRecord.owner_id == user_id,
        ),
    )
    candidate_rows = list(
        (
            await session.execute(
                select(
                    QuestionRecord,
                    QuestionKnowledgePointRecord.knowledge_point_id,
                )
                .join(
                    QuestionKnowledgePointRecord,
                    and_(
                        QuestionKnowledgePointRecord.question_id
                        == QuestionRecord.id,
                        QuestionKnowledgePointRecord.is_primary.is_(True),
                    ),
                )
                .join(
                    KnowledgePointRecord,
                    and_(
                        KnowledgePointRecord.id
                        == QuestionKnowledgePointRecord.knowledge_point_id,
                        KnowledgePointRecord.subject_id
                        == QuestionRecord.subject_id,
                        KnowledgePointRecord.is_active.is_(True),
                    ),
                )
                .join(
                    ChapterRecord,
                    and_(
                        ChapterRecord.id == KnowledgePointRecord.chapter_id,
                        ChapterRecord.subject_id == QuestionRecord.subject_id,
                        ChapterRecord.is_active.is_(True),
                    ),
                )
                .where(
                    QuestionRecord.subject_id == subject.id,
                    QuestionRecord.is_deleted.is_(False),
                    QuestionRecord.type.in_(OBJECTIVE_QUESTION_TYPES),
                    visible_pool,
                )
                .order_by(QuestionRecord.created_at.desc(), QuestionRecord.id)
            )
        ).all()
    )
    candidate_ids = [record.id for record, _primary_kp_id in candidate_rows]

    code_rows = (
        await session.execute(
            select(
                QuestionKnowledgePointRecord.question_id,
                KnowledgePointRecord.code,
            )
            .join(
                KnowledgePointRecord,
                KnowledgePointRecord.id
                == QuestionKnowledgePointRecord.knowledge_point_id,
            )
            .where(
                QuestionKnowledgePointRecord.question_id.in_(candidate_ids),
                KnowledgePointRecord.subject_id == subject.id,
            )
            .order_by(
                QuestionKnowledgePointRecord.question_id,
                KnowledgePointRecord.sort_order,
                KnowledgePointRecord.code,
                KnowledgePointRecord.id,
            )
        )
    ).all()
    codes_by_question: dict[UUID, list[str]] = defaultdict(list)
    for question_id, code in code_rows:
        codes_by_question[question_id].append(str(code))

    cutoff = now - timedelta(days=POOL_RECENT_DAYS)
    recent_answered_ids = set(
        await session.scalars(
            select(AnswerRecord.question_id)
            .where(
                AnswerRecord.user_id == user_id,
                AnswerRecord.created_at >= cutoff,
                AnswerRecord.question_id.in_(candidate_ids),
            )
            .distinct()
        )
    )

    mastery_rows = list(
        await session.scalars(
            select(MasteryRecord).where(
                MasteryRecord.user_id == user_id,
                MasteryRecord.knowledge_point_id.in_(ordered_point_ids),
            )
        )
    )
    masteries_by_kp: dict[UUID, dict[BloomLevel, float]] = {}
    for row in mastery_rows:
        try:
            level = BloomLevel(row.bloom_level)
        except ValueError:
            continue
        masteries_by_kp.setdefault(row.knowledge_point_id, {})[level] = float(
            row.value
        )

    recent_stat_rows = (
        await session.execute(
            select(
                QuestionKnowledgePointRecord.knowledge_point_id,
                func.count().label("sample_count"),
                func.count()
                .filter(AnswerRecord.is_correct.is_(True))
                .label("correct_count"),
            )
            .join(
                AnswerRecord,
                AnswerRecord.question_id
                == QuestionKnowledgePointRecord.question_id,
            )
            .where(
                AnswerRecord.user_id == user_id,
                AnswerRecord.created_at >= cutoff,
                QuestionKnowledgePointRecord.knowledge_point_id.in_(
                    ordered_point_ids
                ),
            )
            .group_by(QuestionKnowledgePointRecord.knowledge_point_id)
        )
    ).all()
    recent_by_kp: dict[UUID, tuple[int, int]] = {}
    for kp_id, sample_count, correct_count in recent_stat_rows:
        recent_by_kp[kp_id] = (int(correct_count), int(sample_count))

    current_kp_text = AnswerRecord.attribution["current_kp_id"].astext
    ranked_attributions = (
        select(
            current_kp_text.label("current_kp_id"),
            AnswerRecord.attribution.label("attribution"),
            func.row_number()
            .over(
                partition_by=current_kp_text,
                order_by=(
                    AnswerRecord.created_at.desc(),
                    ExerciseItemRecord.seq.desc(),
                    AnswerRecord.id.desc(),
                ),
            )
            .label("sample_rank"),
        )
        .join(
            ExerciseItemRecord,
            ExerciseItemRecord.id == AnswerRecord.exercise_item_id,
        )
        .where(
            AnswerRecord.user_id == user_id,
            AnswerRecord.attribution.is_not(None),
        )
        .subquery()
    )
    attribution_rows = (
        await session.execute(
            select(
                ranked_attributions.c.current_kp_id,
                ranked_attributions.c.attribution,
            ).where(
                ranked_attributions.c.sample_rank == 1,
                ranked_attributions.c.current_kp_id.in_(
                    [str(value) for value in ordered_point_ids]
                ),
            )
        )
    ).all()
    prerequisite_links: dict[UUID, UUID] = {}
    for raw_current, raw_attribution in attribution_rows:
        try:
            current_id = UUID(str(raw_current))
        except ValueError:
            continue
        if current_id not in point_by_id:
            continue
        if not isinstance(raw_attribution, dict):
            continue
        if (
            raw_attribution.get("conclusion")
            != AttributionConclusion.PREREQUISITE_WEAK.value
        ):
            continue
        raw_suspect = raw_attribution.get("suspect_kp_id")
        if not isinstance(raw_suspect, str):
            continue
        try:
            suspect_id = UUID(raw_suspect)
        except ValueError:
            continue
        if suspect_id not in point_by_id or suspect_id == current_id:
            continue
        prerequisite_links[current_id] = suspect_id

    relation_rows = (
        await session.execute(
            select(
                KnowledgeRelationRecord.prerequisite_id,
                KnowledgeRelationRecord.knowledge_point_id,
            )
            .where(
                KnowledgeRelationRecord.subject_id == subject.id,
                KnowledgeRelationRecord.prerequisite_id.in_(ordered_point_ids),
                KnowledgeRelationRecord.knowledge_point_id.in_(
                    ordered_point_ids
                ),
            )
            .order_by(
                KnowledgeRelationRecord.prerequisite_id,
                KnowledgeRelationRecord.knowledge_point_id,
            )
        )
    ).all()
    relations = tuple(
        (prerequisite_id, knowledge_point_id)
        for prerequisite_id, knowledge_point_id in relation_rows
    )

    point_states: list[PaperPointState] = []
    point_states_by_id: dict[UUID, PaperPointState] = {}
    for point, chapter in point_rows:
        recent_correct, recent_sample_count = recent_by_kp.get(
            point.id, (0, 0)
        )
        state = PaperPointState(
            kp_id=point.id,
            kp_code=point.code,
            kp_name=point.name,
            subject_id=subject.id,
            subject_code=subject.code,
            subject_name=subject.name,
            subject_order=subject.sort_order,
            chapter_id=chapter.id,
            chapter_code=chapter.code,
            chapter_name=chapter.name,
            chapter_order=chapter.sort_order,
            kp_order=point.sort_order,
            bloom_levels=_canonical_levels(point.bloom_levels),
            masteries=masteries_by_kp.get(point.id, {}),
            recent_correct=recent_correct,
            recent_sample_count=recent_sample_count,
        )
        point_states.append(state)
        point_states_by_id[point.id] = state

    candidate_states: list[PaperCandidate] = []
    question_meta: dict[UUID, QuestionSnapshotMeta] = {}
    for record, primary_kp_id in candidate_rows:
        primary_point = point_by_id[primary_kp_id]
        primary_state = point_states_by_id[primary_kp_id]
        source = (
            CandidateSource.SHARED
            if record.status == "active" and record.visibility == "public"
            else CandidateSource.PERSONAL
        )
        embedding = (
            None
            if record.embedding is None
            else tuple(float(value) for value in record.embedding)
        )
        quality_score = (
            None
            if record.quality_score is None
            else float(record.quality_score)
        )
        candidate_states.append(
            PaperCandidate(
                question_id=record.id,
                primary_kp_id=primary_kp_id,
                difficulty=Difficulty(record.difficulty),
                bloom_level=BloomLevel(record.bloom_level),
                normalized_stem_hash=record.normalized_stem_hash,
                embedding=embedding,
                quality_score=quality_score,
                created_at=record.created_at,
                source=source,
                recently_answered=record.id in recent_answered_ids,
            )
        )
        loaded_codes = codes_by_question.get(record.id, [])
        primary_code = primary_state.kp_code
        ordered_codes = (
            primary_code,
            *(code for code in loaded_codes if code != primary_code),
        )
        payload = record.payload if isinstance(record.payload, dict) else {}
        raw_disclaimer = payload.get("disclaimer")
        disclaimer = (
            raw_disclaimer
            if isinstance(raw_disclaimer, str) and raw_disclaimer.strip()
            else DEFAULT_DISCLAIMER
        )
        question_meta[record.id] = QuestionSnapshotMeta(
            question_id=record.id,
            type=QuestionType(record.type),
            stem=record.stem,
            options=tuple(
                ChoiceOption.model_validate(option)
                for option in record.options
            ),
            answer=dict(record.answer),
            analysis=record.analysis,
            error_cause_hint=record.error_cause_hint,
            difficulty=Difficulty(record.difficulty),
            bloom_level=BloomLevel(record.bloom_level),
            self_assessed_difficulty=Difficulty(
                record.self_assessed_difficulty
            ),
            knowledge_point_codes=ordered_codes,
            primary_knowledge_point_id=primary_point.id,
            primary_knowledge_point_code=primary_point.code,
            primary_knowledge_point_name=primary_point.name,
            subject_code=subject.code,
            quality_score=quality_score,
            quality_detail=(
                None
                if record.quality_detail is None
                else dict(record.quality_detail)
            ),
            source_model=record.source_model,
            disclaimer=disclaimer,
            source=source,
        )

    return _LoadedPaperData(
        subject=PaperSubjectView(
            id=subject.id,
            code=subject.code,
            name=subject.name,
        ),
        scope=PaperScopeView(
            chapter_ids=echo_chapter_ids,
            knowledge_point_ids=echo_kp_ids,
            knowledge_point_count=len(scope_point_ids),
        ),
        scope_point_ids=scope_point_ids,
        points=tuple(point_states),
        point_states_by_id=point_states_by_id,
        candidates=tuple(candidate_states),
        question_meta=question_meta,
        prerequisite_links=prerequisite_links,
        relations=relations,
    )


def _canonical_levels(values: Sequence[str]) -> tuple[BloomLevel, ...]:
    allowed: set[BloomLevel] = set()
    for value in values:
        try:
            allowed.add(BloomLevel(str(value)))
        except ValueError:
            continue
    return tuple(level for level in BloomLevel if level in allowed)


def _preview_item(
    item: PaperItem,
    question_meta: Mapping[UUID, QuestionSnapshotMeta],
) -> PaperPreviewItemView:
    return _preview_item_view(
        seq=item.seq,
        question_id=item.question_id,
        question_meta=question_meta,
    )


def _preview_item_view(
    *,
    seq: int,
    question_id: UUID,
    question_meta: Mapping[UUID, QuestionSnapshotMeta],
) -> PaperPreviewItemView:
    meta = question_meta[question_id]
    return PaperPreviewItemView(
        question_id=question_id,
        seq=seq,
        type=meta.type,
        stem=meta.stem,
        options=meta.options,
        difficulty=meta.difficulty,
        bloom_level=meta.bloom_level,
        knowledge_point_id=meta.primary_knowledge_point_id,
        knowledge_point_code=meta.primary_knowledge_point_code,
        knowledge_point_name=meta.primary_knowledge_point_name,
        source=meta.source,
    )


def _required_snapshot_target_count(raw: object) -> int:
    if not isinstance(raw, Mapping):
        raise SupplementUnavailable("当前练习缺少组卷目标，无法一键补题")
    constraints = raw.get("constraints")
    if not isinstance(constraints, Mapping):
        raise SupplementUnavailable("当前练习缺少组卷目标，无法一键补题")
    target = constraints.get("total_count")
    if (
        isinstance(target, bool)
        or not isinstance(target, int)
        or not TOTAL_COUNT_MIN <= target <= TOTAL_COUNT_MAX
    ):
        raise SupplementUnavailable("当前练习缺少有效目标题量，无法一键补题")
    return target


def _snapshot_supplement_inputs(
    raw: object,
) -> tuple[
    tuple[SupplementPointGap, ...],
    bool,
    dict[Difficulty, int] | None,
    dict[Difficulty, int] | None,
]:
    if not isinstance(raw, Mapping):
        raise SupplementUnavailable("当前练习缺少组卷报告，无法一键补题")
    report = raw.get("report")
    if not isinstance(report, Mapping):
        raise SupplementUnavailable("当前练习缺少组卷报告，无法一键补题")
    allocations = report.get("kp_allocations")
    if not isinstance(allocations, list) or not allocations:
        raise SupplementUnavailable("当前练习缺少考点配额信息，无法一键补题")
    gaps: list[SupplementPointGap] = []
    for entry in allocations:
        if not isinstance(entry, Mapping):
            continue
        try:
            kp_id = UUID(str(entry.get("knowledge_point_id")))
        except (ValueError, TypeError):
            continue
        raw_gap = entry.get("gap", 0)
        gap = (
            0
            if isinstance(raw_gap, bool) or not isinstance(raw_gap, int)
            else max(0, raw_gap)
        )
        gaps.append(
            SupplementPointGap(
                kp_id=kp_id,
                kp_code=str(entry.get("kp_code", "")),
                kp_name=str(entry.get("kp_name", "")),
                gap=gap,
            )
        )
    if not gaps:
        raise SupplementUnavailable("当前练习缺少考点配额信息，无法一键补题")
    difficulty = report.get("difficulty")
    enforced = False
    target_difficulty: dict[Difficulty, int] | None = None
    actual_difficulty: dict[Difficulty, int] | None = None
    if isinstance(difficulty, Mapping):
        raw_enforced = difficulty.get("enforced")
        enforced = raw_enforced is True
        target_difficulty = _difficulty_map_or_none(difficulty.get("target"))
        actual_difficulty = _difficulty_map_or_none(difficulty.get("actual"))
    return (
        tuple(gaps),
        enforced,
        target_difficulty,
        actual_difficulty,
    )


def _difficulty_map_or_none(raw: object) -> dict[Difficulty, int] | None:
    if not isinstance(raw, Mapping):
        return None
    result: dict[Difficulty, int] = {}
    for difficulty in _DIFFICULTY_ORDER:
        value = raw.get(difficulty.value)
        if isinstance(value, bool) or not isinstance(value, int):
            return None
        result[difficulty] = value
    return result


def _supplement_created_to_snapshot(
    view: WorkbookSupplementCreatedView,
) -> dict[str, object]:
    return {
        "task_id": str(view.task_id),
        "exercise_id": str(view.exercise_id),
        "requested_count": view.requested_count,
        "status": view.status.value,
        "queued": view.queued,
        "queue_position": view.queue_position,
        "knowledge_points": [
            {
                "knowledge_point_id": str(item.knowledge_point_id),
                "kp_code": item.kp_code,
                "kp_name": item.kp_name,
                "count": item.count,
            }
            for item in view.knowledge_points
        ],
        "difficulty": view.difficulty.value,
        "question_counts": dict(view.question_counts),
    }


def _supplement_from_snapshot(raw: object) -> WorkbookSupplementCreatedView:
    data = _require_mapping(raw, "补题响应")
    points_raw = _require_list(data.get("knowledge_points"), "knowledge_points")
    counts_raw = _require_mapping(data.get("question_counts"), "question_counts")
    counts: dict[str, int] = {}
    for key, value in counts_raw.items():
        counts[str(key)] = _require_int(value, "question_counts")
    raw_position = data.get("queue_position")
    position = (
        None
        if raw_position is None
        else _require_int(raw_position, "queue_position")
    )
    return WorkbookSupplementCreatedView(
        task_id=_require_uuid(data.get("task_id"), "task_id"),
        exercise_id=_require_uuid(data.get("exercise_id"), "exercise_id"),
        requested_count=_require_int(
            data.get("requested_count"), "requested_count"
        ),
        status=TaskStatus(_require_str(data.get("status"), "status")),
        queued=_require_bool(data.get("queued"), "queued"),
        queue_position=position,
        knowledge_points=tuple(
            _supplement_point_from_snapshot(item) for item in points_raw
        ),
        difficulty=Difficulty(
            _require_str(data.get("difficulty"), "difficulty")
        ),
        question_counts=counts,
    )


def _supplement_point_from_snapshot(raw: object) -> SupplementPointCountView:
    data = _require_mapping(raw, "补题考点")
    return SupplementPointCountView(
        knowledge_point_id=_require_uuid(
            data.get("knowledge_point_id"), "knowledge_point_id"
        ),
        kp_code=_require_str(data.get("kp_code"), "kp_code"),
        kp_name=_require_str(data.get("kp_name"), "kp_name"),
        count=_require_int(data.get("count"), "count"),
    )


def _difficulty_counts(
    values: Mapping[Difficulty, int] | None,
) -> dict[str, int] | None:
    if values is None:
        return None
    return {difficulty.value: int(values[difficulty]) for difficulty in _DIFFICULTY_ORDER}


def _report_to_snapshot(report: PaperReport) -> dict[str, object]:
    return {
        "strategy": report.strategy.value,
        "target_count": report.target_count,
        "actual_count": report.actual_count,
        "shortfall": report.shortfall,
        "offline_mode": report.offline_mode,
        "kp_allocations": [
            {
                "knowledge_point_id": str(item.kp_id),
                "kp_code": item.kp_code,
                "kp_name": item.kp_name,
                "in_scope": item.in_scope,
                "quota": item.quota,
                "actual": item.actual,
                "gap": item.gap,
                "weight": item.weight,
                "prerequisite_boosted": item.prerequisite_boosted,
            }
            for item in report.kp_allocations
        ],
        "uncovered_kps": [
            {
                "knowledge_point_id": str(item.kp_id),
                "kp_code": item.kp_code,
                "kp_name": item.kp_name,
            }
            for item in report.uncovered_kps
        ],
        "difficulty": {
            "enforced": report.difficulty.enforced,
            "target": _difficulty_counts(report.difficulty.target),
            "actual": _difficulty_counts(report.difficulty.actual),
            "satisfied": report.difficulty.satisfied,
        },
        "bloom_substitutions": [
            {
                "knowledge_point_id": str(item.kp_id),
                "kp_code": item.kp_code,
                "kp_name": item.kp_name,
                "target_level": item.target_level.value,
                "fallback_count": item.fallback_count,
            }
            for item in report.bloom_substitutions
        ],
        "dedup_skipped": report.dedup_skipped,
        "pool": {
            "available": report.pool.available,
            "shared": report.pool.shared,
            "personal": report.pool.personal,
            "excluded_recent": report.pool.excluded_recent,
        },
        "warnings": list(report.warnings),
    }


def _created_to_snapshot(view: WorkbookCreatedView) -> dict[str, object]:
    return {
        "exercise_id": str(view.exercise_id),
        "source": view.source,
        "total_count": view.total_count,
        "item_count": view.item_count,
        "offline_mode": view.offline_mode,
        "report": _report_to_snapshot(view.report),
    }


def _created_from_snapshot(raw: object) -> WorkbookCreatedView:
    data = _require_mapping(raw, "组卷响应")
    return WorkbookCreatedView(
        exercise_id=_require_uuid(data.get("exercise_id"), "exercise_id"),
        source=_require_str(data.get("source"), "source"),
        total_count=_require_int(data.get("total_count"), "total_count"),
        item_count=_require_int(data.get("item_count"), "item_count"),
        offline_mode=_require_bool(data.get("offline_mode"), "offline_mode"),
        report=_report_from_snapshot(data.get("report")),
    )


def _report_from_snapshot(raw: object) -> PaperReport:
    data = _require_mapping(raw, "报告")
    difficulty_raw = _require_mapping(data.get("difficulty"), "难度报告")
    target_raw = difficulty_raw.get("target")
    target = (
        None
        if target_raw is None
        else _difficulty_from_snapshot(target_raw, "难度目标")
    )
    actual = _difficulty_from_snapshot(difficulty_raw.get("actual"), "难度实际")
    satisfied_raw = difficulty_raw.get("satisfied")
    satisfied = (
        None
        if satisfied_raw is None
        else _require_bool(satisfied_raw, "satisfied")
    )
    pool_raw = _require_mapping(data.get("pool"), "候选池统计")
    allocations_raw = _require_list(data.get("kp_allocations"), "考点配额")
    uncovered_raw = _require_list(data.get("uncovered_kps"), "未覆盖考点")
    substitutions_raw = _require_list(data.get("bloom_substitutions"), "层次替代")
    warnings_raw = _require_list(data.get("warnings"), "警告")
    return PaperReport(
        strategy=PaperStrategy(_require_str(data.get("strategy"), "strategy")),
        target_count=_require_int(data.get("target_count"), "target_count"),
        actual_count=_require_int(data.get("actual_count"), "actual_count"),
        shortfall=_require_int(data.get("shortfall"), "shortfall"),
        offline_mode=_require_bool(data.get("offline_mode"), "offline_mode"),
        kp_allocations=tuple(
            _allocation_from_snapshot(item) for item in allocations_raw
        ),
        uncovered_kps=tuple(
            _uncovered_from_snapshot(item) for item in uncovered_raw
        ),
        difficulty=DifficultyReport(
            enforced=_require_bool(difficulty_raw.get("enforced"), "enforced"),
            target=target,
            actual=actual,
            satisfied=satisfied,
        ),
        bloom_substitutions=tuple(
            _substitution_from_snapshot(item) for item in substitutions_raw
        ),
        dedup_skipped=_require_int(
            data.get("dedup_skipped"), "dedup_skipped"
        ),
        pool=PoolStats(
            available=_require_int(pool_raw.get("available"), "available"),
            shared=_require_int(pool_raw.get("shared"), "shared"),
            personal=_require_int(pool_raw.get("personal"), "personal"),
            excluded_recent=_require_int(
                pool_raw.get("excluded_recent"), "excluded_recent"
            ),
        ),
        warnings=tuple(
            _require_str(item, "warning") for item in warnings_raw
        ),
    )


def _difficulty_from_snapshot(
    raw: object,
    label: str,
) -> dict[Difficulty, int]:
    data = _require_mapping(raw, label)
    result: dict[Difficulty, int] = {}
    for difficulty in _DIFFICULTY_ORDER:
        result[difficulty] = _require_int(data.get(difficulty.value), label)
    return result


def _allocation_from_snapshot(raw: object) -> KpAllocation:
    data = _require_mapping(raw, "考点配额")
    return KpAllocation(
        kp_id=_require_uuid(data.get("knowledge_point_id"), "knowledge_point_id"),
        kp_code=_require_str(data.get("kp_code"), "kp_code"),
        kp_name=_require_str(data.get("kp_name"), "kp_name"),
        in_scope=_require_bool(data.get("in_scope"), "in_scope"),
        quota=_require_int(data.get("quota"), "quota"),
        actual=_require_int(data.get("actual"), "actual"),
        gap=_require_int(data.get("gap"), "gap"),
        weight=_require_float(data.get("weight"), "weight"),
        prerequisite_boosted=_require_bool(
            data.get("prerequisite_boosted"), "prerequisite_boosted"
        ),
    )


def _uncovered_from_snapshot(raw: object) -> UncoveredPoint:
    data = _require_mapping(raw, "未覆盖考点")
    return UncoveredPoint(
        kp_id=_require_uuid(data.get("knowledge_point_id"), "knowledge_point_id"),
        kp_code=_require_str(data.get("kp_code"), "kp_code"),
        kp_name=_require_str(data.get("kp_name"), "kp_name"),
    )


def _substitution_from_snapshot(raw: object) -> BloomSubstitution:
    data = _require_mapping(raw, "层次替代")
    return BloomSubstitution(
        kp_id=_require_uuid(data.get("knowledge_point_id"), "knowledge_point_id"),
        kp_code=_require_str(data.get("kp_code"), "kp_code"),
        kp_name=_require_str(data.get("kp_name"), "kp_name"),
        target_level=BloomLevel(
            _require_str(data.get("target_level"), "target_level")
        ),
        fallback_count=_require_int(
            data.get("fallback_count"), "fallback_count"
        ),
    )


def _require_mapping(value: object, label: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{label}快照格式无效")
    return value


def _require_list(value: object, label: str) -> Sequence[object]:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{label}快照格式无效")
    return value


def _require_str(value: object, label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label}快照格式无效")
    return value


def _require_int(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label}快照格式无效")
    return value


def _require_float(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label}快照格式无效")
    return float(value)


def _require_bool(value: object, label: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{label}快照格式无效")
    return value


def _require_uuid(value: object, label: str) -> UUID:
    raw = _require_str(value, label)
    try:
        return UUID(raw)
    except ValueError:
        raise ValueError(f"{label}快照格式无效") from None
