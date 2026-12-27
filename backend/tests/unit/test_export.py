from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.domain.export import (
    ExportFormat,
    ExportKind,
    ExportSnapshotInvalid,
    ExportSource,
    build_export_filename,
    build_export_view,
    build_item_snapshot,
    export_storage_key,
    format_answer_text,
    format_difficulty_counts,
    format_ratio_mix,
    normalize_formats,
    normalize_source,
    parse_export_snapshot,
    sanitize_export_text,
)


def _item(
    *,
    seq: int,
    question_type: str = "single_choice",
    difficulty: str = "basic",
    paper_source: str | None = "preset",
):
    options: list[dict[str, str]] = []
    answer: dict[str, object]
    if question_type in ("single_choice", "multiple_choice"):
        options = [
            {"key": "A", "text": "正确选项"},
            {"key": "B", "text": "干扰选项"},
            {"key": "C", "text": "另一选项"},
        ]
        answer = {
            "correct_keys": ["A"] if question_type == "single_choice" else ["A", "C"]
        }
    elif question_type == "judge":
        answer = {"judge_value": True}
    else:
        answer = {"blank_answers": [["答案一", "等价答案"], ["答案二"]]}
    return build_item_snapshot(
        seq=seq,
        question_id=uuid4(),
        paper_source=paper_source,
        question_type=question_type,
        stem=f"第 {seq} 题题干 <class 'int'> & \"引号\"",
        options=options,
        answer=answer,
        analysis="解析文本",
        difficulty=difficulty,
        bloom_level="understand",
        knowledge_point_codes=["loops.for", "loops.for", "loops.while"],
        primary_knowledge_point_code="loops.for",
    )


def _snapshot(items=None):
    return parse_export_snapshot(
        {
            "title": "循环结构专项",
            "subject_name": "Python 程序设计",
            "source": "preset_paper",
            "source_id": str(uuid4()),
            "replaced_count": 1,
            "difficulty_mix": "基础 100% / 提高 0% / 综合 0%",
            "items": [item.to_dict() for item in (items or [_item(seq=1)])],
        }
    )


def test_normalize_formats_and_source() -> None:
    assert normalize_formats(None) == (ExportFormat.DOCX, ExportFormat.PDF)
    assert normalize_formats(["pdf", "docx", "pdf"]) == (
        ExportFormat.DOCX,
        ExportFormat.PDF,
    )
    assert normalize_formats(["pdf"]) == (ExportFormat.PDF,)
    with pytest.raises(ValueError):
        normalize_formats([])
    with pytest.raises(ValueError):
        normalize_formats(["html"])
    assert normalize_source("exercise") is ExportSource.EXERCISE
    with pytest.raises(ValueError):
        normalize_source("other")


def test_answer_text_for_all_objective_types() -> None:
    single = _item(seq=1)
    multiple = _item(seq=2, question_type="multiple_choice")
    judge = _item(seq=3, question_type="judge")
    fill = _item(seq=4, question_type="fill_blank")
    code = _item(seq=5, question_type="code_fill")
    assert format_answer_text(single) == "A"
    assert format_answer_text(multiple) == "A、C"
    assert format_answer_text(judge) == "正确"
    assert format_answer_text(fill) == "第 1 空：答案一 / 等价答案；第 2 空：答案二"
    assert format_answer_text(code) == "第 1 空：答案一 / 等价答案；第 2 空：答案二"
    judge_false = build_item_snapshot(
        seq=1,
        question_id=uuid4(),
        paper_source=None,
        question_type="judge",
        stem="判断",
        options=[],
        answer={"judge_value": False},
        analysis="解析",
        difficulty="basic",
        bloom_level="remember",
        knowledge_point_codes=["kp"],
        primary_knowledge_point_code="kp",
    )
    assert format_answer_text(judge_false) == "错误"


def test_view_question_hides_answers_and_answer_keeps_them() -> None:
    snapshot = _snapshot([_item(seq=2, difficulty="advanced"), _item(seq=1)])
    question = build_export_view(snapshot, ExportKind.QUESTION, "2026-12-24")
    answer = build_export_view(snapshot, ExportKind.ANSWER, "2026-12-24")
    assert [item.index for item in question.items] == [1, 2]
    assert all(item.answer_text is None for item in question.items)
    assert all(item.analysis is None for item in question.items)
    assert all(item.kp_codes == () for item in question.items)
    assert question.items[0].source_label == "预置题"
    assert question.items[0].kp_codes == ()
    assert question.meta.is_answer is False
    assert answer.meta.is_answer is True
    assert answer.items[0].answer_text == "A"
    assert answer.items[0].analysis == "解析文本"
    assert answer.items[0].kp_codes == ("loops.for", "loops.while")
    assert answer.items[1].difficulty_label == "综合"


