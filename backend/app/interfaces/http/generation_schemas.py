"""生成任务 HTTP 请求与响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.application.generation_ports import GenerationTaskView
from app.domain.generation import TaskStatus
from app.domain.knowledge import BloomLevel
from app.domain.questions import QuestionType


class StrictSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GenerationTaskCreateRequest(StrictSchema):
    subject_id: UUID
    knowledge_point_ids: list[UUID] = Field(min_length=1, max_length=20)
    question_counts: dict[QuestionType, int] = Field(min_length=1)
    difficulty: Literal["auto", "basic", "intermediate", "advanced"] = "auto"
    bloom_levels: list[BloomLevel] = Field(default_factory=list, max_length=4)

    @field_validator("knowledge_point_ids")
    @classmethod
    def unique_points(cls, values: list[UUID]) -> list[UUID]:
        if len(set(values)) != len(values):
            raise ValueError("关联考点不能重复")
        return values

    @field_validator("question_counts")
    @classmethod
    def valid_counts(cls, values: dict[QuestionType, int]) -> dict[QuestionType, int]:
        if any(isinstance(count, bool) or not 1 <= count <= 20 for count in values.values()):
            raise ValueError("题型数量必须在 1 到 20 之间")
        return values

    @field_validator("bloom_levels")
    @classmethod
    def unique_bloom_levels(cls, values: list[BloomLevel]) -> list[BloomLevel]:
        if len(set(values)) != len(values):
            raise ValueError("目标认知层次不能重复")
        return values


class GenerationTaskCreatedResponse(BaseModel):
    task_id: UUID
    exercise_id: UUID
    status: TaskStatus
    queued: bool
    queue_position: int | None


class GenerationTaskResponse(BaseModel):
    task_id: UUID
    exercise_id: UUID
    task_type: str
    status: TaskStatus
    stage: str
    target: int
    succeeded: int
    failed: int
    result: dict[str, object] | None
    error_code: str | None
    error_message: str | None
    model: str | None
    tokens_in: int
    tokens_out: int
    cached_tokens_in: int
    cost_yuan: float
    attempts: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def from_view(cls, value: GenerationTaskView) -> GenerationTaskResponse:
        def integer(key: str) -> int:
            raw = value.progress.get(key, 0)
            return raw if isinstance(raw, int) and not isinstance(raw, bool) else 0

        stage = value.progress.get("stage", "retrieving")
        return cls(
            task_id=value.id,
            exercise_id=value.exercise_id,
            task_type=value.task_type.value,
            status=value.status,
            stage=stage if isinstance(stage, str) else "retrieving",
            target=integer("target"),
            succeeded=integer("succeeded"),
            failed=integer("failed"),
            result=value.result,
            error_code=value.error_code,
            error_message=value.error_message,
            model=value.model,
            tokens_in=value.tokens_in,
            tokens_out=value.tokens_out,
            cached_tokens_in=value.cached_tokens_in,
            cost_yuan=value.cost_yuan,
            attempts=value.attempts,
            created_at=value.created_at,
            started_at=value.started_at,
            finished_at=value.finished_at,
        )
