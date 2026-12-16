from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from app.application.knowledge_import import (
    ImportFormat,
    ImportIssue,
    KnowledgeImportValidationError,
)
from app.infrastructure.knowledge_formats import parse_knowledge_import

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "knowledge"


@pytest.mark.parametrize(
    ("filename", "format"),
    [
        ("python-course.json", ImportFormat.JSON),
        ("python-course.yaml", ImportFormat.YAML),
        ("python-course.csv", ImportFormat.CSV),
    ],
)
def test_supported_formats_normalize_to_the_same_document(
    filename: str,
    format: ImportFormat,
) -> None:
    document = parse_knowledge_import((FIXTURES / filename).read_bytes(), format)
    assert document.course_code == "python-programming"
    assert document.course_name == "Python 程序设计"
    assert len(document.chapters) == 2
    assert sum(len(chapter.knowledge_points) for chapter in document.chapters) == 4
    assert document.relations[0].strength == Decimal("0.70")
    assert document.relations[2].prerequisite_code == "loops.for"


def test_preview_counts_are_format_neutral() -> None:
    document = parse_knowledge_import(
        (FIXTURES / "python-course.json").read_bytes(), ImportFormat.JSON
    )
    assert document.counts() == {
        "chapters": 2,
        "knowledge_points": 4,
        "relations": 3,
    }


@pytest.mark.parametrize(
    ("content", "format", "expected_code"),
    [
        (b"", ImportFormat.JSON, "EMPTY_DOCUMENT"),
        (b"{bad", ImportFormat.JSON, "INVALID_FORMAT"),
        (b"course: [", ImportFormat.YAML, "INVALID_FORMAT"),
        (b"wrong,header\n1,2", ImportFormat.CSV, "INVALID_COLUMNS"),
        (b"\xff\xfe", ImportFormat.JSON, "INVALID_ENCODING"),
    ],
)
def test_malformed_inputs_return_safe_issues(
    content: bytes,
    format: ImportFormat,
    expected_code: str,
) -> None:
    with pytest.raises(KnowledgeImportValidationError) as raised:
        parse_knowledge_import(content, format)
    assert raised.value.issues[0].code == expected_code
    assert isinstance(raised.value.issues[0], ImportIssue)
    assert str(content[:20]) not in raised.value.issues[0].message


def test_invalid_tree_values_duplicates_and_cycles_are_reported_together() -> None:
    content = (
        (FIXTURES / "python-course.json")
        .read_text(encoding="utf-8")
        .replace('"strength": "0.80"', '"strength": "0.855"')
        .replace('"code": "loops.break"', '"code": "basics.variables"')
        .replace(
            '"prerequisite_code": "loops.for"',
            '"prerequisite_code": "loops.break"',
        )
    ).encode()
    with pytest.raises(KnowledgeImportValidationError) as raised:
        parse_knowledge_import(content, ImportFormat.JSON)
    codes = {issue.code for issue in raised.value.issues}
    assert "DUPLICATE_CODE" in codes
    assert "INVALID_STRENGTH" in codes
    assert "UNKNOWN_KNOWLEDGE_POINT" in codes
    assert all(issue.path for issue in raised.value.issues)