def test_parse_snapshot_round_trip_and_validation_errors() -> None:
    snapshot = _snapshot()
    parsed = parse_export_snapshot(snapshot.to_dict())
    assert parsed.title == "循环结构专项"
    assert parsed.replaced_count == 1
    assert parsed.items[0].knowledge_point_codes == ("loops.for", "loops.while")
    with pytest.raises(ExportSnapshotInvalid):
        parse_export_snapshot({**snapshot.to_dict(), "items": []})
    with pytest.raises(ExportSnapshotInvalid):
        build_item_snapshot(
            seq=1,
            question_id=uuid4(),
            paper_source=None,
            question_type="short_answer",
            stem="简答",
            options=[],
            answer={"reference_points": ["要点"]},
            analysis="解析",
            difficulty="basic",
            bloom_level="understand",
            knowledge_point_codes=["kp"],
            primary_knowledge_point_code="kp",
        )
    with pytest.raises(ExportSnapshotInvalid):
        build_item_snapshot(
            seq=1,
            question_id=uuid4(),
            paper_source=None,
            question_type="single_choice",
            stem="题干",
            options=[{"key": "A", "text": "一"}, {"key": "B", "text": "二"}],
            answer={"correct_keys": ["Z"]},
            analysis="解析",
            difficulty="basic",
            bloom_level="understand",
            knowledge_point_codes=["kp"],
            primary_knowledge_point_code="kp",
        )
    with pytest.raises(ExportSnapshotInvalid):
        build_item_snapshot(
            seq=1,
            question_id=uuid4(),
            paper_source=None,
            question_type="judge",
            stem="判断",
            options=[],
            answer={"judge_value": "true"},
            analysis="解析",
            difficulty="basic",
            bloom_level="understand",
            knowledge_point_codes=["kp"],
            primary_knowledge_point_code="kp",
        )


def test_sanitize_text_filename_and_helpers() -> None:
    assert sanitize_export_text("a\u0000b\r\nc\td") == "ab\nc\td"
    assert (
        format_ratio_mix({"basic": 50, "intermediate": 35, "advanced": 15})
        == "基础 50% / 提高 35% / 综合 15%"
    )
    assert (
        format_difficulty_counts({"basic": 2, "advanced": 1})
        == "基础 2 题 / 提高 0 题 / 综合 1 题"
    )
    workbook_id = uuid4()
    user_id = uuid4()
    assert (
        export_storage_key(
            user_id=user_id,
            workbook_id=workbook_id,
            kind=ExportKind.QUESTION,
            fmt=ExportFormat.DOCX,
        )
        == f"exports/{user_id}/{workbook_id}/question.docx"
    )
    filename = build_export_filename(
        kind=ExportKind.ANSWER,
        subject_name='Python/程序:设计?"<>*',
        export_date="2026-12-24",
        workbook_id=workbook_id,
        fmt=ExportFormat.PDF,
    )
    assert filename == f"答案卷_Python_程序_设计_{'2026-12-24'}_{workbook_id.hex[:8]}.pdf"
    long_name = build_export_filename(
        kind=ExportKind.QUESTION,
        subject_name="课" * 80,
        export_date=datetime(2026, 12, 24, tzinfo=UTC).strftime("%Y-%m-%d"),
        workbook_id=workbook_id,
        fmt=ExportFormat.DOCX,
    )
    assert len(long_name.split("_")[1]) == 40

