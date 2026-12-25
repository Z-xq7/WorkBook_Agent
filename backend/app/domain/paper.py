"""自动组卷的确定性规则。

本模块只做纯计算：输入考点状态、候选题目与约束，输出题序、配额报告与缺口提示，
不访问数据库、不调用模型，也不依赖 Web 框架。
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.mastery import MasteryParams

TOTAL_COUNT_MIN = 5
TOTAL_COUNT_MAX = 30
DEFAULT_TOTAL_COUNT = 15
DEFAULT_DIFFICULTY_RATIO: dict[Difficulty, float] = {
    Difficulty.BASIC: 0.50,
    Difficulty.INTERMEDIATE: 0.35,
    Difficulty.ADVANCED: 0.15,
}
WEAK_KP_DIFFICULTY_RATIO: dict[Difficulty, float] = {
    Difficulty.BASIC: 0.60,
    Difficulty.INTERMEDIATE: 0.25,
    Difficulty.ADVANCED: 0.15,
}
WEAK_KP_THRESHOLD = MasteryParams().recommendation_threshold
SATURATED_THRESHOLD = MasteryParams().saturated_threshold
INITIAL_MASTERY = MasteryParams().p_init
MAX_KP_SHARE = 0.40
DEDUPE_COSINE_THRESHOLD = 0.85
POOL_RECENT_DAYS = 30

_DIFFICULTY_ORDER: tuple[Difficulty, ...] = (
    Difficulty.BASIC,
    Difficulty.INTERMEDIATE,
    Difficulty.ADVANCED,
)
_DIFFICULTY_LABELS: dict[Difficulty, str] = {
    Difficulty.BASIC: "基础",
    Difficulty.INTERMEDIATE: "提高",
    Difficulty.ADVANCED: "综合",
}
_DIFFICULTY_RANK: dict[Difficulty, int] = {
    difficulty: index for index, difficulty in enumerate(_DIFFICULTY_ORDER)
}
_BLOOM_ORDER: tuple[BloomLevel, ...] = (
    BloomLevel.REMEMBER,
    BloomLevel.UNDERSTAND,
    BloomLevel.APPLY,
    BloomLevel.ANALYZE,
)
_BLOOM_RANK: dict[BloomLevel, int] = {
    level: index for index, level in enumerate(_BLOOM_ORDER)
}
_EPSILON = 1e-9
_COSINE_EPSILON = 1e-12


class PaperStrategy(StrEnum):
    MASTERY_DRIVEN = "mastery_driven"
    DIFFICULTY_GRADIENT = "difficulty_gradient"
    RANDOM = "random"


class CandidateSource(StrEnum):
    SHARED = "shared"
    PERSONAL = "personal"


class PaperSelectionInvalid(ValueError):
    """所选题目重复、高度相似或数量不合法。"""

    code = "PAPER_SELECTION_INVALID"

    def __init__(self, message: str = "所选题目重复、高度相似或数量超过目标题量。") -> None:
        super().__init__(message)
        self.message = message


class PaperQuestionUnavailable(ValueError):
    """所选题目已不可用、超出当前组卷范围或不在当前用户候选池内。"""

    code = "PAPER_QUESTION_UNAVAILABLE"

    def __init__(
        self,
        question_ids: Sequence[UUID],
        message: str = "所选题目已不可用，请重新预览组卷。",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.question_ids = tuple(question_ids)


@dataclass(frozen=True, slots=True)
class PaperPointState:
    """参与组卷计算的一个启用考点及其学习数据。"""

    kp_id: UUID
    kp_code: str
    kp_name: str
    subject_id: UUID
    subject_code: str
    subject_name: str
    subject_order: int
    chapter_id: UUID
    chapter_code: str
    chapter_name: str
    chapter_order: int
    kp_order: int
    bloom_levels: tuple[BloomLevel, ...]
    masteries: Mapping[BloomLevel, float] = field(default_factory=dict)
    recent_correct: int = 0
    recent_sample_count: int = 0


@dataclass(frozen=True, slots=True)
class PaperCandidate:
    """可参与组卷的一道客观题。"""

    question_id: UUID
    primary_kp_id: UUID
    difficulty: Difficulty
    bloom_level: BloomLevel
    normalized_stem_hash: str | None
    embedding: tuple[float, ...] | None
    quality_score: float | None
    created_at: datetime
    source: CandidateSource = CandidateSource.SHARED
    recently_answered: bool = False


@dataclass(frozen=True, slots=True)
class PaperConstraints:
    """组卷请求约束（范围已解析为启用考点 ID）。"""

    total_count: int = DEFAULT_TOTAL_COUNT
    scope_kp_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True, slots=True)
class KpAllocation:
    kp_id: UUID
    kp_code: str
    kp_name: str
    in_scope: bool
    quota: int
    actual: int
    gap: int
    weight: float
    prerequisite_boosted: bool


@dataclass(frozen=True, slots=True)
class UncoveredPoint:
    kp_id: UUID
    kp_code: str
    kp_name: str


@dataclass(frozen=True, slots=True)
class BloomSubstitution:
    kp_id: UUID
    kp_code: str
    kp_name: str
    target_level: BloomLevel
    fallback_count: int


@dataclass(frozen=True, slots=True)
class DifficultyReport:
    enforced: bool
    target: Mapping[Difficulty, int] | None
    actual: Mapping[Difficulty, int]
    satisfied: bool | None


@dataclass(frozen=True, slots=True)
class PoolStats:
    available: int
    shared: int
    personal: int
    excluded_recent: int


@dataclass(frozen=True, slots=True)
class PaperReport:
    strategy: PaperStrategy
    target_count: int
    actual_count: int
    shortfall: int
    offline_mode: bool
    kp_allocations: tuple[KpAllocation, ...]
    uncovered_kps: tuple[UncoveredPoint, ...]
    difficulty: DifficultyReport
    bloom_substitutions: tuple[BloomSubstitution, ...]
    dedup_skipped: int
    pool: PoolStats
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PaperItem:
    question_id: UUID
    primary_kp_id: UUID
    seq: int


@dataclass(frozen=True, slots=True)
class PaperPlan:
    items: tuple[PaperItem, ...]
    report: PaperReport
    seed: int | None = None


@dataclass(frozen=True, slots=True)
class _PaperContext:
    strategy: PaperStrategy
    total_count: int
    allocated_points: tuple[PaperPointState, ...]
    scope_ids: frozenset[UUID]
    boosted_ids: frozenset[UUID]
    weights: Mapping[UUID, float]
    quotas: Mapping[UUID, int]
    difficulty_targets: Mapping[UUID, Mapping[Difficulty, int]] | None
    target_levels: Mapping[UUID, BloomLevel]
    preferences: Mapping[UUID, tuple[BloomLevel, ...]]


class _SelectionState:
    __slots__ = ("selected", "skipped", "existing")

    selected: dict[UUID, PaperCandidate]
    skipped: set[UUID]
    existing: tuple[PaperCandidate, ...]

    def __init__(self, existing: Sequence[PaperCandidate] = ()) -> None:
        self.selected = {}
        self.skipped = set()
        self.existing = tuple(existing)

    def add(self, candidate: PaperCandidate) -> bool:
        if candidate.question_id in self.selected:
            return False
        if any(
            _is_duplicate(candidate, existing) for existing in self.existing
        ):
            self.skipped.add(candidate.question_id)
            return False
        if any(_is_duplicate(candidate, existing) for existing in self.selected.values()):
            self.skipped.add(candidate.question_id)
            return False
        self.selected[candidate.question_id] = candidate
        return True


def allocated_knowledge_point_ids(
    *,
    points: Iterable[PaperPointState],
    constraints: PaperConstraints,
    strategy: PaperStrategy = PaperStrategy.MASTERY_DRIVEN,
    prerequisite_links: Mapping[UUID, UUID] | None = None,
) -> tuple[UUID, ...]:
    """返回当前条件下按规范顺序排列的分配考点（含前驱补强并入）。"""

    context = _build_context(
        tuple(points),
        constraints,
        strategy,
        prerequisite_links,
    )
    return tuple(point.kp_id for point in context.allocated_points)


def is_duplicate_candidate(left: PaperCandidate, right: PaperCandidate) -> bool:
    """判断两道候选是否构成卷内重复（ID、题干哈希或余弦相似度）。"""

    return _is_duplicate(left, right)


def allocate_kp_quotas(
    points: Iterable[PaperPointState],
    *,
    strategy: PaperStrategy,
    total_count: int,
    prerequisite_boosted: Iterable[UUID] = (),
) -> dict[UUID, int]:
    """按策略权重与单考点上限计算各考点题量配额。"""

    unique_points = {point.kp_id: point for point in points}
    ordered_points = sorted(unique_points.values(), key=_point_order_key)
    weights = _calculate_weights(
        ordered_points,
        strategy,
        frozenset(prerequisite_boosted),
    )
    return _allocate_quotas(ordered_points, weights, total_count)


def build_paper(
    *,
    points: Iterable[PaperPointState],
    candidates: Iterable[PaperCandidate],
    constraints: PaperConstraints,
    strategy: PaperStrategy = PaperStrategy.MASTERY_DRIVEN,
    prerequisite_links: Mapping[UUID, UUID] | None = None,
    relations: Iterable[tuple[UUID, UUID]] = (),
    seed: int | None = None,
    existing_candidates: Sequence[PaperCandidate] = (),
) -> PaperPlan:
    """按策略从候选池选题并生成题序与报告。"""

    points_tuple = tuple(points)
    candidates_tuple = tuple(candidates)
    existing_tuple = tuple(existing_candidates)
    context = _build_context(points_tuple, constraints, strategy, prerequisite_links)
    if strategy is PaperStrategy.RANDOM:
        if seed is None:
            raise ValueError("随机组卷必须提供随机种子")
        state = _random_select(
            context, candidates_tuple, seed, existing_tuple
        )
        plan_seed: int | None = seed
    else:
        state = _priority_select(context, candidates_tuple, existing_tuple)
        plan_seed = None
    ordered_candidates = _order_selected(context, state.selected.values(), relations)
    items = tuple(
        PaperItem(
            question_id=candidate.question_id,
            primary_kp_id=candidate.primary_kp_id,
            seq=index,
        )
        for index, candidate in enumerate(ordered_candidates, start=1)
    )
    report = _build_report(
        context=context,
        candidates=candidates_tuple,
        selected=state.selected,
        dedup_skipped=len(state.skipped),
        total_count=constraints.total_count,
    )
    return PaperPlan(items=items, report=report, seed=plan_seed)


def evaluate_selection(
    *,
    points: Iterable[PaperPointState],
    candidates: Iterable[PaperCandidate],
    constraints: PaperConstraints,
    selected_question_ids: Sequence[UUID],
    strategy: PaperStrategy = PaperStrategy.MASTERY_DRIVEN,
    prerequisite_links: Mapping[UUID, UUID] | None = None,
) -> PaperReport:
    """确认组卷时校验所选题目并按当前数据重算报告。"""

    points_tuple = tuple(points)
    candidates_tuple = tuple(candidates)
    context = _build_context(points_tuple, constraints, strategy, prerequisite_links)
    selected_ids = tuple(selected_question_ids)
    total_count = constraints.total_count
    if not selected_ids:
        raise PaperSelectionInvalid("至少需要选择 1 道题目。")
    if len(selected_ids) > total_count:
        raise PaperSelectionInvalid(f"所选题目数量不能超过目标题量 {total_count} 题。")
    if len(set(selected_ids)) != len(selected_ids):
        raise PaperSelectionInvalid("所选题目不能重复。")

    candidate_by_id = {candidate.question_id: candidate for candidate in candidates_tuple}
    allocated_ids = {point.kp_id for point in context.allocated_points}
    unavailable = [
        question_id
        for question_id in selected_ids
        if (candidate := candidate_by_id.get(question_id)) is None
        or candidate.primary_kp_id not in allocated_ids
    ]
    if unavailable:
        raise PaperQuestionUnavailable(unavailable)

    selected: dict[UUID, PaperCandidate] = {}
    for question_id in selected_ids:
        candidate = candidate_by_id[question_id]
        if any(_is_duplicate(candidate, existing) for existing in selected.values()):
            raise PaperSelectionInvalid("所选题目存在重复或高度相似的内容。")
        selected[question_id] = candidate

    skipped_ids: set[UUID] = set()
    selected_candidates = tuple(selected.values())
    for candidate in candidates_tuple:
        if candidate.primary_kp_id not in allocated_ids:
            continue
        if candidate.recently_answered or candidate.question_id in selected:
            continue
        if candidate.question_id in skipped_ids:
            continue
        if any(_is_duplicate(candidate, anchor) for anchor in selected_candidates):
            skipped_ids.add(candidate.question_id)

    return _build_report(
        context=context,
        candidates=candidates_tuple,
        selected=selected,
        dedup_skipped=len(skipped_ids),
        total_count=total_count,
    )


def _point_order_key(point: PaperPointState) -> tuple[object, ...]:
    return (
        point.subject_order,
        point.subject_code,
        str(point.subject_id),
        point.chapter_order,
        point.chapter_code,
        point.kp_order,
        point.kp_code,
        str(point.kp_id),
    )


def _ordered_levels(levels: Iterable[BloomLevel]) -> tuple[BloomLevel, ...]:
    allowed = set(levels)
    ordered = tuple(level for level in _BLOOM_ORDER if level in allowed)
    if not ordered:
        raise ValueError("考点缺少允许的认知层次")
    return ordered


def _overall_mastery(point: PaperPointState, levels: Sequence[BloomLevel]) -> float:
    values = [float(point.masteries.get(level, INITIAL_MASTERY)) for level in levels]
    return sum(values) / len(values)


def _mastery_preference(
    point: PaperPointState,
    levels: Sequence[BloomLevel],
) -> tuple[BloomLevel, tuple[BloomLevel, ...]]:
    target = next(
        (
            level
            for level in levels
            if float(point.masteries.get(level, INITIAL_MASTERY)) < SATURATED_THRESHOLD
        ),
        levels[-1],
    )
    preference = (
        target,
        *(level for level in levels if level != target),
        *(level for level in _BLOOM_ORDER if level not in levels),
    )
    return target, preference


def _calculate_weights(
    points: Sequence[PaperPointState],
    strategy: PaperStrategy,
    boosted_ids: frozenset[UUID],
) -> dict[UUID, float]:
    if strategy is not PaperStrategy.MASTERY_DRIVEN:
        return {point.kp_id: 1.0 for point in points}
    weights: dict[UUID, float] = {}
    for point in points:
        levels = _ordered_levels(point.bloom_levels)
        overall = _overall_mastery(point, levels)
        wrong_ratio = (
            (point.recent_sample_count - point.recent_correct) / point.recent_sample_count
            if point.recent_sample_count > 0
            else 0.0
        )
        weight = (max(0.0, 1.0 - overall) ** 1.5) * (1.0 + 0.5 * wrong_ratio)
        if point.kp_id in boosted_ids:
            weight *= 1.5
        weights[point.kp_id] = weight
    if weights and sum(weights.values()) <= 0:
        return {kp_id: 1.0 for kp_id in weights}
    return weights


def _allocate_quotas(
    points: Sequence[PaperPointState],
    weights: Mapping[UUID, float],
    total_count: int,
) -> dict[UUID, int]:
    order = [point.kp_id for point in points]
    if not order:
        return {}
    point_count = len(order)
    cap = max(math.floor(total_count * MAX_KP_SHARE), math.ceil(total_count / point_count))
    total_weight = sum(weights[kp_id] for kp_id in order)
    effective = (
        {kp_id: weights[kp_id] for kp_id in order}
        if total_weight > 0
        else {kp_id: 1.0 for kp_id in order}
    )
    effective_total = sum(effective.values())
    raw = {kp_id: total_count * effective[kp_id] / effective_total for kp_id in order}
    floors = {kp_id: math.floor(raw[kp_id] + _EPSILON) for kp_id in order}
    quotas = {kp_id: min(cap, floors[kp_id]) for kp_id in order}
    remainders = {kp_id: max(0.0, raw[kp_id] - floors[kp_id]) for kp_id in order}
    rank = {kp_id: index for index, kp_id in enumerate(order)}
    eligible_order = sorted(order, key=lambda kp_id: (-remainders[kp_id], rank[kp_id]))
    remaining = total_count - sum(quotas.values())
    while remaining > 0:
        progressed = False
        for kp_id in eligible_order:
            if remaining <= 0:
                break
            if quotas[kp_id] >= cap:
                continue
            quotas[kp_id] += 1
            remaining -= 1
            progressed = True
        if not progressed:
            break
    return quotas


def _allocate_difficulty(
    quota: int,
    ratios: Mapping[Difficulty, float],
) -> dict[Difficulty, int]:
    base: dict[Difficulty, int] = {difficulty: 0 for difficulty in _DIFFICULTY_ORDER}
    if quota <= 0:
        return base
    raw = {difficulty: quota * ratios[difficulty] for difficulty in _DIFFICULTY_ORDER}
    floors = {
        difficulty: math.floor(raw[difficulty] + _EPSILON) for difficulty in _DIFFICULTY_ORDER
    }
    for difficulty in _DIFFICULTY_ORDER:
        base[difficulty] = floors[difficulty]
    remainders = {
        difficulty: max(0.0, raw[difficulty] - floors[difficulty])
        for difficulty in _DIFFICULTY_ORDER
    }
    order = sorted(
        _DIFFICULTY_ORDER,
        key=lambda difficulty: (-remainders[difficulty], _DIFFICULTY_RANK[difficulty]),
    )
    remaining = max(0, quota - sum(base.values()))
    while remaining > 0:
        for difficulty in order:
            if remaining <= 0:
                break
            base[difficulty] += 1
            remaining -= 1
    return base


def _build_context(
    points: Iterable[PaperPointState],
    constraints: PaperConstraints,
    strategy: PaperStrategy,
    prerequisite_links: Mapping[UUID, UUID] | None,
) -> _PaperContext:
    points_by_id = {point.kp_id: point for point in points}
    ordered_points = sorted(points_by_id.values(), key=_point_order_key)
    scope_ids = frozenset(constraints.scope_kp_ids)
    scope_points = tuple(point for point in ordered_points if point.kp_id in scope_ids)
    boosted_ids: set[UUID] = set()
    if strategy is PaperStrategy.MASTERY_DRIVEN and prerequisite_links:
        for current_id, prerequisite_id in prerequisite_links.items():
            if current_id not in scope_ids or prerequisite_id == current_id:
                continue
            if prerequisite_id in points_by_id:
                boosted_ids.add(prerequisite_id)
    allocated_ids = {point.kp_id for point in scope_points} | boosted_ids
    allocated_points = tuple(
        point for point in ordered_points if point.kp_id in allocated_ids
    )
    weights = _calculate_weights(allocated_points, strategy, frozenset(boosted_ids))
    quotas = _allocate_quotas(allocated_points, weights, constraints.total_count)
    difficulty_targets: dict[UUID, dict[Difficulty, int]] | None = None
    target_levels: dict[UUID, BloomLevel] = {}
    preferences: dict[UUID, tuple[BloomLevel, ...]] = {}
    if strategy is PaperStrategy.MASTERY_DRIVEN:
        difficulty_targets = {}
        for point in allocated_points:
            levels = _ordered_levels(point.bloom_levels)
            overall = _overall_mastery(point, levels)
            ratio = (
                WEAK_KP_DIFFICULTY_RATIO
                if overall < WEAK_KP_THRESHOLD
                else DEFAULT_DIFFICULTY_RATIO
            )
            difficulty_targets[point.kp_id] = _allocate_difficulty(
                quotas[point.kp_id],
                ratio,
            )
            target, preference = _mastery_preference(point, levels)
            target_levels[point.kp_id] = target
            preferences[point.kp_id] = preference
    elif strategy is PaperStrategy.DIFFICULTY_GRADIENT:
        difficulty_targets = {}
        for point in allocated_points:
            difficulty_targets[point.kp_id] = _allocate_difficulty(
                quotas[point.kp_id],
                DEFAULT_DIFFICULTY_RATIO,
            )
            preferences[point.kp_id] = _BLOOM_ORDER
    return _PaperContext(
        strategy=strategy,
        total_count=constraints.total_count,
        allocated_points=allocated_points,
        scope_ids=scope_ids,
        boosted_ids=frozenset(boosted_ids),
        weights=weights,
        quotas=quotas,
        difficulty_targets=difficulty_targets,
        target_levels=target_levels,
        preferences=preferences,
    )


def _quality_key(score: float | None) -> tuple[int, float]:
    if score is None:
        return (1, 0.0)
    return (0, -score)


def _bucket_key(
    candidate: PaperCandidate,
    preference_rank: Mapping[BloomLevel, int],
) -> tuple[object, ...]:
    return (
        preference_rank.get(candidate.bloom_level, len(preference_rank)),
        *_quality_key(candidate.quality_score),
        -candidate.created_at.timestamp(),
        str(candidate.question_id),
    )


def _fill_key(
    candidate: PaperCandidate,
    preference_rank: Mapping[BloomLevel, int],
) -> tuple[object, ...]:
    return (
        _DIFFICULTY_RANK[candidate.difficulty],
        preference_rank.get(candidate.bloom_level, len(preference_rank)),
        *_quality_key(candidate.quality_score),
        -candidate.created_at.timestamp(),
        str(candidate.question_id),
    )


def _available_by_point(
    context: _PaperContext,
    candidates: Sequence[PaperCandidate],
) -> dict[UUID, list[PaperCandidate]]:
    allocated_ids = {point.kp_id for point in context.allocated_points}
    grouped: dict[UUID, list[PaperCandidate]] = {
        point.kp_id: [] for point in context.allocated_points
    }
    for candidate in candidates:
        if candidate.primary_kp_id in allocated_ids and not candidate.recently_answered:
            grouped[candidate.primary_kp_id].append(candidate)
    return grouped


def _preference_rank(preference: Sequence[BloomLevel]) -> dict[BloomLevel, int]:
    return {level: index for index, level in enumerate(preference)}


def _priority_select(
    context: _PaperContext,
    candidates: Sequence[PaperCandidate],
    existing_candidates: Sequence[PaperCandidate] = (),
) -> _SelectionState:
    state = _SelectionState(existing_candidates)
    grouped = _available_by_point(context, candidates)
    counts: dict[UUID, int] = {point.kp_id: 0 for point in context.allocated_points}
    for point in context.allocated_points:
        kp_id = point.kp_id
        preference_rank = _preference_rank(context.preferences[kp_id])
        bucket_candidates = grouped[kp_id]
        targets = context.difficulty_targets[kp_id] if context.difficulty_targets else {}
        for difficulty in _DIFFICULTY_ORDER:
            need = targets.get(difficulty, 0)
            if need <= 0:
                continue
            picked = 0
            bucket = sorted(
                (
                    candidate
                    for candidate in bucket_candidates
                    if candidate.difficulty is difficulty
                ),
                key=lambda candidate: _bucket_key(candidate, preference_rank),
            )
            for candidate in bucket:
                if picked >= need:
                    break
                if state.add(candidate):
                    picked += 1
                    counts[kp_id] += 1
        if counts[kp_id] < context.quotas[kp_id]:
            remaining = sorted(
                (
                    candidate
                    for candidate in bucket_candidates
                    if candidate.question_id not in state.selected
                ),
                key=lambda candidate: _fill_key(candidate, preference_rank),
            )
            for candidate in remaining:
                if counts[kp_id] >= context.quotas[kp_id]:
                    break
                if state.add(candidate):
                    counts[kp_id] += 1
    if len(state.selected) < context.total_count:
        for point in context.allocated_points:
            if len(state.selected) >= context.total_count:
                break
            kp_id = point.kp_id
            preference_rank = _preference_rank(context.preferences[kp_id])
            remaining = sorted(
                (
                    candidate
                    for candidate in grouped[kp_id]
                    if candidate.question_id not in state.selected
                ),
                key=lambda candidate: _fill_key(candidate, preference_rank),
            )
            for candidate in remaining:
                if len(state.selected) >= context.total_count:
                    break
                state.add(candidate)
    return state


def _random_select(
    context: _PaperContext,
    candidates: Sequence[PaperCandidate],
    seed: int,
    existing_candidates: Sequence[PaperCandidate] = (),
) -> _SelectionState:
    state = _SelectionState(existing_candidates)
    rng = random.Random(seed)
    grouped = _available_by_point(context, candidates)
    for point in context.allocated_points:
        kp_id = point.kp_id
        pool = sorted(grouped[kp_id], key=lambda candidate: str(candidate.question_id))
        rng.shuffle(pool)
        picked = 0
        need = context.quotas[kp_id]
        for candidate in pool:
            if picked >= need:
                break
            if state.add(candidate):
                picked += 1
    if len(state.selected) < context.total_count:
        remaining = [
            candidate
            for candidate in candidates
            if candidate.primary_kp_id in grouped
            and not candidate.recently_answered
            and candidate.question_id not in state.selected
        ]
        remaining.sort(key=lambda candidate: str(candidate.question_id))
        rng.shuffle(remaining)
        for candidate in remaining:
            if len(state.selected) >= context.total_count:
                break
            state.add(candidate)
    return state


def _is_duplicate(left: PaperCandidate, right: PaperCandidate) -> bool:
    if left.question_id == right.question_id:
        return True
    if (
        left.normalized_stem_hash is not None
        and left.normalized_stem_hash == right.normalized_stem_hash
    ):
        return True
    if left.embedding is not None and right.embedding is not None:
        return (
            _cosine_similarity(left.embedding, right.embedding)
            >= DEDUPE_COSINE_THRESHOLD - _COSINE_EPSILON
        )
    return False


def _cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norm_left = math.sqrt(sum(a * a for a in left))
    norm_right = math.sqrt(sum(b * b for b in right))
    if norm_left == 0 or norm_right == 0:
        return 0.0
    return dot / (norm_left * norm_right)


def _topological_order(
    points: Sequence[PaperPointState],
    relations: Iterable[tuple[UUID, UUID]],
) -> list[UUID]:
    ids = [point.kp_id for point in points]
    rank = {kp_id: index for index, kp_id in enumerate(ids)}
    allowed = set(ids)
    adjacency: dict[UUID, list[UUID]] = defaultdict(list)
    indegree: dict[UUID, int] = {kp_id: 0 for kp_id in ids}
    seen_edges: set[tuple[UUID, UUID]] = set()
    for prerequisite, dependent in relations:
        if prerequisite not in allowed or dependent not in allowed:
            continue
        if prerequisite == dependent:
            continue
        edge = (prerequisite, dependent)
        if edge in seen_edges:
            continue
        seen_edges.add(edge)
        adjacency[prerequisite].append(dependent)
        indegree[dependent] += 1
    ready = sorted((kp_id for kp_id in ids if indegree[kp_id] == 0), key=lambda kp_id: rank[kp_id])
    result: list[UUID] = []
    while ready:
        current = ready.pop(0)
        result.append(current)
        for dependent in adjacency[current]:
            indegree[dependent] -= 1
            if indegree[dependent] == 0:
                ready.append(dependent)
                ready.sort(key=lambda kp_id: rank[kp_id])
    if len(result) < len(ids):
        placed = set(result)
        result.extend(kp_id for kp_id in ids if kp_id not in placed)
    return result


def _order_selected(
    context: _PaperContext,
    selected_candidates: Iterable[PaperCandidate],
    relations: Iterable[tuple[UUID, UUID]],
) -> list[PaperCandidate]:
    selected_list = list(selected_candidates)
    if not selected_list:
        return []
    topo_order = _topological_order(context.allocated_points, relations)
    topo_rank = {kp_id: index for index, kp_id in enumerate(topo_order)}
    point_by_id = {point.kp_id: point for point in context.allocated_points}
    return sorted(
        selected_list,
        key=lambda candidate: (
            topo_rank[candidate.primary_kp_id],
            point_by_id[candidate.primary_kp_id].chapter_order,
            point_by_id[candidate.primary_kp_id].chapter_code,
            point_by_id[candidate.primary_kp_id].kp_order,
            point_by_id[candidate.primary_kp_id].kp_code,
            _DIFFICULTY_RANK[candidate.difficulty],
            _BLOOM_RANK[candidate.bloom_level],
            str(candidate.question_id),
        ),
    )


def _build_report(
    *,
    context: _PaperContext,
    candidates: Sequence[PaperCandidate],
    selected: Mapping[UUID, PaperCandidate],
    dedup_skipped: int,
    total_count: int,
) -> PaperReport:
    allocated_ids = {point.kp_id for point in context.allocated_points}
    actual_by_kp: dict[UUID, int] = {point.kp_id: 0 for point in context.allocated_points}
    actual_difficulty: dict[Difficulty, int] = {
        difficulty: 0 for difficulty in _DIFFICULTY_ORDER
    }
    for candidate in selected.values():
        actual_by_kp[candidate.primary_kp_id] = (
            actual_by_kp.get(candidate.primary_kp_id, 0) + 1
        )
        actual_difficulty[candidate.difficulty] += 1

    allocations = tuple(
        KpAllocation(
            kp_id=point.kp_id,
            kp_code=point.kp_code,
            kp_name=point.kp_name,
            in_scope=point.kp_id in context.scope_ids,
            quota=context.quotas[point.kp_id],
            actual=actual_by_kp[point.kp_id],
            gap=max(0, context.quotas[point.kp_id] - actual_by_kp[point.kp_id]),
            weight=round(context.weights[point.kp_id], 4),
            prerequisite_boosted=point.kp_id in context.boosted_ids,
        )
        for point in context.allocated_points
    )

    uncovered = tuple(
        UncoveredPoint(
            kp_id=point.kp_id,
            kp_code=point.kp_code,
            kp_name=point.kp_name,
        )
        for point in context.allocated_points
        if point.kp_id in context.scope_ids and actual_by_kp[point.kp_id] == 0
    )

    if context.difficulty_targets is None:
        difficulty_report = DifficultyReport(
            enforced=False,
            target=None,
            actual=actual_difficulty,
            satisfied=None,
        )
    else:
        target_difficulty: dict[Difficulty, int] = {
            difficulty: 0 for difficulty in _DIFFICULTY_ORDER
        }
        for point_targets in context.difficulty_targets.values():
            for difficulty in _DIFFICULTY_ORDER:
                target_difficulty[difficulty] += point_targets[difficulty]
        satisfied = all(
            actual_difficulty[difficulty] == target_difficulty[difficulty]
            for difficulty in _DIFFICULTY_ORDER
        )
        difficulty_report = DifficultyReport(
            enforced=True,
            target=target_difficulty,
            actual=actual_difficulty,
            satisfied=satisfied,
        )

    substitutions: list[BloomSubstitution] = []
    if context.strategy is PaperStrategy.MASTERY_DRIVEN:
        selected_values = tuple(selected.values())
        for point in context.allocated_points:
            target_level = context.target_levels[point.kp_id]
            fallback_count = sum(
                1
                for candidate in selected_values
                if candidate.primary_kp_id == point.kp_id
                and candidate.bloom_level != target_level
            )
            if fallback_count > 0:
                substitutions.append(
                    BloomSubstitution(
                        kp_id=point.kp_id,
                        kp_code=point.kp_code,
                        kp_name=point.kp_name,
                        target_level=target_level,
                        fallback_count=fallback_count,
                    )
                )

    available = 0
    shared = 0
    personal = 0
    excluded_recent = 0
    for candidate in candidates:
        if candidate.primary_kp_id not in allocated_ids:
            continue
        if candidate.recently_answered:
            excluded_recent += 1
            continue
        available += 1
        if candidate.source is CandidateSource.PERSONAL:
            personal += 1
        else:
            shared += 1

    actual_count = len(selected)
    warnings: list[str] = []
    if actual_count < total_count:
        warnings.append(
            f"题量缺口：目标 {total_count} 题，当前题库只能组出 {actual_count} 题。"
        )
    if uncovered:
        warnings.append(f"考点覆盖缺口：{len(uncovered)} 个所选考点没有可用题目。")
    if difficulty_report.enforced and difficulty_report.satisfied is False:
        assert difficulty_report.target is not None
        detail = "、".join(
            f"{_DIFFICULTY_LABELS[difficulty]} {actual_difficulty[difficulty]} 题"
            f"（目标 {difficulty_report.target[difficulty]} 题）"
            for difficulty in _DIFFICULTY_ORDER
        )
        warnings.append(f"难度配比未达标：{detail}。")
    if substitutions:
        warnings.append("部分考点目标层次题目不足，已用其他层次补足。")

    return PaperReport(
        strategy=context.strategy,
        target_count=total_count,
        actual_count=actual_count,
        shortfall=max(0, total_count - actual_count),
        offline_mode=True,
        kp_allocations=allocations,
        uncovered_kps=uncovered,
        difficulty=difficulty_report,
        bloom_substitutions=tuple(substitutions),
        dedup_skipped=dedup_skipped,
        pool=PoolStats(
            available=available,
            shared=shared,
            personal=personal,
            excluded_recent=excluded_recent,
        ),
        warnings=tuple(warnings),
    )
