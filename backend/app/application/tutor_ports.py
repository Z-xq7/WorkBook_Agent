"""题内三级提示与追问的应用端口数据契约。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class TutorContext:
    exercise_id: UUID
    question_id: UUID
    exercise_status: str
    question_version: int
    detail: Mapping[str, object]
    context_digest: str
    item_answered: bool = False


@dataclass(frozen=True, slots=True)
class TutorTurnRow:
    id: UUID
    kind: str
    mode: str
    level: int
    turn: int | None
    user_content: str | None
    assistant_content: str
    evidence: tuple[dict[str, object], ...]
    model: str | None
    tokens_in: int
    tokens_out: int
    created_at: datetime


@dataclass(frozen=True, slots=True)
class TutorEvidenceView:
    document_title: str
    page: int | None
    snippet: str


@dataclass(frozen=True, slots=True)
class TutorHintView:
    level: int
    level_name: str
    content: str
    evidence: tuple[TutorEvidenceView, ...]
    cached: bool
    created_at: datetime


@dataclass(frozen=True, slots=True)
class TutorExplainView:
    content: str
    evidence: tuple[TutorEvidenceView, ...]
    cached: bool
    created_at: datetime


@dataclass(frozen=True, slots=True)
class TutorFollowupView:
    turn: int
    mode: str
    question: str
    answer: str
    evidence: tuple[TutorEvidenceView, ...]
    created_at: datetime


@dataclass(frozen=True, slots=True)
class TutorUsageView:
    used: int
    limit: int
    remaining: int


@dataclass(frozen=True, slots=True)
class TutorFollowupUsageView:
    used: int
    limit: int
    remaining: int


@dataclass(frozen=True, slots=True)
class TutorStateView:
    exercise_id: UUID
    question_id: UUID
    mode: str
    mode_label: str
    unlocked_level: int
    max_level: int
    next_hint_level: int | None
    can_request_hint: bool
    can_request_explain: bool
    hints: tuple[TutorHintView, ...]
    explain: TutorExplainView | None
    followups: tuple[TutorFollowupView, ...]
    followup_used: int
    followup_limit: int
    usage: TutorUsageView
    can_ask: bool
    ai_notice: str


@dataclass(frozen=True, slots=True)
class TutorHintResultView:
    exercise_id: UUID
    question_id: UUID
    mode: str
    kind: str
    level: int
    level_name: str
    content: str
    cached: bool
    evidence: tuple[TutorEvidenceView, ...]
    usage: TutorUsageView
    followup: TutorFollowupUsageView
    ai_notice: str


@dataclass(frozen=True, slots=True)
class TutorAskResultView:
    exercise_id: UUID
    question_id: UUID
    mode: str
    turn: int
    content: str
    cached: bool
    evidence: tuple[TutorEvidenceView, ...]
    usage: TutorUsageView
    followup: TutorFollowupUsageView
    ai_notice: str


@dataclass(frozen=True, slots=True)
class TutorUsageRecord:
    user_id: UUID
    feature: str
    model: str
    model_source: str
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int
    estimated: bool
    cost_yuan: float
    latency_ms: int
    status: str
    error_code: str | None
    now: datetime


@dataclass(frozen=True, slots=True)
class TutorEmbeddingUsageRecord:
    model: str
    dimension: int
    prompt_tokens: int
    cost_yuan: float
    latency_ms: int
    success: bool
    error_code: str | None


class TutorStore(Protocol):
    async def load_context(
        self, *, user_id: UUID, exercise_id: UUID, question_id: UUID
    ) -> TutorContext: ...

    async def list_turns(
        self, *, user_id: UUID, exercise_id: UUID, question_id: UUID
    ) -> tuple[TutorTurnRow, ...]: ...

    async def insert_turn(
        self,
        *,
        user_id: UUID,
        exercise_id: UUID,
        question_id: UUID,
        kind: str,
        mode: str,
        level: int,
        turn: int | None,
        user_content: str | None,
        assistant_content: str,
        evidence: list[dict[str, object]],
        model: str | None,
        tokens_in: int,
        tokens_out: int,
        now: datetime,
    ) -> TutorTurnRow: ...

    async def get_cache(
        self,
        *,
        question_id: UUID,
        question_version: int,
        kind: str,
        level: int,
        context_hash: str,
    ) -> dict[str, object] | None: ...

    async def save_cache(
        self,
        *,
        question_id: UUID,
        question_version: int,
        kind: str,
        level: int,
        context_hash: str,
        content: str,
        model: str,
        tokens: int,
        now: datetime,
    ) -> str: ...

    async def record_model_usage(self, usage: TutorUsageRecord) -> None: ...

    async def record_embedding_usage(
        self, usage: TutorEmbeddingUsageRecord
    ) -> None: ...

    async def monthly_official_ai_cost(self, *, month_start: datetime) -> float: ...
