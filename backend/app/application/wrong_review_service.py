"""错题复习提交用例：参考评分题先同步 AI 参考评分，再写入复习结果。"""

from __future__ import annotations

from datetime import date
from typing import cast
from uuid import UUID

from app.application.reference_grade_service import ReferenceGradeService
from app.application.wrong_review_service_ports import WrongReviewFinishStore
from app.core.config import Settings
from app.domain.grading import SubmittedAnswer
from app.domain.questions import REFERENCE_QUESTION_TYPES, QuestionType


class WrongReviewService:
    def __init__(
        self,
        *,
        store: WrongReviewFinishStore,
        grader: ReferenceGradeService,
        settings: Settings,
    ) -> None:
        self._store = store
        self._grader = grader
        self._settings = settings

    async def finish(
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
        precheck = await self._store.precheck_review_finish(
            plan_id=plan_id,
            user_id=user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
        replay = precheck.get("replay")
        if isinstance(replay, dict):
            return cast(dict[str, object], replay)
        raw_snapshot = precheck.get("snapshot")
        snapshot: dict[str, object] = (
            cast(dict[str, object], raw_snapshot)
            if isinstance(raw_snapshot, dict)
            else {}
        )
        question_type = QuestionType(str(snapshot.get("type", "")))
        is_reference = question_type in REFERENCE_QUESTION_TYPES
        reference_grade = None
        if is_reference and (submitted.text or "").strip():
            reference_grade = await self._grader.grade(
                user_id=user_id,
                snapshot=snapshot,
                student_text=submitted.text or "",
            )
        mastery_weight: float | None = 1.0
        if is_reference:
            include_in_mastery = await self._store.reference_mastery_enabled(user_id)
            mastery_weight = (
                self._settings.mastery_short_answer_weight
                if include_in_mastery
                else None
            )
        return await self._store.finish_review(
            plan_id=plan_id,
            user_id=user_id,
            submitted=submitted,
            duration_ms=duration_ms,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            today=today,
            reference_grade=reference_grade,
            mastery_weight=mastery_weight,
        )
