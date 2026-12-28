"""错题复习提交服务的存储端口。"""

from __future__ import annotations

from datetime import date
from typing import Protocol
from uuid import UUID

from app.domain.grading import SubmittedAnswer
from app.domain.reference_grade import ReferenceGradeOutcome


class WrongReviewFinishStore(Protocol):
    async def reference_mastery_enabled(self, user_id: UUID) -> bool: ...

    async def precheck_review_finish(
        self,
        *,
        plan_id: UUID,
        user_id: UUID,
        idempotency_key: str,
        request_hash: str,
    ) -> dict[str, object]: ...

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
        reference_grade: ReferenceGradeOutcome | None = None,
        mastery_weight: float | None = 1.0,
    ) -> dict[str, object]: ...
