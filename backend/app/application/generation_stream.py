"""把持久化生成任务转换为增量 SSE 事件。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.application.generation_ports import GenerationTaskView
from app.domain.generation import TaskStage, TaskStatus

_VALID_STAGES = {stage.value for stage in TaskStage}
_TERMINAL_STATUSES = {
    TaskStatus.SUCCEEDED,
    TaskStatus.PARTIALLY_SUCCEEDED,
    TaskStatus.FAILED,
    TaskStatus.CANCELLED,
}


@dataclass(frozen=True, slots=True)
class GenerationStreamSnapshot:
    """一次短会话采样得到的任务安全快照。"""

    task_id: UUID
    exercise_id: UUID
    status: TaskStatus
    stage: str
    target: int
    succeeded: int
    failed: int
    question_ids: tuple[UUID, ...]
    error_code: str | None
    error_message: str | None
    tokens_in: int
    tokens_out: int
    cost_yuan: float


@dataclass(frozen=True, slots=True)
class GenerationStreamEvent:
    """一个已经确定名称和数据的安全业务事件。"""

    event: str
    data: dict[str, object]


def snapshot_task(task: GenerationTaskView) -> GenerationStreamSnapshot:
    """从任务视图提取事件所需字段，并忽略不可信的异常值。"""

    raw_stage = task.progress.get("stage")
    stage = (
        raw_stage
        if isinstance(raw_stage, str) and raw_stage in _VALID_STAGES
        else TaskStage.RETRIEVING.value
    )
    question_ids: list[UUID] = []
    if task.result is not None:
        raw_ids = task.result.get("question_ids")
        if isinstance(raw_ids, list):
            for value in raw_ids:
                try:
                    question_ids.append(UUID(str(value)))
                except (ValueError, TypeError):
                    continue
    return GenerationStreamSnapshot(
        task_id=task.id,
        exercise_id=task.exercise_id,
        status=task.status,
        stage=stage,
        target=_count(task.progress.get("target")),
        succeeded=_count(task.progress.get("succeeded")),
        failed=_count(task.progress.get("failed")),
        question_ids=tuple(dict.fromkeys(question_ids)),
        error_code=task.error_code,
        error_message=task.error_message,
        tokens_in=task.tokens_in,
        tokens_out=task.tokens_out,
        cost_yuan=task.cost_yuan,
    )


def _count(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


class GenerationEventCursor:
    """在单次连接内根据快照差异生成幂等业务事件。"""

    def __init__(self) -> None:
        self._stage: str | None = None
        self._question_ids: set[UUID] = set()
        self._finished = False

    def advance(
        self,
        snapshot: GenerationStreamSnapshot,
        emitted_at: datetime,
    ) -> tuple[GenerationStreamEvent, ...]:
        if self._finished:
            return ()
        timestamp = emitted_at.isoformat()
        events: list[GenerationStreamEvent] = []
        if snapshot.stage != self._stage:
            self._stage = snapshot.stage
            events.append(
                GenerationStreamEvent(
                    event="stage_changed",
                    data={
                        "task_id": str(snapshot.task_id),
                        "stage": snapshot.stage,
                        "target": snapshot.target,
                        "succeeded": snapshot.succeeded,
                        "failed": snapshot.failed,
                        "timestamp": timestamp,
                    },
                )
            )

        for index, question_id in enumerate(snapshot.question_ids, 1):
            if question_id in self._question_ids:
                continue
            is_first = not self._question_ids
            self._question_ids.add(question_id)
            common: dict[str, object] = {
                "task_id": str(snapshot.task_id),
                "exercise_id": str(snapshot.exercise_id),
                "question_id": str(question_id),
                "seq": index,
                "source": "generated",
                "succeeded": snapshot.succeeded,
                "target": snapshot.target,
                "timestamp": timestamp,
            }
            if is_first:
                events.append(
                    GenerationStreamEvent(
                        event="first_question_ready",
                        data=common,
                    )
                )
            events.append(
                GenerationStreamEvent(
                    event="question_ready",
                    data=dict(common),
                )
            )

        if snapshot.status in _TERMINAL_STATUSES:
            self._finished = True
            events.append(
                GenerationStreamEvent(
                    event="task_finished",
                    data={
                        "task_id": str(snapshot.task_id),
                        "exercise_id": str(snapshot.exercise_id),
                        "status": snapshot.status.value,
                        "target": snapshot.target,
                        "succeeded": snapshot.succeeded,
                        "failed": snapshot.failed,
                        "error_code": snapshot.error_code,
                        "error_message": snapshot.error_message,
                        "tokens_in": snapshot.tokens_in,
                        "tokens_out": snapshot.tokens_out,
                        "cost_yuan": snapshot.cost_yuan,
                        "timestamp": timestamp,
                    },
                )
            )
        return tuple(events)


def format_sse(event: GenerationStreamEvent) -> str:
    """把事件编码为不含内部换行的单个 SSE 帧。"""

    payload = json.dumps(event.data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event.event}\ndata: {payload}\n\n"
