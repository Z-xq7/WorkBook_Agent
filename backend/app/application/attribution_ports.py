"""错因诊断上下文加载与存储契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AttributionPointState:
    kp_id: UUID
    kp_name: str
    mastery: float | None
    mastery_degraded: bool
    recent_accuracy: float | None
    recent_sample_count: int
    relation_strength: float | None = None


@dataclass(frozen=True, slots=True)
class AttributionContext:
    current: AttributionPointState
    predecessors: tuple[AttributionPointState, ...]


class AttributionStore(Protocol):
    async def load_context(
        self,
        *,
        user_id: UUID,
        current_kp_id: UUID,
        bloom_level: str,
        recent_limit: int,
    ) -> AttributionContext: ...
