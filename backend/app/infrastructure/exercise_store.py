"""从练习不可变快照读取学生可见字段。"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import exists, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.attribution_service import (
    AttributionService,
    insufficient_attribution,
)
from app.application.exercise_ports import (
    ExerciseCheckResultView,
    ExerciseDetailView,
    ExerciseHistoryItemView,
    ExerciseHistoryPage,
    ExerciseInvalidAnswer,
    ExerciseItemView,
    ExerciseNotFound,
    ExerciseNotSubmitted,
    ExerciseResultItemView,
    ExerciseResultView,
    ExerciseStateInvalid,
    ExerciseSubjectView,
    MasteryChangeView,
    PracticeCheckCommand,
    PracticeCheckResultView,
    PracticeCheckUnsupported,
    ReferenceGradeView,
    ReferencePointResultView,
    SaveDraftCommand,
    SubmitExerciseCommand,
    SubmittedAnswerView,
    WorkbookInfoView,
    WorkbookSupplementView,
)
from app.core.beijing_time import BEIJING, beijing_today
from app.domain.exercise_mode import ExerciseMode
from app.domain.grading import GradingPolicy, SubmittedAnswer, grade_question
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.preset import attempt_correct_rate
from app.domain.questions import (
    REFERENCE_QUESTION_TYPES,
    ChoiceOption,
    QuestionType,
)
from app.domain.reference_grade import AI_NOTICE, MAX_SCORE, PASS_SCORE
from app.domain.user_settings import UserPreferences
from app.infrastructure.attempt_models import (
    AnswerDraftRecord,
    AnswerRecord,
    ReferenceGradeRecord,
)
from app.infrastructure.attribution_store import SqlAlchemyAttributionStore
from app.infrastructure.generation_models import (
    GenerationTaskRecord,
    IdempotencyRecord,
)
from app.infrastructure.knowledge_models import KnowledgePointRecord, SubjectRecord
from app.infrastructure.mastery_models import MasteryHistoryRecord
from app.infrastructure.mastery_store import SqlAlchemyMasteryStore
from app.infrastructure.preset_models import PresetPaperAttemptRecord
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.scored_answers import scored_answer_filter
from app.infrastructure.user_settings_store import load_user_preferences
from app.infrastructure.wrong_review_store import WrongReviewStore


class SqlAlchemyExerciseStore:
    def __init__(
        self,
        session: AsyncSession,
        *,
        reference_mastery_default: bool = True,
        mastery_short_answer_weight: float = 0.5,
    ) -> None:
        self._session = session
        self._default_preferences = UserPreferences(
            reference_mastery_enabled=reference_mastery_default
        )
        self._mastery_short_answer_weight = mastery_short_answer_weight

    async def get_for_user(
        self,
        exercise_id: UUID,
        user_id: UUID,
    ) -> ExerciseDetailView:
        exercise = await self._session.scalar(
            select(ExerciseRecord).where(
                ExerciseRecord.id == exercise_id,
                ExerciseRecord.user_id == user_id,
            )
        )
        if exercise is None:
            raise ExerciseNotFound
        subject = await self._session.get(SubjectRecord, exercise.subject_id)
        if subject is None:
            raise ExerciseNotFound
        records = list(
            await self._session.scalars(
                select(ExerciseItemRecord)
                .where(ExerciseItemRecord.exercise_id == exercise.id)
                .order_by(ExerciseItemRecord.seq)
            )
        )
        drafts = {
            draft.exercise_item_id: draft
            for draft in await self._session.scalars(
                select(AnswerDraftRecord).where(
                    AnswerDraftRecord.exercise_id == exercise.id,
                    AnswerDraftRecord.user_id == user_id,
                )
            )
        }
        workbook: WorkbookInfoView | None = None
        if exercise.source == "workbook":
            workbook = await self._workbook_info(
                exercise,
                item_count=len(records),
                user_id=user_id,
            )
        graded: dict[UUID, AnswerRecord] = {}
        if exercise.status == "ongoing" and records:
            candidates = {
                row.exercise_item_id: row
                for row in await self._session.scalars(
                    select(AnswerRecord).where(
                        AnswerRecord.exercise_item_id.in_([record.id for record in records])
                    )
                )
            }
            for record in records:
                if QuestionType(str(record.snapshot["type"])) in REFERENCE_QUESTION_TYPES:
                    continue
                row = candidates.get(record.id)
                if row is not None:
                    graded[record.id] = row
        return ExerciseDetailView(
            id=exercise.id,
            subject=ExerciseSubjectView(
                id=subject.id,
                code=subject.code,
                name=subject.name,
            ),
            source=exercise.source,
            status=exercise.status,
            total_count=exercise.total_count,
            started_at=exercise.started_at,
            submitted_at=exercise.submitted_at,
            item_count=len(records),
            items=tuple(
                _map_item(record, drafts.get(record.id), graded.get(record.id))
                for record in records
            ),
            workbook=workbook,
            mode=ExerciseMode(exercise.mode),
        )

    async def _workbook_info(
        self,
        exercise: ExerciseRecord,
        *,
        item_count: int,
        user_id: UUID,
    ) -> WorkbookInfoView:
        snapshot = exercise.params_snapshot if isinstance(exercise.params_snapshot, dict) else {}
        target_count = _workbook_target_count(snapshot, fallback=item_count)
        shortfall = max(0, target_count - item_count)
        active_task = await self._active_supplement_task(exercise.id, user_id)
        active_view = (
            None
            if active_task is None
            else WorkbookSupplementView(
                task_id=active_task.id,
                status=active_task.status,
                requested=_int_value(
                    active_task.progress.get("target"),
                    _int_value(active_task.progress.get("succeeded"), 0),
                ),
                succeeded=_int_value(active_task.progress.get("succeeded"), 0),
                failed=_int_value(active_task.progress.get("failed"), 0),
                error_code=active_task.error_code,
                error_message=active_task.error_message,
            )
        )
        last_view = _last_supplement_view(snapshot.get("supplements"))
        return WorkbookInfoView(
            target_count=target_count,
            shortfall=shortfall,
            active_supplement=active_view,
            last_supplement=last_view,
        )

    async def _active_supplement_task(
        self,
        exercise_id: UUID,
        user_id: UUID,
    ) -> GenerationTaskRecord | None:
        return await self._session.scalar(
            select(GenerationTaskRecord)
            .where(
                GenerationTaskRecord.user_id == user_id,
                GenerationTaskRecord.task_type == "generate",
                GenerationTaskRecord.status.in_(("pending", "running")),
                GenerationTaskRecord.params["supplement_exercise_id"].astext == str(exercise_id),
            )
            .order_by(GenerationTaskRecord.created_at.desc())
            .limit(1)
        )

    async def save_draft(self, command: SaveDraftCommand) -> datetime:
        async with self._session.begin():
            exercise = await self._owned_locked(command.exercise_id, command.user_id)
            if exercise.status != "ongoing":
                raise ExerciseStateInvalid("当前练习不能保存草稿")
            item = await self._session.scalar(
                select(ExerciseItemRecord).where(
                    ExerciseItemRecord.id == command.item_id,
                    ExerciseItemRecord.exercise_id == exercise.id,
                )
            )
            if item is None:
                raise ExerciseInvalidAnswer("练习条目不属于当前练习")
            now = datetime.now(UTC)
            draft = await self._session.get(AnswerDraftRecord, item.id)
            stored_answer = {} if command.answer.is_empty() else command.answer.as_dict()
            if draft is None:
                draft = AnswerDraftRecord(
                    exercise_item_id=item.id,
                    exercise_id=exercise.id,
                    user_id=command.user_id,
                    answer=stored_answer,
                    marked_for_review=command.marked_for_review,
                    duration_ms=command.duration_ms,
                    updated_at=now,
                )
                self._session.add(draft)
            else:
                draft.answer = stored_answer
                draft.marked_for_review = command.marked_for_review
                draft.duration_ms = command.duration_ms
                draft.updated_at = now
            return now

    async def list_history(
        self,
        *,
        user_id: UUID,
        status: str | None,
        page: int,
        size: int,
        day: date | None = None,
    ) -> ExerciseHistoryPage:
        conditions = [ExerciseRecord.user_id == user_id]
        if status:
            conditions.append(ExerciseRecord.status == status)
        if day is not None:
            day_start = datetime.combine(day, time.min, tzinfo=BEIJING)
            day_end = day_start + timedelta(days=1)
            conditions.append(
                exists(
                    select(AnswerRecord.id)
                    .select_from(AnswerRecord)
                    .join(
                        ExerciseItemRecord,
                        ExerciseItemRecord.id == AnswerRecord.exercise_item_id,
                    )
                    .join(
                        QuestionRecord,
                        QuestionRecord.id == AnswerRecord.question_id,
                    )
                    .outerjoin(
                        ReferenceGradeRecord,
                        ReferenceGradeRecord.answer_record_id == AnswerRecord.id,
                    )
                    .where(
                        AnswerRecord.user_id == user_id,
                        AnswerRecord.created_at >= day_start,
                        AnswerRecord.created_at < day_end,
                        ExerciseItemRecord.exercise_id == ExerciseRecord.id,
                        scored_answer_filter(),
                    )
                )
            )
        total = int(
            await self._session.scalar(
                select(func.count()).select_from(ExerciseRecord).where(*conditions)
            )
            or 0
        )
        exercises = list(
            await self._session.scalars(
                select(ExerciseRecord)
                .where(*conditions)
                .order_by(ExerciseRecord.started_at.desc(), ExerciseRecord.id.desc())
                .offset((page - 1) * size)
                .limit(size)
            )
        )
        subjects = {
            subject.id: subject
            for subject in await self._session.scalars(
                select(SubjectRecord).where(
                    SubjectRecord.id.in_([item.subject_id for item in exercises])
                )
            )
        }
        exercise_ids = [item.id for item in exercises]
        items_by_exercise: dict[UUID, list[UUID]] = {key: [] for key in exercise_ids}
        if exercise_ids:
            for exercise_id, item_id in (
                await self._session.execute(
                    select(
                        ExerciseItemRecord.exercise_id,
                        ExerciseItemRecord.id,
                    ).where(ExerciseItemRecord.exercise_id.in_(exercise_ids))
                )
            ).all():
                items_by_exercise[exercise_id].append(item_id)
        all_item_ids = [item for values in items_by_exercise.values() for item in values]
        recorded = (
            set(
                await self._session.scalars(
                    select(AnswerRecord.exercise_item_id).where(
                        AnswerRecord.exercise_item_id.in_(all_item_ids)
                    )
                )
            )
            if all_item_ids
            else set()
        )
        drafts = (
            list(
                await self._session.scalars(
                    select(AnswerDraftRecord).where(AnswerDraftRecord.exercise_id.in_(exercise_ids))
                )
            )
            if exercise_ids
            else []
        )
        draft_counts: dict[UUID, int] = {key: 0 for key in exercise_ids}
        for draft in drafts:
            if not _answer_from_dict(draft.answer).is_empty():
                draft_counts[draft.exercise_id] = draft_counts.get(draft.exercise_id, 0) + 1
        result: list[ExerciseHistoryItemView] = []
        for exercise in exercises:
            item_ids = items_by_exercise.get(exercise.id, [])
            answered = sum(1 for item_id in item_ids if item_id in recorded)
            if exercise.status != "submitted":
                answered = max(answered, draft_counts.get(exercise.id, 0))
            subject = subjects.get(exercise.subject_id)
            if subject is None:
                raise ExerciseNotFound
            result.append(
                ExerciseHistoryItemView(
                    id=exercise.id,
                    subject=ExerciseSubjectView(subject.id, subject.code, subject.name),
                    source=exercise.source,
                    status=exercise.status,
                    item_count=len(item_ids),
                    answered_count=answered,
                    correct_count=exercise.correct_count,
                    started_at=exercise.started_at,
                    submitted_at=exercise.submitted_at,
                )
            )
        return ExerciseHistoryPage(tuple(result), total, page, size)

    async def submit(self, command: SubmitExerciseCommand) -> ExerciseResultView:
        async with self._session.begin():
            exercise = await self._owned_locked(command.exercise_id, command.user_id)
            lock_key = int.from_bytes(
                hashlib.sha256(f"{command.user_id}:{command.idempotency_key}".encode()).digest()[
                    :8
                ],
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
                    IdempotencyRecord.user_id == command.user_id,
                    IdempotencyRecord.operation == "exercise.submit",
                    IdempotencyRecord.idempotency_key == command.idempotency_key,
                )
                .with_for_update()
            )
            if idempotency is not None:
                from app.application.generation_ports import IdempotencyKeyConflict

                if (
                    idempotency.resource_id != command.exercise_id
                    or idempotency.request_hash != command.request_hash
                ):
                    raise IdempotencyKeyConflict
            if exercise.status == "submitted":
                return await self._result_in_tx(exercise)
            if exercise.status != "ongoing":
                raise ExerciseStateInvalid("当前练习状态不能提交")
            if await self._active_supplement_task(exercise.id, command.user_id) is not None:
                raise ExerciseStateInvalid("补题任务进行中，请等待补题完成或取消补题后再提交")
            items = list(
                await self._session.scalars(
                    select(ExerciseItemRecord)
                    .where(ExerciseItemRecord.exercise_id == exercise.id)
                    .order_by(ExerciseItemRecord.seq)
                )
            )
            if not items:
                raise ExerciseStateInvalid("练习没有可提交题目")
            item_ids = {item.id for item in items}
            submitted = {value.item_id: value for value in command.answers}
            if len(submitted) != len(command.answers) or not set(submitted) <= item_ids:
                raise ExerciseInvalidAnswer("提交答案包含重复或不属于本练习的条目")
            drafts = {
                row.exercise_item_id: row
                for row in await self._session.scalars(
                    select(AnswerDraftRecord).where(
                        AnswerDraftRecord.exercise_id == exercise.id,
                        AnswerDraftRecord.user_id == command.user_id,
                    )
                )
            }
            now = datetime.now(UTC)
            correct = 0
            existing_records = {
                row.exercise_item_id: row
                for row in await self._session.scalars(
                    select(AnswerRecord).where(
                        AnswerRecord.exercise_item_id.in_([item.id for item in items])
                    )
                )
            }
            reference_preferences = await load_user_preferences(
                self._session,
                command.user_id,
                defaults=self._default_preferences,
            )
            mastery_store = SqlAlchemyMasteryStore(self._session)
            attribution_service = AttributionService(
                store=SqlAlchemyAttributionStore(self._session)
            )
            wrong_review_store = WrongReviewStore(self._session)
            for item in items:
                existing = existing_records.get(item.id)
                if existing is not None:
                    # 练习模式下已单题判定的条目直接结算，不重复判分与计分。
                    correct += int(existing.is_correct)
                    continue
                command_item = submitted.get(item.id)
                draft = drafts.get(item.id)
                answer = (
                    command_item.answer
                    if command_item is not None
                    else _answer_from_dict(draft.answer)
                    if draft is not None
                    else SubmittedAnswerView()
                )
                duration = (
                    command_item.duration_ms
                    if command_item is not None
                    else draft.duration_ms
                    if draft is not None
                    else None
                )
                snapshot = item.snapshot
                question_type = QuestionType(str(snapshot["type"]))
                item.answer = answer.as_dict()
                item.duration_ms = duration
                if question_type in REFERENCE_QUESTION_TYPES:
                    item.is_correct = False
                    answer_record = AnswerRecord(
                        id=uuid4(),
                        user_id=command.user_id,
                        question_id=item.question_id,
                        exercise_item_id=item.id,
                        answer=answer.as_dict(),
                        is_correct=False,
                        score=Decimal("0"),
                        error_cause=None,
                        difficulty=str(snapshot["difficulty"]),
                        bloom_level=str(snapshot["bloom_level"]),
                        attribution=None,
                        is_review=False,
                        duration_ms=duration,
                        created_at=now,
                    )
                    self._session.add(answer_record)
                    await self._session.flush()
                    if (answer.text or "").strip():
                        self._session.add(
                            ReferenceGradeRecord(
                                id=uuid4(),
                                answer_record_id=answer_record.id,
                                exercise_id=exercise.id,
                                user_id=command.user_id,
                                status="pending",
                                attempts=0,
                                points=[],
                                created_at=now,
                                updated_at=now,
                            )
                        )
                        continue
                    await wrong_review_store.record_wrong_answer(
                        answer_record,
                        item,
                        beijing_today(),
                    )
                    point_ids = list(
                        await self._session.scalars(
                            select(QuestionKnowledgePointRecord.knowledge_point_id)
                            .where(QuestionKnowledgePointRecord.question_id == item.question_id)
                            .order_by(QuestionKnowledgePointRecord.knowledge_point_id)
                        )
                    )
                    if not point_ids:
                        raise ExerciseInvalidAnswer("题目缺少关联知识点，无法更新掌握度")
                    if (
                        reference_preferences.reference_mastery_enabled
                        and self._mastery_short_answer_weight > 0
                    ):
                        for point_id in point_ids:
                            await mastery_store.apply_answer(
                                answer_record,
                                point_id,
                                question_type,
                                Difficulty(str(snapshot["difficulty"])),
                                weight=self._mastery_short_answer_weight,
                            )
                    primary_point_id = await self._session.scalar(
                        select(QuestionKnowledgePointRecord.knowledge_point_id).where(
                            QuestionKnowledgePointRecord.question_id == item.question_id,
                            QuestionKnowledgePointRecord.is_primary.is_(True),
                        )
                    )
                    if primary_point_id is None:
                        answer_record.attribution = insufficient_attribution(
                            current_kp_id=UUID(int=0),
                            bloom_level=answer_record.bloom_level,
                            computed_at=now,
                        )
                    else:
                        answer_record.attribution = await attribution_service.diagnose(
                            user_id=command.user_id,
                            current_kp_id=primary_point_id,
                            bloom_level=answer_record.bloom_level,
                        )
                    continue
                grade = grade_question(
                    question_type,
                    {"options": snapshot.get("options", [])},
                    _snapshot_answer(snapshot),
                    SubmittedAnswer(
                        keys=answer.keys,
                        judge_value=answer.judge_value,
                        blanks=answer.blanks,
                        text=answer.text,
                    ),
                    GradingPolicy(),
                )
                correct += int(grade.is_correct)
                item.is_correct = grade.is_correct
                answer_record = AnswerRecord(
                    id=uuid4(),
                    user_id=command.user_id,
                    question_id=item.question_id,
                    exercise_item_id=item.id,
                    answer=answer.as_dict(),
                    is_correct=grade.is_correct,
                    score=Decimal(str(grade.score)),
                    error_cause=None,
                    difficulty=str(snapshot["difficulty"]),
                    bloom_level=str(snapshot["bloom_level"]),
                    attribution=None,
                    is_review=False,
                    duration_ms=duration,
                    created_at=now,
                )
                self._session.add(answer_record)
                await self._session.flush()
                if not answer_record.is_correct:
                    await wrong_review_store.record_wrong_answer(
                        answer_record,
                        item,
                        beijing_today(),
                    )
                point_ids = list(
                    await self._session.scalars(
                        select(QuestionKnowledgePointRecord.knowledge_point_id)
                        .where(QuestionKnowledgePointRecord.question_id == item.question_id)
                        .order_by(QuestionKnowledgePointRecord.knowledge_point_id)
                    )
                )
                if not point_ids:
                    raise ExerciseInvalidAnswer("题目缺少关联知识点，无法更新掌握度")
                for point_id in point_ids:
                    await mastery_store.apply_answer(
                        answer_record,
                        point_id,
                        QuestionType(str(snapshot["type"])),
                        Difficulty(str(snapshot["difficulty"])),
                    )
                primary_point_id = await self._session.scalar(
                    select(QuestionKnowledgePointRecord.knowledge_point_id).where(
                        QuestionKnowledgePointRecord.question_id == item.question_id,
                        QuestionKnowledgePointRecord.is_primary.is_(True),
                    )
                )
                if primary_point_id is None:
                    answer_record.attribution = insufficient_attribution(
                        current_kp_id=UUID(int=0),
                        bloom_level=answer_record.bloom_level,
                        computed_at=now,
                    )
                else:
                    answer_record.attribution = await attribution_service.diagnose(
                        user_id=command.user_id,
                        current_kp_id=primary_point_id,
                        bloom_level=answer_record.bloom_level,
                    )
            exercise.status = "submitted"
            exercise.submitted_at = now
            exercise.correct_count = correct
            exercise.total_count = len(items)
            exercise.updated_at = now
            attempt = await self._session.scalar(
                select(PresetPaperAttemptRecord)
                .where(PresetPaperAttemptRecord.exercise_id == exercise.id)
                .with_for_update()
            )
            if attempt is not None:
                attempt.correct_count = correct
                attempt.correct_rate = attempt_correct_rate(correct, len(items))
                attempt.duration_ms = max(
                    0,
                    int((now - exercise.started_at).total_seconds() * 1000),
                )
                attempt.finished_at = now
            self._session.add(
                IdempotencyRecord(
                    id=uuid4(),
                    user_id=command.user_id,
                    operation="exercise.submit",
                    idempotency_key=command.idempotency_key,
                    request_hash=command.request_hash,
                    resource_type="exercise",
                    resource_id=exercise.id,
                    response_snapshot={"exercise_id": str(exercise.id)},
                    expires_at=now + timedelta(hours=24),
                )
            )
            await self._session.flush()
            return await self._result_in_tx(exercise)

    async def abandon(self, exercise_id: UUID, user_id: UUID) -> ExerciseDetailView:
        async with self._session.begin():
            exercise = await self._owned_locked(exercise_id, user_id)
            if exercise.status == "submitted":
                raise ExerciseStateInvalid("已提交练习不能放弃")
            if await self._active_supplement_task(exercise_id, user_id) is not None:
                raise ExerciseStateInvalid("补题任务进行中，请先取消补题后再放弃练习")
            judged = await self._session.scalar(
                select(AnswerRecord.id)
                .join(
                    ExerciseItemRecord,
                    ExerciseItemRecord.id == AnswerRecord.exercise_item_id,
                )
                .where(ExerciseItemRecord.exercise_id == exercise_id)
                .limit(1)
            )
            if judged is not None:
                raise ExerciseStateInvalid("已有单题判定记录，不能放弃练习")
            if exercise.status != "abandoned":
                exercise.status = "abandoned"
                exercise.correct_count = None
                exercise.submitted_at = None
                exercise.updated_at = datetime.now(UTC)
        return await self.get_for_user(exercise_id, user_id)

    async def set_mode(
        self,
        exercise_id: UUID,
        user_id: UUID,
        mode: ExerciseMode,
    ) -> ExerciseMode:
        async with self._session.begin():
            exercise = await self._owned_locked(exercise_id, user_id)
            if exercise.status != "ongoing":
                raise ExerciseStateInvalid("当前练习状态不能切换作答模式")
            exercise.mode = mode.value
            exercise.updated_at = datetime.now(UTC)
            return ExerciseMode(exercise.mode)

    async def check_item(self, command: PracticeCheckCommand) -> ExerciseCheckResultView:
        async with self._session.begin():
            exercise = await self._owned_locked(command.exercise_id, command.user_id)
            if exercise.status != "ongoing":
                raise ExerciseStateInvalid("当前练习状态不能进行单题判定")
            if ExerciseMode(exercise.mode) is not ExerciseMode.PRACTICE:
                raise ExerciseStateInvalid("考试模式不支持单题判定")
            if await self._active_supplement_task(exercise.id, command.user_id) is not None:
                raise ExerciseStateInvalid(
                    "补题任务进行中，请等待补题完成或取消补题后再提交"
                )
            item = await self._session.scalar(
                select(ExerciseItemRecord).where(
                    ExerciseItemRecord.id == command.item_id,
                    ExerciseItemRecord.exercise_id == exercise.id,
                )
            )
            if item is None:
                raise ExerciseInvalidAnswer("练习条目不属于当前练习")
            snapshot = item.snapshot
            question_type = QuestionType(str(snapshot["type"]))
            if question_type in REFERENCE_QUESTION_TYPES:
                raise PracticeCheckUnsupported()
            existing = await self._session.scalar(
                select(AnswerRecord).where(AnswerRecord.exercise_item_id == item.id)
            )
            if existing is not None:
                return _check_view(item, existing)
            if command.answer.is_empty():
                raise ExerciseInvalidAnswer("请先作答再提交本题")
            now = datetime.now(UTC)
            record = await self._apply_objective_answer(
                item=item,
                question_type=question_type,
                user_id=command.user_id,
                answer=command.answer,
                duration=command.duration_ms,
                now=now,
                mastery_store=SqlAlchemyMasteryStore(self._session),
                attribution_service=AttributionService(
                    store=SqlAlchemyAttributionStore(self._session)
                ),
                wrong_review_store=WrongReviewStore(self._session),
            )
            return _check_view(item, record)

    async def _apply_objective_answer(
        self,
        *,
        item: ExerciseItemRecord,
        question_type: QuestionType,
        user_id: UUID,
        answer: SubmittedAnswerView,
        duration: int | None,
        now: datetime,
        mastery_store: SqlAlchemyMasteryStore,
        attribution_service: AttributionService,
        wrong_review_store: WrongReviewStore,
    ) -> AnswerRecord:
        snapshot = item.snapshot
        grade = grade_question(
            question_type,
            {"options": snapshot.get("options", [])},
            _snapshot_answer(snapshot),
            SubmittedAnswer(
                keys=answer.keys,
                judge_value=answer.judge_value,
                blanks=answer.blanks,
                text=answer.text,
            ),
            GradingPolicy(),
        )
        item.answer = answer.as_dict()
        item.duration_ms = duration
        item.is_correct = grade.is_correct
        answer_record = AnswerRecord(
            id=uuid4(),
            user_id=user_id,
            question_id=item.question_id,
            exercise_item_id=item.id,
            answer=answer.as_dict(),
            is_correct=grade.is_correct,
            score=Decimal(str(grade.score)),
            error_cause=None,
            difficulty=str(snapshot["difficulty"]),
            bloom_level=str(snapshot["bloom_level"]),
            attribution=None,
            is_review=False,
            duration_ms=duration,
            created_at=now,
        )
        self._session.add(answer_record)
        await self._session.flush()
        if not answer_record.is_correct:
            await wrong_review_store.record_wrong_answer(
                answer_record,
                item,
                beijing_today(),
            )
        point_ids = list(
            await self._session.scalars(
                select(QuestionKnowledgePointRecord.knowledge_point_id)
                .where(QuestionKnowledgePointRecord.question_id == item.question_id)
                .order_by(QuestionKnowledgePointRecord.knowledge_point_id)
            )
        )
        if not point_ids:
            raise ExerciseInvalidAnswer("题目缺少关联知识点，无法更新掌握度")
        for point_id in point_ids:
            await mastery_store.apply_answer(
                answer_record,
                point_id,
                question_type,
                Difficulty(str(snapshot["difficulty"])),
            )
        primary_point_id = await self._session.scalar(
            select(QuestionKnowledgePointRecord.knowledge_point_id).where(
                QuestionKnowledgePointRecord.question_id == item.question_id,
                QuestionKnowledgePointRecord.is_primary.is_(True),
            )
        )
        if primary_point_id is None:
            answer_record.attribution = insufficient_attribution(
                current_kp_id=UUID(int=0),
                bloom_level=answer_record.bloom_level,
                computed_at=now,
            )
        else:
            answer_record.attribution = await attribution_service.diagnose(
                user_id=user_id,
                current_kp_id=primary_point_id,
                bloom_level=answer_record.bloom_level,
            )
        return answer_record

    async def result(self, exercise_id: UUID, user_id: UUID) -> ExerciseResultView:
        exercise = await self._session.scalar(
            select(ExerciseRecord).where(
                ExerciseRecord.id == exercise_id,
                ExerciseRecord.user_id == user_id,
            )
        )
        if exercise is None:
            raise ExerciseNotFound
        if exercise.status != "submitted":
            raise ExerciseNotSubmitted
        return await self._result_in_tx(exercise)

    async def _owned_locked(self, exercise_id: UUID, user_id: UUID) -> ExerciseRecord:
        exercise = await self._session.scalar(
            select(ExerciseRecord)
            .where(
                ExerciseRecord.id == exercise_id,
                ExerciseRecord.user_id == user_id,
            )
            .with_for_update()
        )
        if exercise is None:
            raise ExerciseNotFound
        return exercise

    async def _result_in_tx(self, exercise: ExerciseRecord) -> ExerciseResultView:
        subject = await self._session.get(SubjectRecord, exercise.subject_id)
        if subject is None:
            raise ExerciseNotFound
        items = list(
            await self._session.scalars(
                select(ExerciseItemRecord)
                .where(ExerciseItemRecord.exercise_id == exercise.id)
                .order_by(ExerciseItemRecord.seq)
            )
        )
        records = {
            row.exercise_item_id: row
            for row in await self._session.scalars(
                select(AnswerRecord).where(
                    AnswerRecord.exercise_item_id.in_([item.id for item in items])
                )
            )
        }
        grades = {
            row.answer_record_id: row
            for row in await self._session.scalars(
                select(ReferenceGradeRecord).where(ReferenceGradeRecord.exercise_id == exercise.id)
            )
        }
        result_items: list[ExerciseResultItemView] = []
        for item in items:
            record = records.get(item.id)
            if record is None:
                raise ExerciseNotSubmitted
            snapshot = item.snapshot
            question_type = QuestionType(str(snapshot["type"]))
            reference_grade = (
                _reference_grade_view(record, grades.get(record.id))
                if question_type in REFERENCE_QUESTION_TYPES
                else None
            )
            result_items.append(
                ExerciseResultItemView(
                    item_id=item.id,
                    question_id=item.question_id,
                    seq=item.seq,
                    type=question_type,
                    stem=str(snapshot["stem"]),
                    options=tuple(
                        ChoiceOption.model_validate(value)
                        for value in _list_value(snapshot.get("options"))
                    ),
                    submitted_answer=_answer_from_dict(record.answer),
                    is_correct=record.is_correct,
                    score=float(record.score),
                    correct_answer=dict(_snapshot_answer(snapshot)),
                    analysis=str(snapshot.get("analysis", "")),
                    error_cause_hint=str(snapshot.get("error_cause_hint", "")),
                    duration_ms=record.duration_ms,
                    attribution=record.attribution,
                    reference_grade=reference_grade,
                )
            )
        assert exercise.submitted_at is not None
        reference_pending = sum(
            1 for grade in grades.values() if grade.status in {"pending", "running"}
        )
        reference_failed = sum(1 for grade in grades.values() if grade.status == "failed")
        return ExerciseResultView(
            exercise_id=exercise.id,
            subject=ExerciseSubjectView(subject.id, subject.code, subject.name),
            correct_count=exercise.correct_count or 0,
            total=len(items),
            started_at=exercise.started_at,
            submitted_at=exercise.submitted_at,
            items=tuple(result_items),
            mastery_changes=await self._mastery_changes(tuple(records.values())),
            reference_pending=reference_pending,
            reference_failed=reference_failed,
        )

    async def retry_reference_grades(
        self, exercise_id: UUID, user_id: UUID
    ) -> tuple[int, int, int]:
        async with self._session.begin():
            exercise = await self._owned_locked(exercise_id, user_id)
            if exercise.status != "submitted":
                raise ExerciseNotSubmitted
            rows = list(
                await self._session.scalars(
                    select(ReferenceGradeRecord)
                    .where(
                        ReferenceGradeRecord.exercise_id == exercise.id,
                        ReferenceGradeRecord.status == "failed",
                    )
                    .with_for_update()
                )
            )
            now = datetime.now(UTC)
            for row in rows:
                row.status = "pending"
                row.attempts = 0
                row.error_message = None
                row.worker_id = None
                row.claimed_at = None
                row.completed_at = None
                row.updated_at = now
            await self._session.flush()
            pending = await self._session.scalar(
                select(func.count())
                .select_from(ReferenceGradeRecord)
                .where(
                    ReferenceGradeRecord.exercise_id == exercise.id,
                    ReferenceGradeRecord.status.in_(("pending", "running")),
                )
            )
            failed = await self._session.scalar(
                select(func.count())
                .select_from(ReferenceGradeRecord)
                .where(
                    ReferenceGradeRecord.exercise_id == exercise.id,
                    ReferenceGradeRecord.status == "failed",
                )
            )
            return len(rows), int(pending or 0), int(failed or 0)

    async def _mastery_changes(
        self,
        records: tuple[AnswerRecord, ...],
    ) -> tuple[MasteryChangeView, ...]:
        if not records:
            return ()
        record_ids = [record.id for record in records]
        rows = list(
            (
                await self._session.execute(
                    select(MasteryHistoryRecord, KnowledgePointRecord)
                    .join(
                        KnowledgePointRecord,
                        KnowledgePointRecord.id == MasteryHistoryRecord.knowledge_point_id,
                    )
                    .where(MasteryHistoryRecord.answer_record_id.in_(record_ids))
                    .order_by(
                        MasteryHistoryRecord.created_at,
                        MasteryHistoryRecord.id,
                    )
                )
            ).all()
        )
        return tuple(
            MasteryChangeView(
                knowledge_point_id=point.id,
                knowledge_point_code=point.code,
                knowledge_point_name=point.name,
                bloom_level=BloomLevel(history.bloom_level),
                before_value=float(history.before_value),
                after_value=float(history.after_value),
                window_rate=float(history.window_rate),
            )
            for history, point in rows
        )


def _map_item(
    record: ExerciseItemRecord,
    draft: AnswerDraftRecord | None = None,
    graded: AnswerRecord | None = None,
) -> ExerciseItemView:
    snapshot = record.snapshot
    raw_options = snapshot.get("options")
    if not isinstance(raw_options, list):
        raise ValueError("练习题目选项数据无效")
    raw_codes = snapshot.get("knowledge_point_codes")
    if not isinstance(raw_codes, list) or not all(isinstance(code, str) for code in raw_codes):
        raise ValueError("练习题目考点数据无效")
    disclaimer = snapshot.get("disclaimer")
    raw_paper_source = snapshot.get("paper_source")
    paper_source = (
        raw_paper_source if isinstance(raw_paper_source, str) and raw_paper_source else None
    )
    return ExerciseItemView(
        id=record.id,
        seq=record.seq,
        question_id=record.question_id,
        type=QuestionType(str(snapshot["type"])),
        stem=str(snapshot["stem"]),
        options=tuple(ChoiceOption.model_validate(option) for option in raw_options),
        difficulty=Difficulty(str(snapshot["difficulty"])),
        bloom_level=BloomLevel(str(snapshot["bloom_level"])),
        knowledge_point_codes=tuple(raw_codes),
        primary_knowledge_point_code=str(snapshot["primary_knowledge_point_code"]),
        disclaimer=(
            disclaimer if isinstance(disclaimer, str) and disclaimer else "AI 生成，仅供练习参考"
        ),
        draft_answer=(
            _answer_from_dict(graded.answer)
            if graded is not None
            else _answer_from_dict(draft.answer)
            if draft is not None
            else None
        ),
        marked_for_review=draft.marked_for_review if draft is not None else False,
        draft_updated_at=draft.updated_at if draft is not None else None,
        is_correct=graded.is_correct if graded is not None else record.is_correct,
        duration_ms=(
            graded.duration_ms
            if graded is not None
            else draft.duration_ms
            if draft is not None and draft.duration_ms is not None
            else record.duration_ms
        ),
        blank_count=_blank_count(snapshot),
        paper_source=paper_source,
        check_result=_check_result(record, graded) if graded is not None else None,
    )


def _reference_grade_view(
    record: AnswerRecord,
    grade: ReferenceGradeRecord | None,
) -> ReferenceGradeView:
    answer = record.answer if isinstance(record.answer, dict) else {}
    raw_text = answer.get("text")
    if not isinstance(raw_text, str) or not raw_text.strip():
        return ReferenceGradeView(
            status="unanswered",
            score=None,
            max_score=MAX_SCORE,
            pass_score=PASS_SCORE,
            points=(),
            reason=None,
            error=None,
            ai_notice=AI_NOTICE,
        )
    if grade is None:
        return ReferenceGradeView(
            status="pending",
            score=None,
            max_score=MAX_SCORE,
            pass_score=PASS_SCORE,
            points=(),
            reason=None,
            error=None,
            ai_notice=AI_NOTICE,
        )
    if grade.status == "completed":
        points: list[ReferencePointResultView] = []
        for raw in grade.points if isinstance(grade.points, list) else []:
            if not isinstance(raw, dict):
                continue
            text = raw.get("text")
            hit = raw.get("hit")
            similarity = raw.get("similarity")
            if (
                isinstance(text, str)
                and isinstance(hit, bool)
                and isinstance(similarity, (int, float))
                and not isinstance(similarity, bool)
            ):
                points.append(
                    ReferencePointResultView(
                        text=text,
                        hit=hit,
                        similarity=float(similarity),
                    )
                )
        return ReferenceGradeView(
            status="completed",
            score=grade.score,
            max_score=MAX_SCORE,
            pass_score=PASS_SCORE,
            points=tuple(points),
            reason=grade.reason,
            error=None,
            ai_notice=AI_NOTICE,
        )
    if grade.status == "failed":
        return ReferenceGradeView(
            status="failed",
            score=None,
            max_score=MAX_SCORE,
            pass_score=PASS_SCORE,
            points=(),
            reason=None,
            error=grade.error_message or "AI 参考评分暂时不可用，请稍后重试",
            ai_notice=AI_NOTICE,
        )
    return ReferenceGradeView(
        status="pending",
        score=None,
        max_score=MAX_SCORE,
        pass_score=PASS_SCORE,
        points=(),
        reason=None,
        error=None,
        ai_notice=AI_NOTICE,
    )


def _check_result(
    item: ExerciseItemRecord,
    record: AnswerRecord,
) -> PracticeCheckResultView:
    snapshot = item.snapshot
    answer = record.answer if isinstance(record.answer, dict) else {}
    return PracticeCheckResultView(
        is_correct=record.is_correct,
        score=float(record.score),
        submitted_answer=_answer_from_dict(answer),
        correct_answer=dict(_snapshot_answer(snapshot)),
        analysis=str(snapshot.get("analysis", "")),
        error_cause_hint=str(snapshot.get("error_cause_hint", "")),
        duration_ms=record.duration_ms,
        attribution=record.attribution if isinstance(record.attribution, dict) else None,
    )


def _check_view(
    item: ExerciseItemRecord,
    record: AnswerRecord,
) -> ExerciseCheckResultView:
    result = _check_result(item, record)
    return ExerciseCheckResultView(
        item_id=item.id,
        is_correct=result.is_correct,
        score=result.score,
        submitted_answer=result.submitted_answer,
        correct_answer=result.correct_answer,
        analysis=result.analysis,
        error_cause_hint=result.error_cause_hint,
        duration_ms=result.duration_ms,
        attribution=result.attribution,
    )


def _answer_from_dict(value: dict[str, object]) -> SubmittedAnswerView:
    keys = value.get("keys", [])
    blanks = value.get("blanks", [])
    judge = value.get("judge_value")
    text = value.get("text")
    return SubmittedAnswerView(
        keys=tuple(str(item) for item in keys) if isinstance(keys, list) else (),
        judge_value=judge if isinstance(judge, bool) else None,
        blanks=tuple(str(item) for item in blanks) if isinstance(blanks, list) else (),
        text=text if isinstance(text, str) else None,
    )


def _snapshot_answer(snapshot: dict[str, object]) -> dict[str, object]:
    answer = snapshot.get("answer")
    return dict(answer) if isinstance(answer, dict) else {}


def _list_value(value: object) -> list[object]:
    return list(value) if isinstance(value, (list, tuple)) else []


def _blank_count(snapshot: dict[str, object]) -> int:
    answer = _snapshot_answer(snapshot)
    groups = answer.get("blank_answers")
    if isinstance(groups, list) and groups:
        return len(groups)
    return 1


def _int_value(value: object, default: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return value


def _optional_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _workbook_target_count(snapshot: dict[str, object], *, fallback: int) -> int:
    constraints = snapshot.get("constraints")
    if not isinstance(constraints, dict):
        return fallback
    raw = constraints.get("total_count")
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
        return fallback
    return raw


def _last_supplement_view(raw: object) -> WorkbookSupplementView | None:
    if not isinstance(raw, list) or not raw:
        return None
    last = raw[-1]
    if not isinstance(last, dict):
        return None
    raw_task_id = last.get("task_id")
    try:
        task_id = UUID(str(raw_task_id))
    except (ValueError, TypeError):
        return None
    raw_status = last.get("status")
    if not isinstance(raw_status, str):
        return None
    return WorkbookSupplementView(
        task_id=task_id,
        status=raw_status,
        requested=_int_value(last.get("requested"), 0),
        succeeded=_int_value(last.get("succeeded"), 0),
        failed=_int_value(last.get("failed"), 0),
        error_code=_optional_str(last.get("error_code")),
        error_message=_optional_str(last.get("error_message")),
    )
