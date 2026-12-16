"""知识体系导入的格式无关数据与统一验证。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Protocol

from app.domain.knowledge import (
    BloomLevel,
    Difficulty,
    InvalidKnowledgeValue,
    canonical_bloom_levels,
    find_cycle,
    normalize_knowledge_code,
    validate_description,
    validate_name,
    validate_sort_order,
    validate_strength,
)

MAX_IMPORT_BYTES = 1024 * 1024


class ImportFormat(StrEnum):
    JSON = "json"
    YAML = "yaml"
    CSV = "csv"


@dataclass(frozen=True, slots=True)
class ImportIssue:
    path: str
    code: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"path": self.path, "code": self.code, "message": self.message}


class KnowledgeImportValidationError(Exception):
    code = "KNOWLEDGE_IMPORT_INVALID"

    def __init__(self, issues: list[ImportIssue]) -> None:
        super().__init__("导入内容未通过验证")
        self.message = "导入内容未通过验证"
        self.issues = tuple(issues)


@dataclass(frozen=True, slots=True)
class ImportKnowledgePoint:
    code: str
    name: str
    description: str | None
    reference_difficulty: Difficulty
    bloom_levels: tuple[BloomLevel, ...]
    sort_order: int


@dataclass(frozen=True, slots=True)
class ImportChapter:
    code: str
    name: str
    description: str | None
    sort_order: int
    knowledge_points: tuple[ImportKnowledgePoint, ...]


@dataclass(frozen=True, slots=True)
class ImportRelation:
    prerequisite_code: str
    knowledge_point_code: str
    strength: Decimal


@dataclass(frozen=True, slots=True)
class KnowledgeImportDocument:
    course_code: str
    course_name: str
    course_description: str | None
    chapters: tuple[ImportChapter, ...]
    relations: tuple[ImportRelation, ...]

    def counts(self) -> dict[str, int]:
        return {
            "chapters": len(self.chapters),
            "knowledge_points": sum(len(chapter.knowledge_points) for chapter in self.chapters),
            "relations": len(self.relations),
        }


class KnowledgeImportParser(Protocol):
    def parse(self, content: bytes, format: ImportFormat) -> KnowledgeImportDocument: ...


@dataclass(frozen=True, slots=True)
class ImportPreview:
    valid: bool
    format: ImportFormat
    course_code: str | None
    course_name: str | None
    counts: dict[str, int]
    issues: tuple[ImportIssue, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "valid": self.valid,
            "format": self.format.value,
            "course_code": self.course_code,
            "course_name": self.course_name,
            "counts": self.counts,
            "issues": [issue.as_dict() for issue in self.issues],
        }


class _Collector:
    def __init__(self) -> None:
        self.issues: list[ImportIssue] = []

    def add(self, path: str, code: str, message: str) -> None:
        self.issues.append(ImportIssue(path, code, message))

    def keys(
        self,
        value: Mapping[str, object],
        path: str,
        *,
        required: set[str],
        optional: set[str] | None = None,
    ) -> None:
        allowed = required | (optional or set())
        for key in sorted(required - value.keys()):
            self.add(f"{path}.{key}", "MISSING_FIELD", f"缺少字段 {key}")
        for key in sorted(value.keys() - allowed):
            self.add(f"{path}.{key}", "UNEXPECTED_FIELD", f"不支持字段 {key}")


def _text(
    collector: _Collector,
    value: object,
    path: str,
    *,
    name: bool,
) -> str | None:
    if not isinstance(value, str):
        collector.add(path, "INVALID_VALUE", "字段必须是字符串")
        return None
    try:
        return validate_name(value) if name else validate_description(value)
    except InvalidKnowledgeValue as error:
        collector.add(path, "INVALID_VALUE", error.message)
        return None


def _code(collector: _Collector, value: object, path: str) -> str | None:
    if not isinstance(value, str):
        collector.add(path, "INVALID_CODE", "编码必须是字符串")
        return None
    try:
        return normalize_knowledge_code(value)
    except InvalidKnowledgeValue as error:
        collector.add(path, "INVALID_CODE", error.message)
        return None


def _order(collector: _Collector, value: object, path: str) -> int:
    if isinstance(value, str) and value.isdigit():
        value = int(value)
    try:
        return validate_sort_order(value)  # type: ignore[arg-type]
    except InvalidKnowledgeValue as error:
        collector.add(path, "INVALID_SORT_ORDER", error.message)
        return 0


def _point(
    collector: _Collector,
    value: object,
    path: str,
) -> ImportKnowledgePoint | None:
    if not isinstance(value, Mapping):
        collector.add(path, "INVALID_VALUE", "考点必须是对象")
        return None
    data = dict(value)
    collector.keys(
        data,
        path,
        required={
            "code",
            "name",
            "reference_difficulty",
            "bloom_levels",
            "sort_order",
        },
        optional={"description"},
    )
    code = _code(collector, data.get("code"), f"{path}.code")
    name = _text(collector, data.get("name"), f"{path}.name", name=True)
    description = _text(collector, data.get("description"), f"{path}.description", name=False)
    difficulty: Difficulty | None = None
    raw_difficulty = data.get("reference_difficulty")
    if isinstance(raw_difficulty, str):
        try:
            difficulty = Difficulty(raw_difficulty)
        except ValueError:
            collector.add(
                f"{path}.reference_difficulty",
                "INVALID_DIFFICULTY",
                "参考难度只能是基础、提高或综合",
            )
    else:
        collector.add(
            f"{path}.reference_difficulty",
            "INVALID_DIFFICULTY",
            "参考难度格式无效",
        )

    bloom_levels: tuple[BloomLevel, ...] | None = None
    raw_blooms = data.get("bloom_levels")
    if isinstance(raw_blooms, (list, tuple)):
        try:
            bloom_levels = canonical_bloom_levels(raw_blooms)
        except InvalidKnowledgeValue as error:
            collector.add(f"{path}.bloom_levels", "INVALID_BLOOM", error.message)
    else:
        collector.add(f"{path}.bloom_levels", "INVALID_BLOOM", "认知层次必须是数组")
    order = _order(collector, data.get("sort_order"), f"{path}.sort_order")
    if None in (code, name, difficulty, bloom_levels):
        return None
    assert code is not None and name is not None
    assert difficulty is not None and bloom_levels is not None
    return ImportKnowledgePoint(code, name, description, difficulty, bloom_levels, order)


def normalize_import_mapping(payload: object, format: ImportFormat) -> KnowledgeImportDocument:
    collector = _Collector()
    if not isinstance(payload, Mapping):
        collector.add("$", "INVALID_DOCUMENT", "导入根节点必须是对象")
        raise KnowledgeImportValidationError(collector.issues)
    root = dict(payload)
    collector.keys(
        root,
        "$",
        required={"course", "chapters", "relations"},
    )

    raw_course = root.get("course")
    course_code: str | None = None
    course_name: str | None = None
    course_description: str | None = None
    if isinstance(raw_course, Mapping):
        course = dict(raw_course)
        collector.keys(
            course,
            "course",
            required={"code", "name"},
            optional={"description"},
        )
        course_code = _code(collector, course.get("code"), "course.code")
        course_name = _text(collector, course.get("name"), "course.name", name=True)
        course_description = _text(
            collector,
            course.get("description"),
            "course.description",
            name=False,
        )
    else:
        collector.add("course", "MISSING_FIELD", "缺少课程信息")

    chapters: list[ImportChapter] = []
    seen_chapters: set[str] = set()
    seen_points: set[str] = set()
    raw_chapters = root.get("chapters")
    if not isinstance(raw_chapters, list) or not raw_chapters:
        collector.add("chapters", "MISSING_FIELD", "至少需要一个章节")
        raw_chapters = []
    for chapter_index, raw_chapter in enumerate(raw_chapters):
        path = f"chapters[{chapter_index}]"
        if not isinstance(raw_chapter, Mapping):
            collector.add(path, "INVALID_VALUE", "章节必须是对象")
            continue
        chapter_data = dict(raw_chapter)
        collector.keys(
            chapter_data,
            path,
            required={"code", "name", "sort_order", "knowledge_points"},
            optional={"description"},
        )
        chapter_code = _code(collector, chapter_data.get("code"), f"{path}.code")
        chapter_name = _text(collector, chapter_data.get("name"), f"{path}.name", name=True)
        chapter_description = _text(
            collector,
            chapter_data.get("description"),
            f"{path}.description",
            name=False,
        )
        chapter_order = _order(collector, chapter_data.get("sort_order"), f"{path}.sort_order")
        if chapter_code is not None:
            if chapter_code in seen_chapters:
                collector.add(f"{path}.code", "DUPLICATE_CODE", "章节编码重复")
            seen_chapters.add(chapter_code)

        raw_points = chapter_data.get("knowledge_points")
        points: list[ImportKnowledgePoint] = []
        if not isinstance(raw_points, list) or not raw_points:
            collector.add(
                f"{path}.knowledge_points",
                "MISSING_FIELD",
                "每个章节至少需要一个考点",
            )
            raw_points = []
        for point_index, raw_point in enumerate(raw_points):
            point = _point(
                collector,
                raw_point,
                f"{path}.knowledge_points[{point_index}]",
            )
            if point is not None:
                if point.code in seen_points:
                    collector.add(
                        f"{path}.knowledge_points[{point_index}].code",
                        "DUPLICATE_CODE",
                        "考点编码在课程内重复",
                    )
                seen_points.add(point.code)
                points.append(point)
        if chapter_code is not None and chapter_name is not None:
            chapters.append(
                ImportChapter(
                    chapter_code,
                    chapter_name,
                    chapter_description,
                    chapter_order,
                    tuple(points),
                )
            )

    relations: list[ImportRelation] = []
    seen_relations: set[tuple[str, str]] = set()
    raw_relations = root.get("relations")
    if not isinstance(raw_relations, list):
        collector.add("relations", "MISSING_FIELD", "关系字段必须是数组")
        raw_relations = []
    for relation_index, raw_relation in enumerate(raw_relations):
        path = f"relations[{relation_index}]"
        if not isinstance(raw_relation, Mapping):
            collector.add(path, "INVALID_VALUE", "关系必须是对象")
            continue
        relation_data = dict(raw_relation)
        collector.keys(
            relation_data,
            path,
            required={
                "prerequisite_code",
                "knowledge_point_code",
                "strength",
            },
        )
        prerequisite = _code(
            collector,
            relation_data.get("prerequisite_code"),
            f"{path}.prerequisite_code",
        )
        dependent = _code(
            collector,
            relation_data.get("knowledge_point_code"),
            f"{path}.knowledge_point_code",
        )
        strength: Decimal | None = None
        raw_strength = relation_data.get("strength")
        try:
            strength = validate_strength(Decimal(str(raw_strength)))
        except (InvalidOperation, InvalidKnowledgeValue):
            collector.add(
                f"{path}.strength",
                "INVALID_STRENGTH",
                "关系强度必须在 0.01 到 1.00 之间且最多两位小数",
            )
        if prerequisite is not None and prerequisite not in seen_points:
            collector.add(
                f"{path}.prerequisite_code",
                "UNKNOWN_KNOWLEDGE_POINT",
                "前置考点不存在",
            )
        if dependent is not None and dependent not in seen_points:
            collector.add(
                f"{path}.knowledge_point_code",
                "UNKNOWN_KNOWLEDGE_POINT",
                "后继考点不存在",
            )
        if prerequisite is not None and dependent is not None:
            if prerequisite == dependent:
                collector.add(
                    path,
                    "CYCLE_DETECTED",
                    "考点不能依赖自身",
                )
            pair = (prerequisite, dependent)
            if pair in seen_relations:
                collector.add(path, "DUPLICATE_RELATION", "前置关系重复")
            seen_relations.add(pair)
            if strength is not None and prerequisite in seen_points and dependent in seen_points:
                relations.append(ImportRelation(prerequisite, dependent, strength))

    cycle = find_cycle(
        (relation.prerequisite_code, relation.knowledge_point_code) for relation in relations
    )
    if cycle is not None:
        collector.add(
            "relations",
            "CYCLE_DETECTED",
            f"前置关系形成环：{' → '.join(cycle)}",
        )
    if collector.issues:
        raise KnowledgeImportValidationError(collector.issues)
    assert course_code is not None and course_name is not None
    return KnowledgeImportDocument(
        course_code=course_code,
        course_name=course_name,
        course_description=course_description,
        chapters=tuple(chapters),
        relations=tuple(relations),
    )
