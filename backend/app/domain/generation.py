"""生成任务与练习会话的领域枚举。"""

from __future__ import annotations

from enum import StrEnum


class TaskType(StrEnum):
    GENERATE = "generate"
    VARIANT = "variant"
    EXPORT = "export"
    REINDEX = "reindex"


class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    PARTIALLY_SUCCEEDED = "partially_succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskStage(StrEnum):
    RETRIEVING = "retrieving"
    GENERATING = "generating"
    VALIDATING = "validating"
    PERSISTING = "persisting"


class TaskStepStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    PASSED = "passed"
    RETRYING = "retrying"
    REJECTED = "rejected"
    FAILED = "failed"


class ExerciseStatus(StrEnum):
    PREPARING = "preparing"
    ONGOING = "ongoing"
    SUBMITTED = "submitted"
    ABANDONED = "abandoned"


class ExerciseSource(StrEnum):
    GENERATION = "generation"
    WRONG_REVIEW = "wrong_review"
    WORKBOOK = "workbook"
    VARIANT = "variant"
    PRESET_PAPER = "preset_paper"
    RECOMMENDATION = "recommendation"
