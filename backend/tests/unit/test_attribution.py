from __future__ import annotations

from uuid import UUID, uuid4

from app.domain.attribution import (
    ATTRIBUTION_THRESHOLD,
    INTERVENTION_THRESHOLD,
    AttributionConclusion,
    AttributionEvidence,
    EvidenceRole,
    decide_attribution,
)


def evidence(
    mastery: float | None,
    *,
    role: EvidenceRole = EvidenceRole.CURRENT,
    kp_id: UUID | None = None,
    strength: float | None = None,
) -> AttributionEvidence:
    return AttributionEvidence(
        kp_id=kp_id or uuid4(),
        kp_name="循环基础" if role is EvidenceRole.PREREQUISITE else "循环应用",
        role=role,
        bloom_level="understand",
        mastery=mastery,
        mastery_degraded=False,
        recent_accuracy=None if mastery is None else 0.5,
        recent_sample_count=0 if mastery is None else 4,
        relation_strength=strength,
    )


def predecessor(
    mastery: float | None,
    *,
    strength: float = 0.8,
    kp_id: UUID | None = None,
) -> AttributionEvidence:
    return evidence(
        mastery,
        role=EvidenceRole.PREREQUISITE,
        kp_id=kp_id,
        strength=strength,
    )


def decision(current: float | None, *predecessors: AttributionEvidence):
    return decide_attribution(
        current=evidence(current),
        predecessors=predecessors,
    )


def test_threshold_constants_are_distinct_and_frozen() -> None:
    assert INTERVENTION_THRESHOLD == 0.60
    assert ATTRIBUTION_THRESHOLD == 0.40


def test_intervention_boundary_prevents_attribution_at_or_above_point_six() -> None:
    at_threshold = decision(0.60, predecessor(0.35))
    above = decision(0.80, predecessor(0.20))

    assert at_threshold.conclusion is AttributionConclusion.NOT_TRIGGERED
    assert at_threshold.suspect_kp_id is None
    assert above.conclusion is AttributionConclusion.NOT_TRIGGERED
    assert "不低于干预阈值" in at_threshold.reason


def test_between_point_four_and_point_six_is_current_weak_without_prior_compare() -> None:
    just_below_six = decision(0.599, predecessor(0.10, strength=1.0))
    at_point_four = decision(0.40, predecessor(0.10, strength=1.0))

    assert just_below_six.conclusion is AttributionConclusion.SELF_WEAK
    assert just_below_six.suspect_kp_id is None
    assert at_point_four.conclusion is AttributionConclusion.SELF_WEAK
    assert at_point_four.suspect_kp_id is None


def test_below_point_four_without_qualifying_predecessor_is_current_weak() -> None:
    no_predecessor = decision(0.39)
    higher_predecessor = decision(0.39, predecessor(0.40))
    equal_predecessor = decision(0.39, predecessor(0.39))

    assert no_predecessor.conclusion is AttributionConclusion.SELF_WEAK
    assert higher_predecessor.conclusion is AttributionConclusion.SELF_WEAK
    assert equal_predecessor.conclusion is AttributionConclusion.SELF_WEAK
    assert no_predecessor.suspect_kp_id is None


def test_lower_predecessor_below_point_four_becomes_suspect() -> None:
    suspect = predecessor(0.35)
    result = decision(0.39, suspect)

    assert result.conclusion is AttributionConclusion.PREREQUISITE_WEAK
    assert result.suspect_kp_id == suspect.kp_id
    assert "建议先补前驱" in result.reason
    assert result.attribution_threshold == 0.40
    assert result.intervention_threshold == 0.60


def test_multiple_predecessors_choose_lowest_mastery() -> None:
    stronger = predecessor(0.38, strength=1.0)
    lowest = predecessor(0.20, strength=0.2)

    result = decision(0.39, stronger, lowest)

    assert result.suspect_kp_id == lowest.kp_id
    assert result.conclusion is AttributionConclusion.PREREQUISITE_WEAK


def test_equal_mastery_uses_strength_then_id_and_evidence_is_stable() -> None:
    first_id = UUID("00000000-0000-0000-0000-000000000001")
    second_id = UUID("00000000-0000-0000-0000-000000000002")
    strong = predecessor(0.20, strength=0.9, kp_id=second_id)
    weak = predecessor(0.20, strength=0.5, kp_id=first_id)
    current = evidence(0.39)

    result = decide_attribution(current=current, predecessors=(weak, strong))
    reversed_result = decide_attribution(
        current=current,
        predecessors=(strong, weak),
    )

    assert result.suspect_kp_id == second_id
    assert result == reversed_result
    assert [item.kp_id for item in result.evidence[1:]] == [
        second_id,
        first_id,
    ]


def test_missing_current_mastery_is_insufficient_data() -> None:
    result = decision(None, predecessor(0.20))

    assert result.conclusion is AttributionConclusion.INSUFFICIENT_DATA
    assert result.suspect_kp_id is None
    assert "证据不足" in result.reason


def test_decision_keeps_thresholds_and_reason_for_current_weak() -> None:
    result = decision(0.55)

    assert result.intervention_threshold == 0.60
    assert result.attribution_threshold == 0.40
    assert "当前掌握度需要干预" in result.reason
    assert len(result.evidence) == 1
    assert result.evidence[0].role is EvidenceRole.CURRENT
