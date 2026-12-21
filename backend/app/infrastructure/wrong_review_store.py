"""错题本和复习计划持久化。"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.attribution_service import (
    AttributionService,
    insufficient_attribution,
)
from app.domain.grading import GradingPolicy, SubmittedAnswer, grade_question
from app.domain.knowledge import Difficulty
from app.domain.mastery import MasteryParams
from app.domain.questions import QuestionType
from app.domain.review_schedule import (
    ReviewPlanNotAvailable,
    ReviewScheduleParams,
    WrongQuestionState,
    WrongStatus,
    apply_review_outcome,
    first_plan_date,
)
from app.infrastructure.attempt_models import AnswerRecord
from app.infrastructure.attribution_store import SqlAlchemyAttributionStore
from app.infrastructure.generation_models import IdempotencyRecord
from app.infrastructure.mastery_store import SqlAlchemyMasteryStore
from app.infrastructure.question_models import (
    ExerciseItemRecord,
    ExerciseRecord,
    QuestionKnowledgePointRecord,
    QuestionRecord,
)
from app.infrastructure.wrong_review_models import ReviewPlanRecord, WrongQuestionRecord


class WrongReviewStore:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def record_wrong_answer(
        self, answer: AnswerRecord, item: ExerciseItemRecord, today: date
    ) -> WrongQuestionRecord:
        lock_key = int.from_bytes(
            hashlib.sha256(f"{answer.user_id}:{answer.question_id}".encode()).digest()[:8],
            "big",
            signed=True,
        )
        await self._session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": lock_key},
        )
        wrong = await self._session.scalar(
            select(WrongQuestionRecord)
            .where(
                WrongQuestionRecord.user_id == answer.user_id,
                WrongQuestionRecord.question_id == answer.question_id,
            )
            .with_for_update()
        )
        now = datetime.now(UTC)
        if wrong is None:
            wrong = WrongQuestionRecord(
                id=uuid4(),
                user_id=answer.user_id,
                question_id=answer.question_id,
                last_exercise_item_id=item.id,
                last_answer_record_id=answer.id,
                wrong_count=1,
                error_cause=None,
                interval_round=0,
                consecutive_correct=0,
                status="active",
                is_favorite=False,
                last_wrong_at=now,
                created_at=now,
                updated_at=now,
            )
            self._session.add(wrong)
        else:
            wrong.last_exercise_item_id = item.id
            wrong.last_answer_record_id = answer.id
            wrong.wrong_count += 1
            wrong.interval_round = 0
            wrong.consecutive_correct = 0
            wrong.status = "active"
            wrong.last_wrong_at = now
            wrong.updated_at = now
        await self._session.flush()
        await self._session.execute(
            update(ReviewPlanRecord)
            .where(
                ReviewPlanRecord.wrong_question_id == wrong.id, ReviewPlanRecord.status == "pending"
            )
            .values(status="cancelled")
        )
        question = await self._session.get(QuestionRecord, answer.question_id)
        if question is not None and question.status in {"auto_passed", "active"}:
            self._session.add(
                ReviewPlanRecord(
                    id=uuid4(),
                    user_id=answer.user_id,
                    wrong_question_id=wrong.id,
                    round=1,
                    due_date=first_plan_date(today),
                    status="pending",
                )
            )
        return wrong

    async def cancel_for_question(self, question_id: UUID) -> None:
        await self._session.execute(
            update(ReviewPlanRecord)
            .where(
                ReviewPlanRecord.status == "pending",
                ReviewPlanRecord.wrong_question_id.in_(
                    select(WrongQuestionRecord.id).where(
                        WrongQuestionRecord.question_id == question_id
                    )
                ),
            )
            .values(status="cancelled")
        )

    async def restore_for_question(self, question_id: UUID, today: date) -> None:
        params = ReviewScheduleParams()
        wrongs = list(
            await self._session.scalars(
                select(WrongQuestionRecord)
                .where(
                    WrongQuestionRecord.question_id == question_id,
                    WrongQuestionRecord.status == "active",
                )
                .with_for_update()
            )
        )
        for wrong in wrongs:
            pending = await self._session.scalar(
                select(ReviewPlanRecord.id).where(
                    ReviewPlanRecord.wrong_question_id == wrong.id,
                    ReviewPlanRecord.status == "pending",
                )
            )
            if pending is None:
                index = min(
                    wrong.interval_round,
                    len(params.intervals) - 1,
                )
                self._session.add(
                    ReviewPlanRecord(
                        id=uuid4(),
                        user_id=wrong.user_id,
                        wrong_question_id=wrong.id,
                        round=wrong.interval_round + 1,
                        due_date=today + timedelta(days=params.intervals[index]),
                        status="pending",
                    )
                )

    async def list_wrong(
        self,
        user_id: UUID,
        page: int,
        size: int,
        knowledge_point_id: UUID | None = None,
        *,
        status: str = "active",
        error_cause: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        search: str | None = None,
        favorite: bool | None = None,
    ) -> dict[str, object]:
        conditions = [
            WrongQuestionRecord.user_id == user_id,
            WrongQuestionRecord.status == status,
        ]
        if error_cause:
            conditions.append(WrongQuestionRecord.error_cause == error_cause)
        if favorite is not None:
            conditions.append(WrongQuestionRecord.is_favorite.is_(favorite))
        if date_from is not None:
            conditions.append(
                func.date(
                    func.timezone("Asia/Shanghai", WrongQuestionRecord.last_wrong_at)
                )
                >= date_from
            )
        if date_to is not None:
            conditions.append(
                func.date(
                    func.timezone("Asia/Shanghai", WrongQuestionRecord.last_wrong_at)
                )
                <= date_to
            )
        needle = search.strip() if search else ""
        if needle:
            conditions.append(
                WrongQuestionRecord.last_exercise_item_id.in_(
                    select(ExerciseItemRecord.id).where(
                        ExerciseItemRecord.snapshot["stem"].astext.ilike(f"%{needle}%")
                    )
                )
            )
        if knowledge_point_id:
            conditions.append(
                WrongQuestionRecord.question_id.in_(
                    select(QuestionKnowledgePointRecord.question_id).where(
                        QuestionKnowledgePointRecord.knowledge_point_id == knowledge_point_id
                    )
                )
            )
        total = int(
            await self._session.scalar(
                select(func.count()).select_from(WrongQuestionRecord).where(*conditions)
            )
            or 0
        )
        rows = list(
            (
                await self._session.execute(
                    select(
                        WrongQuestionRecord,
                        ExerciseItemRecord,
                        QuestionRecord,
                        AnswerRecord,
                    )
                    .join(
                        ExerciseItemRecord,
                        ExerciseItemRecord.id == WrongQuestionRecord.last_exercise_item_id,
                    )
                    .join(QuestionRecord, QuestionRecord.id == WrongQuestionRecord.question_id)
                    .join(
                        AnswerRecord, AnswerRecord.id == WrongQuestionRecord.last_answer_record_id
                    )
                    .where(*conditions)
                    .order_by(
                        WrongQuestionRecord.last_wrong_at.desc(), WrongQuestionRecord.id.desc()
                    )
                    .offset((page - 1) * size)
                    .limit(size)
                )
            ).all()
        )
        return {
            "items": [
                self._wrong_view(wrong, item, question, answer)
                for wrong, item, question, answer in rows
            ],
            "total": total,
            "page": page,
            "size": size,
        }

    async def today(self, user_id: UUID, today: date) -> dict[str, object]:
        rows = list(
            (
                await self._session.execute(
                    select(
                        ReviewPlanRecord, WrongQuestionRecord, ExerciseItemRecord, QuestionRecord
                    )
                    .join(
                        WrongQuestionRecord,
                        WrongQuestionRecord.id == ReviewPlanRecord.wrong_question_id,
                    )
                    .join(
                        ExerciseItemRecord,
                        ExerciseItemRecord.id == WrongQuestionRecord.last_exercise_item_id,
                    )
                    .join(QuestionRecord, QuestionRecord.id == WrongQuestionRecord.question_id)
                    .where(
                        ReviewPlanRecord.user_id == user_id,
                        ReviewPlanRecord.status == "pending",
                        ReviewPlanRecord.due_date <= today,
                        WrongQuestionRecord.status == "active",
                        QuestionRecord.status.in_(["auto_passed", "active"]),
                    )
                    .order_by(
                        ReviewPlanRecord.due_date,
                        WrongQuestionRecord.last_wrong_at,
                        ReviewPlanRecord.id,
                    )
                )
            ).all()
        )
        return {
            "items": [
                {
                    "plan_id": str(plan.id),
                    "round": plan.round,
                    "due_date": plan.due_date.isoformat(),
                    "wrong_id": str(wrong.id),
                    "question_id": str(question.id),
                    "type": item.snapshot.get("type"),
                    "stem": item.snapshot.get("stem"),
                    "options": item.snapshot.get("options", []),
                    "blank_count": _blank_count(item.snapshot),
                    "difficulty": item.snapshot.get("difficulty"),
                    "bloom_level": item.snapshot.get("bloom_level"),
                    "knowledge_point_codes": item.snapshot.get("knowledge_point_codes", []),
                }
                for plan, wrong, item, question in rows
            ]
        }

    async def set_favorite(
        self, wrong_id: UUID, user_id: UUID, favorite: bool
    ) -> dict[str, object]:
        async with self._session.begin():
            wrong = await self._owned_wrong(wrong_id, user_id, lock=True)
            wrong.is_favorite = favorite
            wrong.updated_at = datetime.now(UTC)
            return {"id": str(wrong.id), "is_favorite": wrong.is_favorite}

    async def remove(self, wrong_id: UUID, user_id: UUID) -> dict[str, object]:
        async with self._session.begin():
            wrong = await self._owned_wrong(wrong_id, user_id, lock=True)
            wrong.status = "removed"
            wrong.updated_at = datetime.now(UTC)
            await self._session.execute(
                update(ReviewPlanRecord)
                .where(
                    ReviewPlanRecord.wrong_question_id == wrong.id,
                    ReviewPlanRecord.status == "pending",
                )
                .values(status="cancelled")
            )
            return {"id": str(wrong.id), "status": wrong.status}

    async def set_error_cause(
        self, wrong_id: UUID, user_id: UUID, error_cause: str | None
    ) -> dict[str, object]:
        async with self._session.begin():
            wrong = await self._owned_wrong(wrong_id, user_id, lock=True)
            wrong.error_cause = error_cause
            wrong.updated_at = datetime.now(UTC)
            return {"id": str(wrong.id), "error_cause": wrong.error_cause}

    async def diagnose(
        self,
        wrong_id: UUID,
        user_id: UUID,
    ) -> dict[str, object]:
        async with self._session.begin():
            wrong = await self._owned_wrong(wrong_id, user_id, lock=True)
            answer = await self._session.scalar(
                select(AnswerRecord)
                .where(
                    AnswerRecord.id == wrong.last_answer_record_id,
                    AnswerRecord.user_id == user_id,
                )
                .with_for_update()
            )
            if answer is None:
                raise LookupError("错题作答记录不存在")
            primary_point_id = await self._session.scalar(
                select(QuestionKnowledgePointRecord.knowledge_point_id).where(
                    QuestionKnowledgePointRecord.question_id == wrong.question_id,
                    QuestionKnowledgePointRecord.is_primary.is_(True),
                )
            )
            if primary_point_id is None:
                result = insufficient_attribution(
                    current_kp_id=UUID(int=0),
                    bloom_level=answer.bloom_level,
                    computed_at=datetime.now(UTC),
                )
            else:
                result = await AttributionService(
                    store=SqlAlchemyAttributionStore(self._session)
                ).diagnose(
                    user_id=user_id,
                    current_kp_id=primary_point_id,
                    bloom_level=answer.bloom_level,
                )
            answer.attribution = result
            return result

    async def _owned_wrong(
        self, wrong_id: UUID, user_id: UUID, *, lock: bool = False
    ) -> WrongQuestionRecord:
        statement = select(WrongQuestionRecord).where(
            WrongQuestionRecord.id == wrong_id, WrongQuestionRecord.user_id == user_id
        )
        wrong = await self._session.scalar(statement.with_for_update() if lock else statement)
        if wrong is None:
            raise LookupError("错题不存在")
        return wrong

    async def finish_review(
        self,
        *,
        plan_id: UUID,
        user_id: UUID,
        submitted: SubmittedAnswer,
        duration_ms: int | None,
        idempotency_key: str,
        request_hash: str,
        today: date,
    ) -> dict[str, object]:
        async with self._session.begin():
            lock_key = int.from_bytes(
                hashlib.sha256(f"{user_id}:{idempotency_key}".encode()).digest()[:8],
                "big",
                signed=True,
            )
            await self._session.execute(
                text("SELECT pg_advisory_xact_lock(:lock_key)"),
                {"lock_key": lock_key},
            )
            existing = await self._session.scalar(
                select(IdempotencyRecord)
                .where(
                    IdempotencyRecord.user_id == user_id,
                    IdempotencyRecord.operation == "review.finish",
                    IdempotencyRecord.idempotency_key == idempotency_key,
                )
                .with_for_update()
            )
            if existing is not None:
                if existing.request_hash != request_hash or existing.resource_id != plan_id:
                    from app.application.generation_ports import IdempotencyKeyConflict

                    raise IdempotencyKeyConflict
                return dict(existing.response_snapshot)
            plan_reference = await self._session.scalar(
                select(ReviewPlanRecord)
                .where(
                    ReviewPlanRecord.id == plan_id,
                    ReviewPlanRecord.user_id == user_id,
                )
            )
            if plan_reference is None:
                raise LookupError("复习计划不存在")
            if plan_reference.status != "pending":
                raise ReviewPlanNotAvailable("复习计划已不可用")
            # 统一按“错题 → 计划”的顺序加锁，避免与移除或再次答错事务交叉死锁。
            wrong = await self._owned_wrong(plan_reference.wrong_question_id, user_id, lock=True)
            if wrong.status != "active":
                raise ReviewPlanNotAvailable("错题已不在待复习状态")
            plan = await self._session.scalar(
                select(ReviewPlanRecord)
                .where(
                    ReviewPlanRecord.id == plan_id,
                    ReviewPlanRecord.user_id == user_id,
                )
                .execution_options(populate_existing=True)
                .with_for_update()
            )
            if plan is None:
                raise LookupError("复习计划不存在")
            if plan.status != "pending":
                raise ReviewPlanNotAvailable("复习计划已不可用")
            item = await self._session.get(ExerciseItemRecord, wrong.last_exercise_item_id)
            question = await self._session.get(QuestionRecord, wrong.question_id)
            if item is None or question is None or question.status not in {"auto_passed", "active"}:
                raise ReviewPlanNotAvailable("题目已下架")
            now = datetime.now(UTC)
            snapshot = dict(item.snapshot)
            snapshot_answer = snapshot.get("answer")
            grade = grade_question(
                QuestionType(str(snapshot["type"])),
                {"options": snapshot.get("options", [])},
                snapshot_answer if isinstance(snapshot_answer, dict) else {},
                submitted,
                GradingPolicy(),
            )
            exercise_id, review_item_id, record_id = uuid4(), uuid4(), uuid4()
            self._session.add(
                ExerciseRecord(
                    id=exercise_id,
                    user_id=user_id,
                    subject_id=question.subject_id,
                    source="wrong_review",
                    params_snapshot={"review_plan_id": str(plan.id)},
                    status="submitted",
                    total_count=1,
                    kp_scope_hash=None,
                    correct_count=int(grade.is_correct),
                    started_at=now,
                    submitted_at=now,
                    updated_at=now,
                )
            )
            await self._session.flush()
            self._session.add(
                ExerciseItemRecord(
                    id=review_item_id,
                    exercise_id=exercise_id,
                    question_id=question.id,
                    snapshot=snapshot,
                    seq=1,
                    answer={
                        "keys": list(submitted.keys),
                        "judge_value": submitted.judge_value,
                        "blanks": list(submitted.blanks),
                        "text": submitted.text,
                    },
                    is_correct=grade.is_correct,
                    duration_ms=duration_ms,
                )
            )
            await self._session.flush()
            record = AnswerRecord(
                id=record_id,
                user_id=user_id,
                question_id=question.id,
                exercise_item_id=review_item_id,
                answer={
                    "keys": list(submitted.keys),
                    "judge_value": submitted.judge_value,
                    "blanks": list(submitted.blanks),
                    "text": submitted.text,
                },
                is_correct=grade.is_correct,
                score=Decimal(str(grade.score)),
                error_cause=None,
                difficulty=str(snapshot["difficulty"]),
                bloom_level=str(snapshot["bloom_level"]),
                attribution=None,
                is_review=True,
                duration_ms=duration_ms,
                created_at=now,
            )
            self._session.add(record)
            await self._session.flush()
            point_ids = list(
                await self._session.scalars(
                    select(QuestionKnowledgePointRecord.knowledge_point_id)
                    .where(QuestionKnowledgePointRecord.question_id == question.id)
                    .order_by(QuestionKnowledgePointRecord.knowledge_point_id)
                )
            )
            mastery_store = SqlAlchemyMasteryStore(self._session)
            changes = []
            for point_id in point_ids:
                change = await mastery_store.apply_answer(
                    record,
                    point_id,
                    QuestionType(str(snapshot["type"])),
                    Difficulty(str(snapshot["difficulty"])),
                    MasteryParams(),
                )
                changes.append(
                    {
                        "knowledge_point_id": str(change.knowledge_point_id),
                        "knowledge_point_code": change.knowledge_point_code,
                        "knowledge_point_name": change.knowledge_point_name,
                        "bloom_level": change.bloom_level.value,
                        "before_value": change.before_value,
                        "after_value": change.after_value,
                        "window_rate": change.window_rate,
                    }
                )
            primary_point_id = await self._session.scalar(
                select(QuestionKnowledgePointRecord.knowledge_point_id).where(
                    QuestionKnowledgePointRecord.question_id == question.id,
                    QuestionKnowledgePointRecord.is_primary.is_(True),
                )
            )
            if primary_point_id is None:
                attribution = insufficient_attribution(
                    current_kp_id=UUID(int=0),
                    bloom_level=record.bloom_level,
                    computed_at=now,
                )
            else:
                attribution = await AttributionService(
                    store=SqlAlchemyAttributionStore(self._session)
                ).diagnose(
                    user_id=user_id,
                    current_kp_id=primary_point_id,
                    bloom_level=record.bloom_level,
                )
            record.attribution = attribution
            outcome = apply_review_outcome(
                WrongQuestionState(
                    WrongStatus(wrong.status),
                    wrong.wrong_count,
                    wrong.interval_round,
                    wrong.consecutive_correct,
                ),
                is_correct=grade.is_correct,
                today=today,
            )
            wrong.status = outcome.status.value
            wrong.wrong_count = outcome.wrong_count
            wrong.interval_round = outcome.interval_round
            wrong.consecutive_correct = outcome.consecutive_correct
            if not grade.is_correct:
                wrong.last_exercise_item_id = review_item_id
                wrong.last_answer_record_id = record.id
                wrong.last_wrong_at = now
            wrong.updated_at = now
            plan.status = "completed"
            plan.completed_at = now
            plan.answer_record_id = record.id
            next_plan_id = None
            if outcome.status is WrongStatus.ACTIVE and outcome.next_due_date is not None:
                next_plan_id = uuid4()
                self._session.add(
                    ReviewPlanRecord(
                        id=next_plan_id,
                        user_id=user_id,
                        wrong_question_id=wrong.id,
                        round=outcome.interval_round + 1,
                        due_date=outcome.next_due_date,
                        status="pending",
                    )
                )
            response: dict[str, object] = {
                "plan_id": str(plan.id),
                "exercise_id": str(exercise_id),
                "is_correct": grade.is_correct,
                "score": grade.score,
                "analysis": snapshot.get("analysis", ""),
                "correct_answer": snapshot.get("answer", {}),
                "mastery_changes": changes,
                "attribution": attribution,
                "wrong_status": wrong.status,
                "next_due_date": outcome.next_due_date.isoformat()
                if outcome.next_due_date
                else None,
                "next_plan_id": str(next_plan_id) if next_plan_id else None,
            }
            self._session.add(
                IdempotencyRecord(
                    id=uuid4(),
                    user_id=user_id,
                    operation="review.finish",
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                    resource_type="review_plan",
                    resource_id=plan.id,
                    response_snapshot=response,
                    expires_at=now + timedelta(hours=24),
                )
            )
            return response

    @staticmethod
    def _wrong_view(
        wrong: WrongQuestionRecord,
        item: ExerciseItemRecord,
        question: QuestionRecord,
        answer: AnswerRecord,
    ) -> dict[str, object]:
        snapshot = item.snapshot
        return {
            "id": str(wrong.id),
            "question_id": str(question.id),
            "type": snapshot.get("type"),
            "stem": snapshot.get("stem"),
            "options": snapshot.get("options", []),
            "correct_answer": snapshot.get("answer", {}),
            "analysis": snapshot.get("analysis", ""),
            "last_submitted_answer": answer.answer,
            "attribution": answer.attribution,
            "knowledge_point_codes": snapshot.get("knowledge_point_codes", []),
            "wrong_count": wrong.wrong_count,
            "error_cause": wrong.error_cause,
            "interval_round": wrong.interval_round,
            "consecutive_correct": wrong.consecutive_correct,
            "status": wrong.status,
            "is_favorite": wrong.is_favorite,
            "question_available": question.status in {"auto_passed", "active"},
            "last_wrong_at": wrong.last_wrong_at.isoformat(),
        }


def _blank_count(snapshot: dict[str, object]) -> int:
    answer = snapshot.get("answer")
    if not isinstance(answer, dict):
        return 1
    groups = answer.get("blank_answers")
    return len(groups) if isinstance(groups, list) and groups else 1
