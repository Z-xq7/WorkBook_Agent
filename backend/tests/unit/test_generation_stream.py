from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.application.generation_ports import GenerationTaskView
from app.application.generation_stream import (
    GenerationEventCursor,
    GenerationStreamEvent,
    GenerationStreamSnapshot,
    format_sse,
    snapshot_task,
)
from app.domain.generation import TaskStatus, TaskType


def task_view(
    *,
    status: TaskStatus = TaskStatus.RUNNING,
    progress: dict[str, object] | None = None,
    result: dict[str, object] | None = None,
) -> GenerationTaskView:
    now = datetime(2026, 12, 15, tzinfo=UTC)
    return GenerationTaskView(
        id=uuid4(),
        user_id=uuid4(),
        exercise_id=uuid4(),
        task_type=TaskType.GENERATE,
        task_group="generation",
        status=status,
        params={},
        progress=progress
        if progress is not None
        else {
            "stage": "generating",
            "target": 3,
            "succeeded": 1,
            "failed": 0,
        },
        result=result,
        error_code=None,
        error_message=None,
        model="deepseek-flash",
        tokens_in=120,
        tokens_out=30,
        cached_tokens_in=20,
        cost_yuan=0.0123,
        attempts=1,
        worker_id="worker",
        heartbeat_at=now,
        timeout_at=now,
        created_at=now,
        started_at=now,
        finished_at=None,
    )


def snapshot(
    *,
    status: TaskStatus = TaskStatus.RUNNING,
    stage: str = "generating",
    question_ids: tuple[UUID, ...] = (),
    succeeded: int = 0,
    target: int = 2,
) -> GenerationStreamSnapshot:
    return GenerationStreamSnapshot(
        task_id=UUID("11111111-1111-1111-1111-111111111111"),
        exercise_id=UUID("22222222-2222-2222-2222-222222222222"),
        status=status,
        stage=stage,
        target=target,
        succeeded=succeeded,
        failed=0,
        question_ids=question_ids,
        error_code=None,
        error_message=None,
        tokens_in=0,
        tokens_out=0,
        cost_yuan=0.0,
    )


def names(events: tuple[GenerationStreamEvent, ...]) -> list[str]:
    return [event.event for event in events]


def test_snapshot_task_reads_progress_result_and_safe_usage() -> None:
    question_id = uuid4()
    task = task_view(
        result={
            "question_ids": [str(question_id), "not-a-uuid"],
        },
        progress={
            "stage": "unknown",
            "target": True,
            "succeeded": 1,
            "failed": -2,
        },
    )

    value = snapshot_task(task)

    assert value.task_id == task.id
    assert value.exercise_id == task.exercise_id
    assert value.stage == "retrieving"
    assert value.target == 0
    assert value.succeeded == 1
    assert value.failed == 0
    assert value.question_ids == (question_id,)
    assert value.tokens_in == 120
    assert value.tokens_out == 30
    assert value.cost_yuan == 0.0123


def test_cursor_emits_stage_first_question_and_normal_ready_in_order() -> None:
    first_question = uuid4()
    cursor = GenerationEventCursor()

    events = cursor.advance(
        snapshot(question_ids=(first_question,), succeeded=1),
        datetime(2026, 12, 15, tzinfo=UTC),
    )

    assert names(events) == [
        "stage_changed",
        "first_question_ready",
        "question_ready",
    ]
    assert events[1].data["question_id"] == str(first_question)
    assert events[1].data["seq"] == 1
    assert events[1].data["source"] == "generated"
    assert events[2].data["succeeded"] == 1


def test_cursor_only_emits_incremental_stage_and_questions_for_duplicate_snapshots() -> None:
    first_question, second_question = uuid4(), uuid4()
    cursor = GenerationEventCursor()
    cursor.advance(
        snapshot(question_ids=(first_question,), succeeded=1),
        datetime(2026, 12, 15, tzinfo=UTC),
    )

    duplicate = cursor.advance(
        snapshot(question_ids=(first_question,), succeeded=1),
        datetime(2026, 12, 15, tzinfo=UTC),
    )
    advanced = cursor.advance(
        snapshot(
            stage="validating",
            question_ids=(first_question, second_question),
            succeeded=2,
        ),
        datetime(2026, 12, 15, tzinfo=UTC),
    )

    assert duplicate == ()
    assert names(advanced) == ["stage_changed", "question_ready"]
    assert advanced[1].data["question_id"] == str(second_question)
    assert advanced[1].data["seq"] == 2


def test_cursor_emits_partial_failed_and_cancelled_terminal_once() -> None:
    question_id = uuid4()
    partial_cursor = GenerationEventCursor()
    partial = partial_cursor.advance(
        snapshot(
            status=TaskStatus.PARTIALLY_SUCCEEDED,
            stage="persisting",
            question_ids=(question_id,),
            succeeded=1,
        ),
        datetime(2026, 12, 15, tzinfo=UTC),
    )
    repeated = partial_cursor.advance(
        snapshot(
            status=TaskStatus.PARTIALLY_SUCCEEDED,
            stage="persisting",
            question_ids=(question_id,),
            succeeded=1,
        ),
        datetime(2026, 12, 15, tzinfo=UTC),
    )
    cancelled_cursor = GenerationEventCursor()
    cancelled = cancelled_cursor.advance(
        snapshot(
            status=TaskStatus.CANCELLED,
            stage="generating",
            succeeded=0,
        ),
        datetime(2026, 12, 15, tzinfo=UTC),
    )

    assert names(partial)[-1] == "task_finished"
    assert partial[-1].data["status"] == "partially_succeeded"
    assert repeated == ()
    assert names(cancelled) == ["stage_changed", "task_finished"]
    assert cancelled[-1].data["status"] == "cancelled"


def test_format_sse_is_single_json_line_with_event_name_and_double_newline() -> None:
    event = GenerationStreamEvent(
        event="stage_changed",
        data={"task_id": "1", "message": "第一行\n第二行"},
    )

    encoded = format_sse(event)

    assert encoded.startswith("event: stage_changed\ndata: ")
    assert encoded.endswith("\n\n")
    payload = encoded.split("data: ", 1)[1].rstrip("\n")
    assert "\n" not in payload
    assert json.loads(payload)["message"] == "第一行\n第二行"
