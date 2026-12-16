"""JSON、YAML 与 CSV 知识体系格式适配器。"""

from __future__ import annotations

import csv
import io
import json

import yaml

from app.application.knowledge_import import (
    MAX_IMPORT_BYTES,
    ImportFormat,
    ImportIssue,
    KnowledgeImportDocument,
    KnowledgeImportValidationError,
    normalize_import_mapping,
)

CSV_COLUMNS = [
    "record_type",
    "course_code",
    "course_name",
    "course_description",
    "chapter_code",
    "chapter_name",
    "chapter_description",
    "chapter_sort_order",
    "kp_code",
    "kp_name",
    "kp_description",
    "reference_difficulty",
    "bloom_levels",
    "kp_sort_order",
    "prerequisite_kp_code",
    "strength",
]


def _optional(value: str | None) -> str | None:
    return value if value not in (None, "") else None


def _csv_payload(text: str) -> object:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames != CSV_COLUMNS:
        raise KnowledgeImportValidationError(
            [
                ImportIssue(
                    "row 1",
                    "INVALID_COLUMNS",
                    "CSV 表头必须与模板完全一致",
                )
            ]
        )
    course_rows: list[dict[str, str]] = []
    chapter_rows: list[dict[str, object]] = []
    chapters_by_code: dict[str, dict[str, object]] = {}
    relation_rows: list[dict[str, str]] = []
    issues: list[ImportIssue] = []
    try:
        for row_number, row in enumerate(reader, start=2):
            if None in row or any(value is None for value in row.values()):
                issues.append(
                    ImportIssue(
                        f"row {row_number}",
                        "INVALID_COLUMNS",
                        "该行列数与表头不一致",
                    )
                )
                continue
            clean = {key: str(value) for key, value in row.items()}
            record_type = clean["record_type"]
            if record_type == "course":
                course_rows.append(clean)
            elif record_type == "chapter":
                chapter: dict[str, object] = {
                    "code": clean["chapter_code"],
                    "name": clean["chapter_name"],
                    "description": _optional(clean["chapter_description"]),
                    "sort_order": clean["chapter_sort_order"],
                    "knowledge_points": [],
                }
                chapter_rows.append(chapter)
                chapters_by_code.setdefault(clean["chapter_code"], chapter)
            elif record_type == "knowledge_point":
                chapter_code = clean["chapter_code"]
                point_chapter = chapters_by_code.get(chapter_code)
                if point_chapter is None:
                    created_chapter: dict[str, object] = {
                        "code": chapter_code,
                        "name": "",
                        "description": None,
                        "sort_order": 0,
                        "knowledge_points": [],
                    }
                    chapter_rows.append(created_chapter)
                    chapters_by_code[chapter_code] = created_chapter
                    point_chapter = created_chapter
                points = point_chapter["knowledge_points"]
                assert isinstance(points, list)
                points.append(
                    {
                        "code": clean["kp_code"],
                        "name": clean["kp_name"],
                        "description": _optional(clean["kp_description"]),
                        "reference_difficulty": clean["reference_difficulty"],
                        "bloom_levels": [
                            value for value in clean["bloom_levels"].split(";") if value
                        ],
                        "sort_order": clean["kp_sort_order"],
                    }
                )
            elif record_type == "relation":
                relation_rows.append(clean)
            else:
                issues.append(
                    ImportIssue(
                        f"row {row_number}.record_type",
                        "INVALID_RECORD_TYPE",
                        "记录类型不受支持",
                    )
                )
    except csv.Error as error:
        raise KnowledgeImportValidationError(
            [ImportIssue("csv", "INVALID_FORMAT", "CSV 格式无效")]
        ) from error
    if issues:
        raise KnowledgeImportValidationError(issues)
    if len(course_rows) != 1:
        raise KnowledgeImportValidationError(
            [
                ImportIssue(
                    "course",
                    "MISSING_FIELD" if not course_rows else "DUPLICATE_COURSE",
                    "CSV 必须且只能包含一条课程记录",
                )
            ]
        )
    course_row = course_rows[0]
    return {
        "course": {
            "code": course_row["course_code"],
            "name": course_row["course_name"],
            "description": _optional(course_row["course_description"]),
        },
        "chapters": chapter_rows,
        "relations": [
            {
                "prerequisite_code": row["prerequisite_kp_code"],
                "knowledge_point_code": row["kp_code"],
                "strength": row["strength"],
            }
            for row in relation_rows
        ],
    }


class CourseImportParser:
    def parse(self, content: bytes, format: ImportFormat) -> KnowledgeImportDocument:
        if len(content) > MAX_IMPORT_BYTES:
            raise KnowledgeImportValidationError(
                [ImportIssue("file", "FILE_TOO_LARGE", "导入文件不能超过 1 MiB")]
            )
        if not content:
            raise KnowledgeImportValidationError(
                [ImportIssue("file", "EMPTY_DOCUMENT", "导入文件为空")]
            )
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise KnowledgeImportValidationError(
                [ImportIssue("file", "INVALID_ENCODING", "文件必须使用 UTF-8 编码")]
            ) from error

        payload: object
        try:
            if format is ImportFormat.JSON:
                payload = json.loads(text)
            elif format is ImportFormat.YAML:
                payload = yaml.safe_load(text)
            else:
                payload = _csv_payload(text)
        except KnowledgeImportValidationError:
            raise
        except (json.JSONDecodeError, yaml.YAMLError) as error:
            raise KnowledgeImportValidationError(
                [ImportIssue("file", "INVALID_FORMAT", "文件语法无效")]
            ) from error
        return normalize_import_mapping(payload, format)


def parse_knowledge_import(content: bytes, format: ImportFormat) -> KnowledgeImportDocument:
    return CourseImportParser().parse(content, format)
