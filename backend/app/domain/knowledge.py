"""知识体系领域值、校验规则与前置图算法。"""

from __future__ import annotations

import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Protocol, TypeVar


class BloomLevel(StrEnum):
    REMEMBER = "remember"
    UNDERSTAND = "understand"
    APPLY = "apply"
    ANALYZE = "analyze"


BLOOM_LEVEL_LABELS = {
    BloomLevel.REMEMBER: "记忆",
    BloomLevel.UNDERSTAND: "理解",
    BloomLevel.APPLY: "应用",
    BloomLevel.ANALYZE: "分析",
}


class Difficulty(StrEnum):
    BASIC = "basic"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class InvalidKnowledgeValue(ValueError):
    code = "KNOWLEDGE_VALIDATION_FAILED"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def normalize_knowledge_code(raw: str) -> str:
    normalized = unicodedata.normalize("NFKC", raw).strip().lower()
    if not 1 <= len(normalized) <= 64:
        raise InvalidKnowledgeValue("编码长度必须在 1 到 64 个字符之间")
    if normalized[0] < "a" or normalized[0] > "z":
        raise InvalidKnowledgeValue("编码必须以英文字母开头")
    allowed_extras = {".", "_", "-"}
    for character in normalized[1:]:
        if not ("a" <= character <= "z" or "0" <= character <= "9" or character in allowed_extras):
            raise InvalidKnowledgeValue("编码只能包含小写字母、数字、点、下划线和连字符")
    return normalized


def canonical_bloom_levels(
    values: Iterable[str | BloomLevel],
) -> tuple[BloomLevel, ...]:
    raw_values = tuple(values)
    if not 1 <= len(raw_values) <= 2:
        raise InvalidKnowledgeValue("每个考点必须选择 1 到 2 个认知层次")
    converted: list[BloomLevel] = []
    for value in raw_values:
        try:
            converted.append(value if isinstance(value, BloomLevel) else BloomLevel(value))
        except ValueError as error:
            raise InvalidKnowledgeValue("认知层次只能是记忆、理解、应用或分析") from error
    if len(converted) != len(set(converted)):
        raise InvalidKnowledgeValue("认知层次不能重复")
    converted_set = set(converted)
    return tuple(level for level in BloomLevel if level in converted_set)


def validate_strength(value: Decimal) -> Decimal:
    if not isinstance(value, Decimal):
        raise InvalidKnowledgeValue("关系强度必须使用十进制数值")
    try:
        if not value.is_finite() or value != value.quantize(Decimal("0.01")):
            raise InvalidKnowledgeValue("关系强度最多保留两位小数")
    except InvalidOperation as error:
        raise InvalidKnowledgeValue("关系强度格式无效") from error
    if not Decimal("0.01") <= value <= Decimal("1.00"):
        raise InvalidKnowledgeValue("关系强度必须在 0.01 到 1.00 之间")
    return value.quantize(Decimal("0.01"))


def validate_sort_order(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise InvalidKnowledgeValue("排序值必须是非负整数")
    return value


def _validate_text(value: str, *, label: str, maximum: int, allow_empty: bool) -> str:
    normalized = value.strip()
    if not normalized and not allow_empty:
        raise InvalidKnowledgeValue(f"{label}不能为空")
    if len(normalized) > maximum:
        raise InvalidKnowledgeValue(f"{label}不能超过 {maximum} 个字符")
    if any(unicodedata.category(character) == "Cc" for character in normalized):
        raise InvalidKnowledgeValue(f"{label}不能包含控制字符")
    return normalized


def validate_name(value: str) -> str:
    return _validate_text(value, label="名称", maximum=100, allow_empty=False)


def validate_description(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = _validate_text(value, label="说明", maximum=1000, allow_empty=True)
    return normalized or None


class OrderedNode(Protocol):
    @property
    def code(self) -> str: ...

    @property
    def sort_order(self) -> int: ...


NodeT = TypeVar("NodeT", bound=OrderedNode)


def _ordered(nodes: Iterable[NodeT]) -> list[NodeT]:
    return sorted(nodes, key=lambda node: (node.sort_order, node.code))


def ordered_subjects(nodes: Iterable[NodeT]) -> list[NodeT]:
    return _ordered(nodes)


def ordered_chapters(nodes: Iterable[NodeT]) -> list[NodeT]:
    return _ordered(nodes)


def ordered_knowledge_points(nodes: Iterable[NodeT]) -> list[NodeT]:
    return _ordered(nodes)


def find_cycle(edges: Iterable[tuple[str, str]]) -> list[str] | None:
    adjacency: dict[str, set[str]] = defaultdict(set)
    nodes: set[str] = set()
    for prerequisite, dependent in edges:
        adjacency[prerequisite].add(dependent)
        nodes.update((prerequisite, dependent))

    for start in sorted(nodes):
        cycle = _cycle_from(start, adjacency)
        if cycle is not None:
            return cycle
    return None


def _cycle_from(start: str, adjacency: dict[str, set[str]]) -> list[str] | None:
    visited = {start}
    path = [start]

    def search(current: str) -> list[str] | None:
        for neighbor in sorted(adjacency[current]):
            if neighbor == start:
                return [*path, start]
            if neighbor in visited:
                continue
            visited.add(neighbor)
            path.append(neighbor)
            found = search(neighbor)
            if found is not None:
                return found
            path.pop()
            visited.remove(neighbor)
        return None

    return search(start)
