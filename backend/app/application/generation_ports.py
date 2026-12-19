"""生成任务、题目与模型的持久化契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from app.domain.generation import TaskStatus, TaskType
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import QuestionType


class GenerationScopeInvalid(Exception):
    code = "GENERATION_SCOPE_INVALID"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class GenerationTypeNotSupported(Exception):
    code = "GENERATION_TYPE_NOT_SUPPORTED"

    def __init__(self, message: str = "当前阶段只支持单选题") -> None:
        super().__init__(message)
        self.message = message


class GenerationCountNotSupported(Exception):
    code = "GENERATION_COUNT_NOT_SUPPORTED"

    def __init__(self, message: str = "当前阶段题量必须在 1 到 5 之间") -> None:
        super().__init__(message)
        self.message = message


class GenerationActiveScopeExists(Exception):
    code = "GENERATION_ACTIVE_SCOPE_EXISTS"

    def __init__(self, existing_exercise_id: UUID, existing_task_id: UUID) -> None:
        super().__init__("该考点范围已有进行中的练习")
        self.existing_exercise_id = existing_exercise_id
        self.existing_task_id = existing_task_id


class GenerationTaskNotFound(Exception):
    code = "GENERATION_TASK_NOT_FOUND"


class GenerationTaskNotCancellable(Exception):
    code = "GENERATION_TASK_NOT_CANCELLABLE"


class GenerationJobLost(Exception):
    code = "GENERATION_JOB_LOST"


class IdempotencyKeyConflict(Exception):
    code = "IDEMPOTENCY_KEY_CONFLICT"


@dataclass(frozen=True, slots=True)
class CreateGenerationTaskCommand:
    subject_id: UUID
    knowledge_point_ids: tuple[UUID, ...]
    question_counts: dict[QuestionType, int]
    difficulty: Difficulty | None
    bloom_levels: tuple[BloomLevel, ...]
    model: str = "deepseek-flash"


@dataclass(frozen=True, slots=True)
class GenerationTaskCreated:
    task_id: UUID
    exercise_id: UUID
    status: TaskStatus
    queued: bool
    queue_position: int | None


@dataclass(frozen=True, slots=True)
class GenerationTaskView:
    id: UUID
    user_id: UUID
    exercise_id: UUID
    task_type: TaskType
    task_group: str
    status: TaskStatus
    params: dict[str, object]
    progress: dict[str, object]
    result: dict[str, object] | None
    error_code: str | None
    error_message: str | None
    model: str | None
    tokens_in: int
    tokens_out: int
    cached_tokens_in: int
    cost_yuan: float
    attempts: int
    worker_id: str | None
    heartbeat_at: datetime | None
    timeout_at: datetime | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


@dataclass(frozen=True, slots=True)
class ModelUsage:
    user_id: UUID | None
    task_id: UUID | None
    feature: str
    model: str
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int
    estimated: bool
    cost_yuan: float
    latency_ms: int | None
    status: Literal["success", "failed"]
    error_code: str | None


class GenerationTaskStore(Protocol):
    async def create_task(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        request_hash: str,
        command: CreateGenerationTaskCommand,
        global_limit: int,
    ) -> GenerationTaskCreated: ...

    async def get_task_for_user(self, task_id: UUID, user_id: UUID) -> GenerationTaskView: ...

    async def cancel_task(self, task_id: UUID, user_id: UUID) -> GenerationTaskView: ...

    async def claim_task(
        self,
        worker_id: str,
        *,
        global_limit: int,
        timeout_seconds: float,
    ) -> GenerationTaskView | None: ...

    async def heartbeat(
        self,
        task_id: UUID,
        worker_id: str,
        progress: dict[str, object],
    ) -> None: ...

    async def expire_stale_tasks(self, heartbeat_before: datetime) -> int: ...

    async def record_usage(self, usage: ModelUsage) -> None: ...

    async def finish_task(
        self,
        task_id: UUID,
        worker_id: str,
        *,
        status: TaskStatus,
        result: dict[str, object] | None,
        error_code: str | None,
        error_message: str | None,
    ) -> None: ...
