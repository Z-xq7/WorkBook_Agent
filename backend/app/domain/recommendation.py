"""薄弱点推荐的确定性规则。"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from app.domain.attribution import INTERVENTION_THRESHOLD, AttributionConclusion
from app.domain.knowledge import BLOOM_LEVEL_LABELS, BloomLevel
from app.domain.mastery import MasteryParams

RECENT_WINDOW_DAYS = 14
RECENT_ACCURACY_THRESHOLD = 0.70
MAX_INACTIVITY_DAYS = 30
TOP_RECOMMENDATION_COUNT = 3
SATURATED_THRESHOLD = MasteryParams().saturated_threshold
INITIAL_MASTERY = MasteryParams().p_init

RECOMMENDATION_QUESTION_COUNTS: tuple[tuple[str, int], ...] = (
    ("single_choice", 3),
    ("multiple_choice", 2),
    ("judge", 1),
    ("fill_blank", 1),
    ("code_fill", 1),
    ("short_answer", 1),
    ("coding", 1),
)
RECOMMENDATION_QUESTION_TOTAL = sum(
    count for _question_type, count in RECOMMENDATION_QUESTION_COUNTS
)


class RecommendationPath(StrEnum):
    PREREQUISITE = "prerequisite"
    CURRENT = "current"
    CONSOLIDATE = "consolidate"


RECOMMENDATION_PATH_ORDER: tuple[RecommendationPath, ...] = (
    RecommendationPath.PREREQUISITE,
    RecommendationPath.CURRENT,
    RecommendationPath.CONSOLIDATE,
)
RECOMMENDATION_PATH_LABELS: dict[RecommendationPath, str] = {
    RecommendationPath.PREREQUISITE: "补前驱",
    RecommendationPath.CURRENT: "攻当前",
    RecommendationPath.CONSOLIDATE: "巩固",
}


@dataclass(frozen=True, slots=True)
class StoredAttribution:
    """作答记录中已保存的同层归因快照。"""

    conclusion: AttributionConclusion
    suspect_kp_id: UUID | None
    reason: str


@dataclass(frozen=True, slots=True)
class RecommendationPointState:
    """参与推荐计算的一个启用考点及其学习数据。"""

    kp_id: UUID
    kp_code: str
    kp_name: str
    subject_id: UUID
    subject_name: str
    subject_order: int
    chapter_id: UUID
    chapter_name: str
    chapter_order: int
    kp_order: int
    bloom_levels: tuple[BloomLevel, ...]
    masteries: Mapping[BloomLevel, float]
    recent_correct: int = 0
    recent_sample_count: int = 0
    last_practiced_at: datetime | None = None
    attributions: Mapping[BloomLevel, StoredAttribution] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RecommendationPathOption:
    path: RecommendationPath
    applicable: bool
    recommended: bool
    reason: str
    scope_kp_id: UUID | None
    scope_kp_name: str | None
    bloom_level: BloomLevel | None
    count: int


@dataclass(frozen=True, slots=True)
class RecommendationItem:
    kp_id: UUID
    kp_code: str
    kp_name: str
    subject_id: UUID
    subject_name: str
    chapter_id: UUID
    chapter_name: str
    bloom_level: BloomLevel
    mastery: float
    overall: float
    recent_accuracy: float | None
    recent_sample_count: int
    score: float
    recommended_path: RecommendationPath
    reason: str
    paths: tuple[RecommendationPathOption, ...]


@dataclass(frozen=True, slots=True)
class _Evaluation:
    point: RecommendationPointState
    overall: float
    score_raw: float
    item: RecommendationItem


def recommendation_question_counts() -> dict[str, int]:
    """返回推荐一键生成的默认题型配比（按固定题型顺序）。"""

    return dict(RECOMMENDATION_QUESTION_COUNTS)


def recommend(
    points: Iterable[RecommendationPointState],
    *,
    now: datetime,
    subject_id: UUID | None = None,
) -> tuple[RecommendationItem, ...]:
    """按掌握度、近 14 天正确率与前序归因计算 Top 3 薄弱考点。"""

    selected = tuple(
        point for point in points if subject_id is None or point.subject_id == subject_id
    )
    by_id = {point.kp_id: point for point in selected}
    evaluations = [
        evaluation
        for point in selected
        if (evaluation := _evaluate(point, by_id=by_id, now=now)) is not None
    ]
    evaluations.sort(key=_ranking_key)
    return tuple(evaluation.item for evaluation in evaluations[:TOP_RECOMMENDATION_COUNT])


def _ranking_key(evaluation: _Evaluation) -> tuple[object, ...]:
    point = evaluation.point
    return (
        -evaluation.score_raw,
        evaluation.overall,
        point.subject_order,
        point.chapter_order,
        point.kp_order,
        str(point.kp_id),
    )


def _evaluate(
    point: RecommendationPointState,
    *,
    by_id: Mapping[UUID, RecommendationPointState],
    now: datetime,
) -> _Evaluation | None:
    levels = _ordered_levels(point.bloom_levels)
    values = {level: _mastery_value(point, level) for level in levels}
    target = next(
        (level for level in levels if values[level] < SATURATED_THRESHOLD),
        levels[-1],
    )
    mastery_raw = values[target]
    overall_raw = sum(values.values()) / len(values)
    mastery = round(mastery_raw, 3)
    overall = round(overall_raw, 3)
    accuracy = (
        point.recent_correct / point.recent_sample_count if point.recent_sample_count > 0 else None
    )
    if overall_raw >= INTERVENTION_THRESHOLD and not (
        accuracy is not None and accuracy < RECENT_ACCURACY_THRESHOLD
    ):
        return None
    score_raw = _score(
        overall=overall_raw,
        accuracy=accuracy,
        last_practiced_at=point.last_practiced_at,
        now=now,
    )

    attribution = point.attributions.get(target)
    suspect = (
        by_id.get(attribution.suspect_kp_id)
        if attribution is not None and attribution.suspect_kp_id is not None
        else None
    )
    has_prerequisite_evidence = (
        attribution is not None
        and attribution.conclusion == AttributionConclusion.PREREQUISITE_WEAK
    )
    prerequisite_applicable = (
        has_prerequisite_evidence and suspect is not None and suspect.subject_id == point.subject_id
    )
    if prerequisite_applicable:
        assert attribution is not None
        assert suspect is not None
        suspect_levels = _ordered_levels(suspect.bloom_levels)
        scope_bloom = target if target in suspect_levels else suspect_levels[0]
        prerequisite_reason = attribution.reason
        prerequisite_scope_id: UUID | None = suspect.kp_id
        prerequisite_scope_name: str | None = suspect.kp_name
        prerequisite_scope_bloom: BloomLevel | None = scope_bloom
    else:
        if (
            attribution is not None
            and attribution.conclusion == AttributionConclusion.PREREQUISITE_WEAK
            and attribution.suspect_kp_id is not None
        ):
            prerequisite_reason = "原归因前驱已停用或不存在，暂时不能补前驱。"
        else:
            prerequisite_reason = "暂未发现同层前驱归因证据，不需要先补前驱。"
        prerequisite_scope_id = None
        prerequisite_scope_name = None
        prerequisite_scope_bloom = None

    level_label = BLOOM_LEVEL_LABELS[target]
    current_applicable = (
        mastery_raw < INTERVENTION_THRESHOLD or overall_raw < INTERVENTION_THRESHOLD
    )
    if mastery_raw < INTERVENTION_THRESHOLD:
        current_reason = (
            f"「{point.kp_name}」{level_label}层掌握度 {mastery:.2f}，"
            "低于 0.60 干预阈值，建议集中攻当前考点。"
        )
    elif overall_raw < INTERVENTION_THRESHOLD:
        current_reason = (
            f"「{point.kp_name}」汇总掌握度 {overall:.2f}，低于 0.60 干预阈值，建议集中攻当前考点。"
        )
    else:
        current_reason = (
            f"「{point.kp_name}」{level_label}层掌握度 {mastery:.2f}，"
            "不低于 0.60 干预阈值，无需集中攻当前考点。"
        )

    consolidate_applicable = (
        mastery_raw >= INTERVENTION_THRESHOLD
        and accuracy is not None
        and accuracy < RECENT_ACCURACY_THRESHOLD
    )
    if consolidate_applicable:
        assert accuracy is not None
        consolidate_reason = (
            f"「{point.kp_name}」{level_label}层掌握度 {mastery:.2f} 已不低于 0.60，"
            f"但近 14 天正确率仅 {accuracy:.0%}（{point.recent_sample_count} 次作答），"
            "建议巩固。"
        )
    elif mastery_raw < INTERVENTION_THRESHOLD:
        consolidate_reason = (
            f"「{point.kp_name}」{level_label}层掌握度 {mastery:.2f} 低于 0.60，应先补强再巩固。"
        )
    elif accuracy is None:
        consolidate_reason = f"「{point.kp_name}」近 14 天没有作答记录，暂不建议巩固。"
    else:
        consolidate_reason = (
            f"「{point.kp_name}」近 14 天正确率 {accuracy:.0%}，不低于 70%，暂无巩固必要。"
        )

    path_specs: tuple[
        tuple[
            RecommendationPath,
            bool,
            str,
            UUID | None,
            str | None,
            BloomLevel | None,
        ],
        ...,
    ] = (
        (
            RecommendationPath.PREREQUISITE,
            prerequisite_applicable,
            prerequisite_reason,
            prerequisite_scope_id,
            prerequisite_scope_name,
            prerequisite_scope_bloom,
        ),
        (
            RecommendationPath.CURRENT,
            current_applicable,
            current_reason,
            point.kp_id,
            point.kp_name,
            target,
        ),
        (
            RecommendationPath.CONSOLIDATE,
            consolidate_applicable,
            consolidate_reason,
            point.kp_id,
            point.kp_name,
            target,
        ),
    )
    recommended_path = next(path for path, applicable, *_rest in path_specs if applicable)
    paths = tuple(
        RecommendationPathOption(
            path=path,
            applicable=applicable,
            recommended=path == recommended_path,
            reason=reason,
            scope_kp_id=scope_id,
            scope_kp_name=scope_name,
            bloom_level=scope_bloom,
            count=RECOMMENDATION_QUESTION_TOTAL,
        )
        for path, applicable, reason, scope_id, scope_name, scope_bloom in path_specs
    )
    item = RecommendationItem(
        kp_id=point.kp_id,
        kp_code=point.kp_code,
        kp_name=point.kp_name,
        subject_id=point.subject_id,
        subject_name=point.subject_name,
        chapter_id=point.chapter_id,
        chapter_name=point.chapter_name,
        bloom_level=target,
        mastery=mastery,
        overall=overall,
        recent_accuracy=None if accuracy is None else round(accuracy, 3),
        recent_sample_count=point.recent_sample_count,
        score=round(score_raw, 3),
        recommended_path=recommended_path,
        reason=next(option.reason for option in paths if option.recommended),
        paths=paths,
    )
    return _Evaluation(point=point, overall=overall_raw, score_raw=score_raw, item=item)


def _ordered_levels(levels: Iterable[BloomLevel]) -> tuple[BloomLevel, ...]:
    allowed = set(levels)
    ordered = tuple(level for level in BloomLevel if level in allowed)
    if not ordered:
        raise ValueError("考点缺少允许的认知层次")
    return ordered


def _mastery_value(point: RecommendationPointState, level: BloomLevel) -> float:
    return float(point.masteries.get(level, INITIAL_MASTERY))


def _score(
    *,
    overall: float,
    accuracy: float | None,
    last_practiced_at: datetime | None,
    now: datetime,
) -> float:
    error_rate = 0.0 if accuracy is None else 1.0 - accuracy
    if last_practiced_at is None:
        inactive_days = float(MAX_INACTIVITY_DAYS)
    else:
        elapsed = (now - last_practiced_at).total_seconds()
        inactive_days = min(
            max(elapsed / 86400.0, 0.0),
            float(MAX_INACTIVITY_DAYS),
        )
    return 0.6 * (1.0 - overall) + 0.3 * error_rate + 0.1 * inactive_days / MAX_INACTIVITY_DAYS
