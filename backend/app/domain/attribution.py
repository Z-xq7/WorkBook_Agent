"""错因诊断与前序归因的纯领域规则。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

INTERVENTION_THRESHOLD = 0.60
ATTRIBUTION_THRESHOLD = 0.40


class AttributionConclusion(StrEnum):
    PREREQUISITE_WEAK = "prerequisite_weak"
    SELF_WEAK = "self_weak"
    INSUFFICIENT_DATA = "insufficient_data"
    NOT_TRIGGERED = "not_triggered"


class EvidenceRole(StrEnum):
    CURRENT = "current"
    PREREQUISITE = "prerequisite"


@dataclass(frozen=True, slots=True)
class AttributionEvidence:
    kp_id: UUID
    kp_name: str
    role: EvidenceRole
    bloom_level: str
    mastery: float | None
    mastery_degraded: bool
    recent_accuracy: float | None
    recent_sample_count: int
    relation_strength: float | None


@dataclass(frozen=True, slots=True)
class AttributionDecision:
    conclusion: AttributionConclusion
    suspect_kp_id: UUID | None
    current_kp_id: UUID
    bloom_level: str
    intervention_threshold: float
    attribution_threshold: float
    reason: str
    evidence: tuple[AttributionEvidence, ...]


def decide_attribution(
    *,
    current: AttributionEvidence,
    predecessors: tuple[AttributionEvidence, ...],
    intervention_threshold: float = INTERVENTION_THRESHOLD,
    attribution_threshold: float = ATTRIBUTION_THRESHOLD,
) -> AttributionDecision:
    ordered = tuple(
        sorted(
            predecessors,
            key=lambda item: (
                -(item.relation_strength or 0.0),
                str(item.kp_id),
            ),
        )
    )
    if current.mastery is None:
        return _decision(
            current,
            AttributionConclusion.INSUFFICIENT_DATA,
            None,
            "当前考点缺少同层掌握度，证据不足，暂不判断薄弱位置。",
            (current,),
            intervention_threshold,
            attribution_threshold,
        )
    if current.mastery >= intervention_threshold:
        return _decision(
            current,
            AttributionConclusion.NOT_TRIGGERED,
            None,
            (
                f"当前考点掌握度 {_percent(current.mastery)}，"
                f"不低于干预阈值 {_percent(intervention_threshold)}。"
            ),
            (current,),
            intervention_threshold,
            attribution_threshold,
        )
    if current.mastery >= attribution_threshold:
        return _decision(
            current,
            AttributionConclusion.SELF_WEAK,
            None,
            (
                f"当前掌握度需要干预：当前考点为 {_percent(current.mastery)}，"
                f"尚未低于归因阈值 {_percent(attribution_threshold)}，"
                "应优先补当前考点。"
            ),
            (current,),
            intervention_threshold,
            attribution_threshold,
        )

    candidates = [
        item
        for item in ordered
        if item.mastery is not None
        and item.mastery < current.mastery
        and item.mastery < attribution_threshold
    ]
    if candidates:
        suspect = min(
            candidates,
            key=lambda item: (
                float(item.mastery or 0.0),
                -(item.relation_strength or 0.0),
                str(item.kp_id),
            ),
        )
        return _decision(
            current,
            AttributionConclusion.PREREQUISITE_WEAK,
            suspect.kp_id,
            (
                f"当前考点掌握度为 {_percent(current.mastery)}，"
                f"前驱「{suspect.kp_name}」仅 {_percent(suspect.mastery)}，"
                "建议先补前驱。"
            ),
            (current, *ordered),
            intervention_threshold,
            attribution_threshold,
        )
    return _decision(
        current,
        AttributionConclusion.SELF_WEAK,
        None,
        (
            f"当前掌握度需要干预：当前考点为 {_percent(current.mastery)}，"
            "暂未发现更薄弱且低于归因阈值的直接前驱，应优先补当前考点。"
        ),
        (current, *ordered),
        intervention_threshold,
        attribution_threshold,
    )


def _decision(
    current: AttributionEvidence,
    conclusion: AttributionConclusion,
    suspect_kp_id: UUID | None,
    reason: str,
    evidence: tuple[AttributionEvidence, ...],
    intervention_threshold: float,
    attribution_threshold: float,
) -> AttributionDecision:
    return AttributionDecision(
        conclusion=conclusion,
        suspect_kp_id=suspect_kp_id,
        current_kp_id=current.kp_id,
        bloom_level=current.bloom_level,
        intervention_threshold=intervention_threshold,
        attribution_threshold=attribution_threshold,
        reason=reason,
        evidence=evidence,
    )


def _percent(value: float | None) -> str:
    return f"{round((value or 0.0) * 100)}%"