def test_judge_snapshot_accepts_standard_options() -> None:
    for keys in (["正确", "错误"], ["T", "F"]):
        item = build_item_snapshot(
            seq=1,
            question_id=uuid4(),
            paper_source=None,
            question_type="judge",
            stem="判断下列说法。",
            options=[
                {"key": keys[0], "text": keys[0]},
                {"key": keys[1], "text": keys[1]},
            ],
            answer={"judge_value": True},
            analysis="解析",
            difficulty="basic",
            bloom_level="remember",
            knowledge_point_codes=["kp"],
            primary_knowledge_point_code="kp",
        )
        assert [option.key for option in item.options] == keys
        assert format_answer_text(item) == "正确"
    with pytest.raises(ExportSnapshotInvalid):
        build_item_snapshot(
            seq=1,
            question_id=uuid4(),
            paper_source=None,
            question_type="judge",
            stem="判断",
            options=[{"key": "A", "text": "甲"}, {"key": "B", "text": "乙"}],
            answer={"judge_value": True},
            analysis="解析",
            difficulty="basic",
            bloom_level="remember",
            knowledge_point_codes=["kp"],
            primary_knowledge_point_code="kp",
        )


SHORT_POINTS = ["break 结束整个循环", "continue 跳过本次循环剩余语句", "区分二者适用场景"]
CODING_ANSWER = "def sum_even(nums):\n    return sum(n for n in nums if n % 2 == 0)"


def _reference_item(
    *,
    seq: int,
    question_type: str = "short_answer",
    points: list[str] | None = None,
    reference_answer: str | None = None,
):
    return build_item_snapshot(
        seq=seq,
        question_id=uuid4(),
        paper_source=None,
        question_type=question_type,
        stem="参考评分题题干",
        options=[],
        answer={
            "reference_points": points if points is not None else SHORT_POINTS,
            "reference_answer": (
                reference_answer
                if reference_answer is not None
                else (CODING_ANSWER if question_type == "coding" else "简答题完整参考答案")
            ),
        },
        analysis="解析文本",
        difficulty="basic",
        bloom_level="understand",
        knowledge_point_codes=["loops.break"],
        primary_knowledge_point_code="loops.break",
    )


def test_reference_items_validate_snapshot_and_format_answer() -> None:
    short = _reference_item(seq=1)
    coding = _reference_item(seq=2, question_type="coding")
    assert short.type == "short_answer"
    assert coding.type == "coding"
    assert format_answer_text(short) == "简答题完整参考答案"
    assert format_answer_text(coding) == CODING_ANSWER


def test_reference_items_reject_incomplete_answers() -> None:
    base = _reference_item(seq=1)
    for points, reference_answer, message in (
        (["只有一条", "两条"], None, "三到五条"),
        (["一", "二", "三", "四", "五", "六"], None, "三到五条"),
        (["重复", "重复", "重复"], None, "三到五条"),
        (SHORT_POINTS, "   ", "参考答案"),
    ):
        with pytest.raises(ExportSnapshotInvalid, match=message):
            _reference_item(seq=1, points=points, reference_answer=reference_answer)
    with pytest.raises(ExportSnapshotInvalid, match="参考答案文本过长"):
        _reference_item(seq=1, reference_answer="答" * 6001)
    assert base.answer["reference_points"] == SHORT_POINTS


def test_reference_items_build_export_views() -> None:
    snapshot = parse_export_snapshot(
        {
            "title": "主观题专项",
            "subject_name": "Python 程序设计",
            "source": "preset_paper",
            "source_id": str(uuid4()),
            "replaced_count": 0,
            "difficulty_mix": "基础 100% / 提高 0% / 综合 0%",
            "items": [
                _item(seq=1).to_dict(),
                _reference_item(seq=2).to_dict(),
                _reference_item(seq=3, question_type="coding").to_dict(),
            ],
        }
    )
    answer_view = build_export_view(snapshot, ExportKind.ANSWER, "2026-12-27")
    objective, short, coding = answer_view.items
    assert objective.is_reference is False
    assert objective.answer_text == "A"
    assert short.is_reference is True
    assert short.is_code is False
    assert short.is_code_answer is False
    assert short.answer_text is None
    assert short.reference_points == tuple(SHORT_POINTS)
    assert short.reference_answer == "简答题完整参考答案"
    assert coding.is_reference is True
    assert coding.is_code is True
    assert coding.is_code_answer is True
    assert coding.answer_text is None
    assert coding.reference_answer == CODING_ANSWER
    assert short.type_label == "简答题"
    assert coding.type_label == "代码编写题"

    question_view = build_export_view(snapshot, ExportKind.QUESTION, "2026-12-27")
    assert all(item.answer_text is None for item in question_view.items)
    assert question_view.items[1].reference_points == ()
    assert question_view.items[1].reference_answer is None
