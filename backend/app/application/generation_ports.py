"""生成任务、题目与模型的持久化契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from app.domain.generation import TaskStage, TaskStatus, TaskStepStatus, TaskType
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import GeneratedQuestion


class GenerationScopeInvalid(Exception):
    code = "GENERATION_SCOPE_INVALID"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class GenerationTypeNotSupported(Exception):
    code = "GENERATION_TYPE_NOT_SUPPORTED"

    def __init__(
        self,
        message: str = "当前只支持单选、多选、判断、填空、代码填空、简答、代码编写七种题型",
    ) -> None:
        super().__init__(message)
        self.message = message


class GenerationCountNotSupported(Exception):
    code = "GENERATION_COUNT_NOT_SUPPORTED"

    def __init__(
        self,
        message: str = "每种题型数量必须在 1 到 20 之间，且总题量必须在 5 到 20 之间",
    ) -> None:
        super().__init__(message)
        self.message = message


class GenerationActiveScopeExists(Exception):
    code = "GENERATION_ACTIVE_SCOPE_EXISTS"

    def __init__(
        self,
        existing_exercise_id: UUID,
        existing_task_id: UUID,
        message: str = "该考点范围已有进行中的练习",
    ) -> None:
        super().__init__(message)
        self.existing_exercise_id = existing_exercise_id
        self.existing_task_id = existing_task_id


class GenerationTaskNotFound(Exception):
    code = "GENERATION_TASK_NOT_FOUND"


class GenerationTaskNotCancellable(Exception):
    code = "GENERATION_TASK_NOT_CANCELLABLE"


class GenerationJobLost(Exception):
    code = "GENERATION_JOB_LOST"


class SupplementExerciseClosed(Exception):
    code = "SUPPLEMENT_EXERCISE_CLOSED"

    def __init__(self, message: str = "练习已结束，补题已停止") -> None:
        super().__init__(message)
        self.message = message


class IdempotencyKeyConflict(Exception):
    code = "IDEMPOTENCY_KEY_CONFLICT"


@dataclass(frozen=True, slots=True)
class CreateGenerationTaskCommand:
    subject_id: UUID
    knowledge_point_ids: tuple[UUID, ...]
    question_counts: dict[str, int]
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
class GenerationPointContext:
    id: UUID
    code: str
    name: str
    reference_difficulty: Difficulty
    bloom_levels: tuple[BloomLevel, ...]


@dataclass(frozen=True, slots=True)
class GenerationScopeContext:
    subject_id: UUID
    subject_code: str
    points: tuple[GenerationPointContext, ...]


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
    model_source: str = "official"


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


class QuestionGenerationStore(Protocol):
    async def load_scope(self, task: GenerationTaskView) -> GenerationScopeContext: ...

    async def ensure_variant_source_available(
        self,
        task: GenerationTaskView,
    ) -> None: ...

    async def exact_stem_exists(
        self,
        *,
        subject_id: UUID,
        owner_id: UUID,
        normalized_stem_hash: str,
    ) -> bool: ...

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
    ) -> bool: ...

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
    ) -> None: ...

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
    ) -> UUID: ...

    async def finalize_task(
        self,
        task_id: UUID,
        worker_id: str,
        *,
        status: TaskStatus,
        result: dict[str, object],
        error_code: str | None,
        error_message: str | None,
    ) -> None: ...


class GenerationPipelineStore(GenerationTaskStore, QuestionGenerationStore, Protocol):
    pass
