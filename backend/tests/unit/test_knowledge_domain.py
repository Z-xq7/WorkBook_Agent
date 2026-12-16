from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import pytest

from app.domain.knowledge import (
    BLOOM_LEVEL_LABELS,
    BloomLevel,
    Difficulty,
    InvalidKnowledgeValue,
    canonical_bloom_levels,
    find_cycle,
    normalize_knowledge_code,
    ordered_chapters,
    ordered_knowledge_points,
    ordered_subjects,
    validate_description,
    validate_name,
    validate_sort_order,
    validate_strength,
)


def test_bloom_levels_are_exactly_the_four_approved_values_and_chinese_labels() -> None:
    assert list(BloomLevel) == [
        BloomLevel.REMEMBER,
        BloomLevel.UNDERSTAND,
        BloomLevel.APPLY,
        BloomLevel.ANALYZE,
    ]
    assert BLOOM_LEVEL_LABELS == {
        BloomLevel.REMEMBER: "记忆",
        BloomLevel.UNDERSTAND: "理解",
        BloomLevel.APPLY: "应用",
        BloomLevel.ANALYZE: "分析",
    }
    assert [level.value for level in Difficulty] == [
        "basic",
        "intermediate",
        "advanced",
    ]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Loops.Break ", "loops.break"),
        ("ＡＢＣ-０１", "abc-01"),
        ("a", "a"),
        ("a" + "b" * 63, "a" + "b" * 63),
        ("data_structure.tree-node", "data_structure.tree-node"),
    ],
)
def test_normalizes_valid_codes(raw: str, expected: str) -> None:
    assert normalize_knowledge_code(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        " ",
        "1starts-with-number",
        "has space",
        "中文编码",
        ".leading-dot",
        "a" * 65,
        "内部\n换行",
    ],
)
def test_rejects_invalid_codes(raw: str) -> None:
    with pytest.raises(InvalidKnowledgeValue):
        normalize_knowledge_code(raw)


def test_bloom_levels_require_one_or_two_distinct_values_in_canonical_order() -> None:
    assert canonical_bloom_levels(["apply", "remember"]) == (
        BloomLevel.REMEMBER,
        BloomLevel.APPLY,
    )
    assert canonical_bloom_levels([BloomLevel.ANALYZE]) == (BloomLevel.ANALYZE,)
    assert canonical_bloom_levels(level for level in ("remember", "apply")) == (
        BloomLevel.REMEMBER,
        BloomLevel.APPLY,
    )

    for values in ([], ["remember", "remember"], ["remember", "understand", "apply"]):
        with pytest.raises(InvalidKnowledgeValue):
            canonical_bloom_levels(values)
    with pytest.raises(InvalidKnowledgeValue):
        canonical_bloom_levels(["evaluate"])
    with pytest.raises(InvalidKnowledgeValue):
        canonical_bloom_levels(["记忆"])


@pytest.mark.parametrize("value", [Decimal("0.01"), Decimal("0.50"), Decimal("1.00")])
def test_strength_accepts_inclusive_bounds(value: Decimal) -> None:
    assert validate_strength(value) == value


@pytest.mark.parametrize("value", [Decimal("0.00"), Decimal("1.01"), Decimal("0.855")])
def test_strength_rejects_out_of_range_and_unrepresentable_values(value: Decimal) -> None:
    with pytest.raises(InvalidKnowledgeValue):
        validate_strength(value)


def test_text_and_sort_validation_is_strict() -> None:
    assert validate_name("  循环结构  ") == "循环结构"
    assert validate_description("   ") is None
    assert validate_description("  掌握循环退出条件  ") == "掌握循环退出条件"
    assert validate_sort_order(0) == 0
    for value in (-1, 1.5, True):
        with pytest.raises(InvalidKnowledgeValue):
            validate_sort_order(value)  # type: ignore[arg-type]
    for value in ("", " ", "名称\n换行", "x" * 101):
        with pytest.raises(InvalidKnowledgeValue):
            validate_name(value)
    with pytest.raises(InvalidKnowledgeValue):
        validate_description("x" * 1001)


def test_find_cycle_returns_a_deterministic_dependency_direction_path() -> None:
    edges = [
        ("for", "break"),
        ("break", "function"),
        ("function", "for"),
    ]
    assert find_cycle(edges) == ["break", "function", "for", "break"]
    assert find_cycle(reversed(edges)) == ["break", "function", "for", "break"]


def test_find_cycle_handles_self_edges_acyclic_and_disconnected_graphs() -> None:
    assert find_cycle([("break", "break")]) == ["break", "break"]
    assert (
        find_cycle(
            [
                ("for", "break"),
                ("if", "break"),
                ("for", "function"),
                ("cycle.x", "cycle.y"),
            ]
        )
        is None
    )
    assert find_cycle([]) is None


def test_find_cycle_chooses_the_lexicographically_smallest_cycle_path() -> None:
    edges = [
        ("z", "z"),
        ("b", "c"),
        ("c", "b"),
        ("a", "c"),
    ]
    assert find_cycle(edges) == ["b", "c", "b"]
    assert find_cycle(reversed(edges)) == ["b", "c", "b"]


@dataclass(frozen=True)
class Node:
    code: str
    sort_order: int


def test_ordering_helpers_use_sort_order_then_code() -> None:
    nodes = [Node("z", 1), Node("b", 0), Node("a", 0)]
    assert [node.code for node in ordered_subjects(nodes)] == ["a", "b", "z"]
    assert [node.code for node in ordered_chapters(nodes)] == ["a", "b", "z"]
    assert [node.code for node in ordered_knowledge_points(nodes)] == ["a", "b", "z"]
