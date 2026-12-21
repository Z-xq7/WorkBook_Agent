"""错因诊断用例与证据序列化。"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from app.application.attribution_ports import (
    AttributionPointState,
    AttributionStore,
)
from app.domain.attribution import (
    ATTRIBUTION_THRESHOLD,
    INTERVENTION_THRESHOLD,
    AttributionConclusion,
    AttributionDecision,
    AttributionEvidence,
    EvidenceRole,
    decide_attribution,
)

RECENT_ACCURACY_LIMIT = 5


class AttributionService:
    def __init__(self, *, store: AttributionStore) -> None:
        self._store = store

    async def diagnose(
        self,
        *,
        user_id: UUID,
        current_kp_id: UUID,
        bloom_level: str,
        intervention_threshold: float = INTERVENTION_THRESHOLD,
        attribution_threshold: float = ATTRIBUTION_THRESHOLD,
    ) -> dict[str, object]:
        context = await self._store.load_context(
            user_id=user_id,
            current_kp_id=current_kp_id,
            bloom_level=bloom_level,
            recent_limit=RECENT_ACCURACY_LIMIT,
        )
        decision = decide_attribution(
            current=_evidence(context.current, EvidenceRole.CURRENT, bloom_level),
            predecessors=tuple(
                _evidence(state, EvidenceRole.PREREQUISITE, bloom_level)
                for state in context.predecessors
            ),
            intervention_threshold=intervention_threshold,
            attribution_threshold=attribution_threshold,
        )
        return serialize_attribution(decision, datetime.now(UTC))


def serialize_attribution(
    decision: AttributionDecision,
    computed_at: datetime,
) -> dict[str, object]:
    return {
        "version": 1,
        "conclusion": decision.conclusion.value,
        "suspect_kp_id": (
            None
            if decision.suspect_kp_id is None
            else str(decision.suspect_kp_id)
        ),
        "current_kp_id": str(decision.current_kp_id),
        "bloom_level": decision.bloom_level,
        "thresholds": {
            "intervention": round(decision.intervention_threshold, 3),
            "attribution": round(decision.attribution_threshold, 3),
        },
        "reason": decision.reason,
        "computed_at": computed_at.isoformat(),
        "evidence": [
            {
                "kp_id": str(item.kp_id),
                "kp_name": item.kp_name,
                "role": item.role.value,
                "bloom_level": item.bloom_level,
                "mastery": (
                    None if item.mastery is None else round(item.mastery, 3)
                ),
                "mastery_degraded": item.mastery_degraded,
                "recent_accuracy": (
                    None
                    if item.recent_accuracy is None
                    else round(item.recent_accuracy, 3)
                ),
                "recent_sample_count": item.recent_sample_count,
                "relation_strength": (
                    None
                    if item.relation_strength is None
                    else round(item.relation_strength, 3)
                ),
            }
            for item in decision.evidence
        ],
    }


def insufficient_attribution(
    *,
    current_kp_id: UUID,
    bloom_level: str,
    computed_at: datetime,
) -> dict[str, object]:
    return serialize_attribution(
        AttributionDecision(
            conclusion=AttributionConclusion.INSUFFICIENT_DATA,
            suspect_kp_id=None,
            current_kp_id=current_kp_id,
            bloom_level=bloom_level,
            intervention_threshold=INTERVENTION_THRESHOLD,
            attribution_threshold=ATTRIBUTION_THRESHOLD,
            reason="当前题目缺少可用的主考点或掌握度数据，证据不足。",
            evidence=(),
        ),
        computed_at,
    )


def _evidence(
    state: AttributionPointState,
    role: EvidenceRole,
    bloom_level: str,
) -> AttributionEvidence:
    return AttributionEvidence(
        kp_id=state.kp_id,
        kp_name=state.kp_name,
        role=role,
        bloom_level=bloom_level,
        mastery=state.mastery,
        mastery_degraded=state.mastery_degraded,
        recent_accuracy=state.recent_accuracy,
        recent_sample_count=state.recent_sample_count,
        relation_strength=state.relation_strength,
    )
