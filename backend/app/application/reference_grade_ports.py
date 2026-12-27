"""参考评分 Worker 的任务视图契约。"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ReferenceGradeJob:
    grade_id: UUID
    answer_record_id: UUID
    exercise_id: UUID
    user_id: UUID
    snapshot: dict[str, object]
    student_text: str
