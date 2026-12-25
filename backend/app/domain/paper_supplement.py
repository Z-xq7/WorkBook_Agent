"""缺口补题的确定性规划规则。

本模块只做纯计算：根据自动组卷练习的目标题量、当前题条数与首次组卷报告
中的考点配额缺口、难度目标与实际，计算需要补几题、每个槽位对应哪个考点、
题型如何轮流分配以及使用哪个难度。不访问数据库、不调用模型。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import QuestionType

SUPPLEMENT_BLOOM_LEVELS: tuple[BloomLevel, ...] = (
    BloomLevel.REMEMBER,
    BloomLevel.UNDERSTAND,
    BloomLevel.APPLY,
    BloomLevel.ANALYZE,
)

QUESTION_TYPE_CYCLE: tuple[QuestionType, ...] = (
    QuestionType.SINGLE_CHOICE,
    QuestionType.MULTIPLE_CHOICE,
    QuestionType.JUDGE,
    QuestionType.FILL_BLANK,
    QuestionType.CODE_FILL,
)

_DIFFICULTY_ORDER: tuple[Difficulty, ...] = (
    Difficulty.BASIC,
    Difficulty.INTERMEDIATE,
    Difficulty.ADVANCED,
)


class SupplementNotNeeded(ValueError):
    """当前练习已无题量缺口。"""

    code = "SUPPLEMENT_NOT_NEEDED"

    def __init__(self, message: str = "当前练习册已无题量缺口，无需补题") -> None:
        super().__init__(message)
        self.message = message


class SupplementUnavailable(ValueError):
    """练习缺少补题所需的组卷信息。"""

    code = "SUPPLEMENT_UNAVAILABLE"

    def __init__(
        self,
        message: str = "只有进行中的自动组卷练习支持一键补题",
    ) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True, slots=True)
class SupplementPointGap:
    """首次组卷报告中一个分配考点的配额缺口。"""

    kp_id: UUID
    kp_code: str
    kp_name: str
    gap: int


@dataclass(frozen=True, slots=True)
class SupplementPointCount:
    """补题计划中一个考点分到的题量。"""

    kp_id: UUID
    kp_code: str
    kp_name: str
    count: int


@dataclass(frozen=True, slots=True)
class SupplementPlan:
    """一次一键补题的确定性计划。"""

    requested_count: int
    knowledge_point_ids: tuple[UUID, ...]
    knowledge_point_counts: tuple[SupplementPointCount, ...]
    difficulty: Difficulty
    question_counts: tuple[tuple[QuestionType, int], ...]
    question_type_sequence: tuple[QuestionType, ...]


def build_supplement_plan(
    *,
    target_count: int,
    actual_count: int,
    point_gaps: Sequence[SupplementPointGap],
    difficulty_enforced: bool,
    difficulty_target: Mapping[Difficulty, int] | None,
    difficulty_actual: Mapping[Difficulty, int] | None,
) -> SupplementPlan:
    """按缺口与报告规则计算补题计划。"""

    requested = target_count - actual_count
    if requested <= 0:
        raise SupplementNotNeeded()
    points = _unique_points(point_gaps)
    if not points:
        raise SupplementUnavailable("当前练习缺少考点配额信息，无法一键补题")

    slots = _allocate_slots(points, requested)
    counts = _summarize_counts(points, slots)
    difficulty = _choose_difficulty(
        enforced=difficulty_enforced,
        target=difficulty_target,
        actual=difficulty_actual,
    )
    question_type_sequence = _question_type_sequence(requested)
    return SupplementPlan(
        requested_count=requested,
        knowledge_point_ids=tuple(slots),
        knowledge_point_counts=tuple(counts),
        difficulty=difficulty,
        question_counts=_question_type_counts(question_type_sequence),
        question_type_sequence=question_type_sequence,
    )


def _unique_points(
    point_gaps: Sequence[SupplementPointGap],
) -> tuple[tuple[int, SupplementPointGap, int], ...]:
    """按报告原顺序保留每个考点首次出现，并合并重复项的缺口。"""

    order: list[UUID] = []
    merged: dict[UUID, SupplementPointGap] = {}
    for item in point_gaps:
        gap = max(0, int(item.gap))
        existing = merged.get(item.kp_id)
        if existing is None:
            order.append(item.kp_id)
            merged[item.kp_id] = SupplementPointGap(
                kp_id=item.kp_id,
                kp_code=item.kp_code,
                kp_name=item.kp_name,
                gap=gap,
            )
        else:
            merged[item.kp_id] = SupplementPointGap(
                kp_id=existing.kp_id,
                kp_code=existing.kp_code,
                kp_name=existing.kp_name,
                gap=existing.gap + gap,
            )
    return tuple(
        (index, merged[kp_id], merged[kp_id].gap)
        for index, kp_id in enumerate(order)
    )


def _allocate_slots(
    points: Sequence[tuple[int, SupplementPointGap, int]],
    requested: int,
) -> list[UUID]:
    ordered = sorted(
        (item for item in points if item[1].gap > 0),
        key=lambda item: (-item[1].gap, item[0]),
    )
    slots: list[UUID] = []
    assigned: dict[UUID, int] = {item[1].kp_id: 0 for item in points}
    remaining = requested
    while remaining > 0 and ordered:
        progressed = False
        for _index, point, gap in ordered:
            if remaining <= 0:
                break
            if assigned[point.kp_id] >= gap:
                continue
            slots.append(point.kp_id)
            assigned[point.kp_id] += 1
            remaining -= 1
            progressed = True
        if not progressed:
            break
    if remaining > 0:
        fallback = [item[1] for item in points]
        cursor = 0
        while remaining > 0:
            point = fallback[cursor % len(fallback)]
            slots.append(point.kp_id)
            assigned[point.kp_id] = assigned.get(point.kp_id, 0) + 1
            remaining -= 1
            cursor += 1
    return slots


def _summarize_counts(
    points: Sequence[tuple[int, SupplementPointGap, int]],
    slots: Sequence[UUID],
) -> list[SupplementPointCount]:
    """按槽位中首次出现的顺序汇总每个考点的补题数。"""

    meta = {
        point.kp_id: (point.kp_code, point.kp_name)
        for _index, point, _gap in points
    }
    totals: dict[UUID, int] = {}
    for kp_id in slots:
        if kp_id in meta:
            totals[kp_id] = totals.get(kp_id, 0) + 1
    return [
        SupplementPointCount(
            kp_id=kp_id,
            kp_code=meta[kp_id][0],
            kp_name=meta[kp_id][1],
            count=count,
        )
        for kp_id, count in totals.items()
    ]


def _choose_difficulty(
    *,
    enforced: bool,
    target: Mapping[Difficulty, int] | None,
    actual: Mapping[Difficulty, int] | None,
) -> Difficulty:
    if not enforced or target is None or actual is None:
        return Difficulty.BASIC
    deficits: list[tuple[int, int, Difficulty]] = []
    for index, difficulty in enumerate(_DIFFICULTY_ORDER):
        deficit = max(
            0,
            int(target.get(difficulty, 0)) - int(actual.get(difficulty, 0)),
        )
        deficits.append((deficit, index, difficulty))
    best_deficit = max(item[0] for item in deficits)
    if best_deficit <= 0:
        return Difficulty.BASIC
    for deficit, _index, difficulty in deficits:
        if deficit == best_deficit:
            return difficulty
    return Difficulty.BASIC


def _question_type_sequence(requested: int) -> tuple[QuestionType, ...]:
    return tuple(
        QUESTION_TYPE_CYCLE[offset % len(QUESTION_TYPE_CYCLE)]
        for offset in range(requested)
    )


def _question_type_counts(
    sequence: Sequence[QuestionType],
) -> tuple[tuple[QuestionType, int], ...]:
    counts: dict[QuestionType, int] = {}
    for question_type in sequence:
        counts[question_type] = counts.get(question_type, 0) + 1
    return tuple(
        (question_type, counts[question_type])
        for question_type in QUESTION_TYPE_CYCLE
        if question_type in counts
    )
