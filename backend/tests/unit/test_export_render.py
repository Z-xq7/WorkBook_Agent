from __future__ import annotations

import io
import subprocess
import threading
import time
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import fitz
import pytest
from docx import Document

from app.domain.export import (
    ExportFormat,
    ExportKind,
    ExportSnapshot,
    build_export_view,
    build_item_snapshot,
)
from app.infrastructure.export import pdf_renderer as pdf_renderer_module
from app.infrastructure.export.docx_renderer import render_docx
from app.infrastructure.export.html_renderer import render_html
from app.infrastructure.export.pdf_renderer import (
    ChromiumPdfRenderer,
    WeasyPrintPdfRenderer,
    create_pdf_renderer,
)
from app.infrastructure.export.validation import (
    ExportRenderFailed,
    validate_rendered_export,
)


def _snapshot() -> ExportSnapshot:
    code_stem = "def solve(n):\n" + "\n".join(
        f"    total += {index}" for index in range(1, 41)
    ) + "\n    return total"
    items = [
        build_item_snapshot(
            seq=1,
            question_id=uuid4(),
            paper_source="preset",
            question_type="single_choice",
            stem="下列哪一项 <class 'int'> & \"引号\" 正确？",
            options=[{"key": "A", "text": "正确 <b>选项</b>"}, {"key": "B", "text": "错误"}],
            answer={"correct_keys": ["A"]},
            analysis="含 <tag> 与 &",
            difficulty="basic",
            bloom_level="understand",
            knowledge_point_codes=["loops.for"],
            primary_knowledge_point_code="loops.for",
        ),
        build_item_snapshot(
            seq=2,
            question_id=uuid4(),
            paper_source="personal_weak",
            question_type="multiple_choice",
            stem="选择所有正确项",
            options=[
                {"key": "A", "text": "甲"},
                {"key": "B", "text": "乙"},
                {"key": "C", "text": "丙"},
            ],
            answer={"correct_keys": ["A", "C"]},
            analysis="多选解析",
            difficulty="intermediate",
            bloom_level="apply",
            knowledge_point_codes=["loops.while"],
            primary_knowledge_point_code="loops.while",
        ),
        build_item_snapshot(
            seq=3,
            question_id=uuid4(),
            paper_source=None,
            question_type="judge",
            stem="判断下列说法。",
            options=[],
            answer={"judge_value": False},
            analysis="判断解析",
            difficulty="basic",
            bloom_level="remember",
            knowledge_point_codes=["loops.for"],
            primary_knowledge_point_code="loops.for",
        ),
        build_item_snapshot(
            seq=4,
            question_id=uuid4(),
            paper_source=None,
            question_type="fill_blank",
            stem="填空：循环变量初始化为 ____。",
            options=[],
            answer={"blank_answers": [["0", "零"], ["1"]]},
            analysis="填空解析",
            difficulty="intermediate",
            bloom_level="apply",
            knowledge_point_codes=["loops.for"],
            primary_knowledge_point_code="loops.for",
        ),
        build_item_snapshot(
            seq=5,
            question_id=uuid4(),
            paper_source="preset",
            question_type="code_fill",
            stem=code_stem,
            options=[],
            answer={"blank_answers": [["range(1, n + 1)"]]},
            analysis="代码解析",
            difficulty="advanced",
            bloom_level="analyze",
            knowledge_point_codes=["loops.for"],
            primary_knowledge_point_code="loops.for",
        ),
    ]
    return ExportSnapshot(
        title="循环结构综合练习",
        subject_name="Python 程序设计",
        source="preset_paper",
        source_id=uuid4(),
        replaced_count=0,
        difficulty_mix="基础 40% / 提高 40% / 综合 20%",
        items=tuple(items),
    )


def test_html_escapes_text_and_separates_question_and_answer() -> None:
    view = build_export_view(_snapshot(), ExportKind.QUESTION, "2026-12-24")
    html = render_html(view)
    assert "&lt;class &#39;int&#39;&gt;" in html or "&lt;class 'int'&gt;" in html
    assert "&lt;b&gt;选项&lt;/b&gt;" in html
    assert "<b>选项</b>" not in html
    assert "答案：" not in html
    assert "解析：" not in html
    assert "考点：" not in html
    assert "@page" in html
    assert "break-inside: avoid" in html
    assert "break-after: avoid" in html
    assert "第 1 题" in html and "第 5 题" in html
    assert "预置题" in html and "个人薄弱题" in html
    assert "return total" in html
    assert 'class="code"' in html

    answer_view = build_export_view(_snapshot(), ExportKind.ANSWER, "2026-12-24")
    answer_html = render_html(answer_view)
    assert "答案：" in answer_html
    assert "解析：" in answer_html
    assert "考点：" in answer_html
    assert "AI 生成，仅供练习参考" in answer_html


def test_docx_structure_and_markers() -> None:
    snapshot = _snapshot()
    question_view = build_export_view(snapshot, ExportKind.QUESTION, "2026-12-24")
    question_data = render_docx(question_view)
    validate_rendered_export(
        ExportKind.QUESTION, ExportFormat.DOCX, question_data, question_view
    )
    question_doc = Document(io.BytesIO(question_data))
    assert len(question_doc.tables) == 6
    assert question_doc.core_properties.title == ""
    all_runs = [
        run
        for table in question_doc.tables
        for row in table.rows
        for cell in row.cells
        for paragraph in cell.paragraphs
        for run in paragraph.runs
    ]
    assert any(run.font.name == "Consolas" for run in all_runs)
    question_text = "\n".join(
        paragraph.text
        for table in question_doc.tables
        for row in table.rows
        for cell in row.cells
        for paragraph in cell.paragraphs
    )
    assert "total += 40" in question_text
    assert "return total" in question_text
    assert any("cantSplit" in table.rows[0]._tr.xml for table in question_doc.tables[1:])
    assert "PAGE" in question_doc.sections[0].footer.paragraphs[0]._p.xml
    assert "NUMPAGES" in question_doc.sections[0].footer.paragraphs[0]._p.xml

    answer_view = build_export_view(snapshot, ExportKind.ANSWER, "2026-12-24")
    answer_data = render_docx(answer_view)
    validate_rendered_export(
        ExportKind.ANSWER, ExportFormat.DOCX, answer_data, answer_view
    )
    answer_doc = Document(io.BytesIO(answer_data))
    answer_text = "\n".join(
        paragraph.text
        for table in answer_doc.tables
        for row in table.rows
        for cell in row.cells
        for paragraph in cell.paragraphs
    )
    assert answer_text.count("答案：") == 5
    assert answer_text.count("解析：") == 5
    assert answer_text.count("考点：") == 5
    assert "A、C" in answer_text
    assert "第 1 空：0 / 零；第 2 空：1" in answer_text
    assert "false" not in answer_text.lower() or "错误" in answer_text


def test_pdf_renderer_and_validation_when_chromium_available() -> None:
    renderer = ChromiumPdfRenderer()
    if not renderer.available():
        pytest.skip("本机没有可用的 Chromium/Edge")
    snapshot = _snapshot()
    question_view = build_export_view(snapshot, ExportKind.QUESTION, "2026-12-24")
    question_html = render_html(question_view)
    question_pdf = renderer.render(question_html)
    validate_rendered_export(
        ExportKind.QUESTION, ExportFormat.PDF, question_pdf, question_view
    )
    document = fitz.open(stream=question_pdf, filetype="pdf")
    try:
        assert document.page_count >= 1
        text = "\n".join(page.get_text() for page in document)
        assert "循环结构综合练习" in text
        assert "第 1 题" in text and "第 5 题" in text
        assert "答案：" not in text
        assert "return total" in text
        assert "AI 生成，仅供练习参考" in text
    finally:
        document.close()

    answer_view = build_export_view(snapshot, ExportKind.ANSWER, "2026-12-24")
    answer_pdf = renderer.render(render_html(answer_view))
    validate_rendered_export(
        ExportKind.ANSWER, ExportFormat.PDF, answer_pdf, answer_view
    )
    answer_doc = fitz.open(stream=answer_pdf, filetype="pdf")
    try:
        answer_text = "\n".join(page.get_text() for page in answer_doc)
        assert answer_text.count("答案：") >= 5
        assert "A、C" in answer_text
    finally:
        answer_doc.close()


def test_validation_rejects_bad_or_leaking_outputs() -> None:
    snapshot = _snapshot()
    question_view = build_export_view(snapshot, ExportKind.QUESTION, "2026-12-24")
    answer_view = build_export_view(snapshot, ExportKind.ANSWER, "2026-12-24")
    with pytest.raises(ExportRenderFailed):
        validate_rendered_export(
            ExportKind.QUESTION, ExportFormat.DOCX, b"not-a-zip", question_view
        )
    with pytest.raises(ExportRenderFailed):
        validate_rendered_export(
            ExportKind.QUESTION, ExportFormat.PDF, b"", question_view
        )
    # 将答案卷内容冒充题目卷，必须因泄露答案而失败。
    answer_docx = render_docx(answer_view)
    with pytest.raises(ExportRenderFailed):
        validate_rendered_export(
            ExportKind.QUESTION, ExportFormat.DOCX, answer_docx, question_view
        )
    # 页脚/标题等缺字也能被校验器发现。
    broken = Document()
    broken.add_paragraph(snapshot.title)
    buffer = io.BytesIO()
    broken.save(buffer)
    with pytest.raises(ExportRenderFailed):
        validate_rendered_export(
            ExportKind.QUESTION, ExportFormat.DOCX, buffer.getvalue(), question_view
        )

def test_pdf_renderer_factory_prefers_weasyprint_then_chromium(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = type("FakeSettings", (), {"export_browser_path": None})()
    monkeypatch.setattr(WeasyPrintPdfRenderer, "available", lambda self: True)
    monkeypatch.setattr(ChromiumPdfRenderer, "available", lambda self: True)
    assert isinstance(create_pdf_renderer(settings), WeasyPrintPdfRenderer)  # type: ignore[arg-type]

    monkeypatch.setattr(WeasyPrintPdfRenderer, "available", lambda self: False)
    assert isinstance(create_pdf_renderer(settings), ChromiumPdfRenderer)  # type: ignore[arg-type]

    monkeypatch.setattr(ChromiumPdfRenderer, "available", lambda self: False)
    assert create_pdf_renderer(settings) is None  # type: ignore[arg-type]

def test_pdf_validation_handles_wrapped_long_title() -> None:
    renderer = ChromiumPdfRenderer()
    if not renderer.available():
        pytest.skip("本机没有可用的 Chromium/Edge")
    snapshot = replace(
        _snapshot(),
        title="Python 循环结构与嵌套循环综合能力强化训练专题练习册（基础提高综合分层训练专用版）",
    )
    view = build_export_view(snapshot, ExportKind.QUESTION, "2026-12-24")
    data = renderer.render(render_html(view))
    validate_rendered_export(ExportKind.QUESTION, ExportFormat.PDF, data, view)


def _print_target(command: list[str]) -> str:
    for argument in command:
        if argument.startswith("--print-to-pdf="):
            return argument.split("=", 1)[1]
    raise AssertionError("命令缺少 --print-to-pdf 参数")


def test_chromium_pdf_renderer_waits_for_delayed_pdf_write(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_browser = tmp_path / "fake-browser.exe"
    fake_browser.write_bytes(b"")
    commands: list[list[str]] = []
    threads: list[threading.Thread] = []

    def fake_run(
        self: ChromiumPdfRenderer, command: list[str], timeout: float
    ) -> None:
        commands.append(list(command))
        target = _print_target(command)

        def write_later() -> None:
            time.sleep(0.15)
            Path(target).write_bytes(b"%PDF-1.4\n%delayed\n")

        thread = threading.Thread(target=write_later, daemon=True)
        thread.start()
        threads.append(thread)

    monkeypatch.setattr(ChromiumPdfRenderer, "_run_command", fake_run)
    renderer = ChromiumPdfRenderer(
        browser_path=str(fake_browser),
        timeout_seconds=5.0,
        poll_interval=0.01,
    )
    monkeypatch.setattr(renderer, "find_browsers", lambda: [str(fake_browser)])
    content = renderer.render("<html><body>延迟写入</body></html>")
    for thread in threads:
        thread.join(timeout=5)
    assert content == b"%PDF-1.4\n%delayed\n"
    assert len(commands) == 1
    assert any(
        argument.startswith("--user-data-dir=") for argument in commands[0]
    )
    assert "--no-first-run" in commands[0]


def test_chromium_pdf_renderer_falls_back_to_next_browser(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    first = tmp_path / "first-browser.exe"
    second = tmp_path / "second-browser.exe"
    first.write_bytes(b"")
    second.write_bytes(b"")
    attempts: list[str] = []

    def fake_run(
        self: ChromiumPdfRenderer, command: list[str], timeout: float
    ) -> None:
        attempts.append(command[0])
        if command[0] == str(first):
            raise subprocess.CalledProcessError(1, command)
        Path(_print_target(command)).write_bytes(b"%PDF-1.4\n%fallback\n")

    monkeypatch.setattr(ChromiumPdfRenderer, "_run_command", fake_run)
    renderer = ChromiumPdfRenderer(
        browser_path=str(first), timeout_seconds=1.0, poll_interval=0.01
    )
    monkeypatch.setattr(renderer, "find_browsers", lambda: [str(first), str(second)])
    assert renderer.render("<html></html>") == b"%PDF-1.4\n%fallback\n"
    assert attempts == [str(first), str(second)]


def test_chromium_pdf_renderer_times_out_waiting_for_pdf(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    browser = tmp_path / "fake-browser.exe"
    browser.write_bytes(b"")
    monkeypatch.setattr(
        ChromiumPdfRenderer,
        "_run_command",
        lambda self, command, timeout: None,
    )
    renderer = ChromiumPdfRenderer(
        browser_path=str(browser),
        timeout_seconds=0.12,
        poll_interval=0.02,
    )
    monkeypatch.setattr(renderer, "find_browsers", lambda: [str(browser)])
    with pytest.raises(RuntimeError, match="PDF 渲染未生成文件"):
        renderer.render("<html></html>")


def test_chromium_pdf_renderer_survives_temp_cleanup_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    browser = tmp_path / "fake-browser.exe"
    browser.write_bytes(b"")

    def fake_run(
        self: ChromiumPdfRenderer, command: list[str], timeout: float
    ) -> None:
        Path(_print_target(command)).write_bytes(b"%PDF-1.4\n%cleanup\n")

    cleanup_flags: list[bool] = []

    def fail_rmtree(path: object, ignore_errors: bool = False) -> None:
        cleanup_flags.append(ignore_errors)
        if not ignore_errors:
            raise PermissionError("资源占用")

    monkeypatch.setattr(ChromiumPdfRenderer, "_run_command", fake_run)
    monkeypatch.setattr(pdf_renderer_module.shutil, "rmtree", fail_rmtree)
    renderer = ChromiumPdfRenderer(
        browser_path=str(browser), timeout_seconds=1.0, poll_interval=0.01
    )
    monkeypatch.setattr(renderer, "find_browsers", lambda: [str(browser)])
    assert renderer.render("<html></html>") == b"%PDF-1.4\n%cleanup\n"
    assert cleanup_flags == [True]


def _reference_snapshot() -> ExportSnapshot:
    items = [
        build_item_snapshot(
            seq=1,
            question_id=uuid4(),
            paper_source=None,
            question_type="single_choice",
            stem="客观题题干",
            options=[{"key": "A", "text": "选项 A"}, {"key": "B", "text": "选项 B"}],
            answer={"correct_keys": ["A"]},
            analysis="客观题解析",
            difficulty="basic",
            bloom_level="understand",
            knowledge_point_codes=["loops.for"],
            primary_knowledge_point_code="loops.for",
        ),
        build_item_snapshot(
            seq=2,
            question_id=uuid4(),
            paper_source=None,
            question_type="short_answer",
            stem="说明 break 与 continue 的区别。",
            options=[],
            answer={
                "reference_points": [
                    "break 结束整个循环",
                    "continue 跳过本次循环剩余语句",
                    "区分二者适用场景",
                ],
                "reference_answer": "break 结束整个循环；continue 跳过本次循环剩余语句。",
            },
            analysis="简答题解析",
            difficulty="basic",
            bloom_level="understand",
            knowledge_point_codes=["loops.break"],
            primary_knowledge_point_code="loops.break",
        ),
        build_item_snapshot(
            seq=3,
            question_id=uuid4(),
            paper_source=None,
            question_type="coding",
            stem="def sum_even(nums):\n    pass",
            options=[],
            answer={
                "reference_points": ["遍历输入列表", "筛选偶数", "返回累加和"],
                "reference_answer": (
                    "def sum_even(nums):\n"
                    "    return sum(n for n in nums if n % 2 == 0)"
                ),
            },
            analysis="代码编写题解析",
            difficulty="basic",
            bloom_level="apply",
            knowledge_point_codes=["loops.for"],
            primary_knowledge_point_code="loops.for",
        ),
    ]
    return ExportSnapshot(
        title="参考评分题专项",
        subject_name="Python 程序设计",
        source="preset_paper",
        source_id=uuid4(),
        replaced_count=0,
        difficulty_mix="基础 100% / 提高 0% / 综合 0%",
        items=tuple(items),
    )


def test_reference_questions_render_html_with_answer_space_and_answers() -> None:
    snapshot = _reference_snapshot()
    question_html = render_html(
        build_export_view(snapshot, ExportKind.QUESTION, "2026-12-27")
    )
    assert "answer-space--text" in question_html
    assert "answer-space--code" in question_html
    assert "参考答案：" not in question_html
    assert "参考代码：" not in question_html
    assert "参考要点：" not in question_html

    answer_html = render_html(
        build_export_view(snapshot, ExportKind.ANSWER, "2026-12-27")
    )
    assert "参考要点：" in answer_html
    assert 'class="reference-points"' in answer_html
    assert "参考答案：" in answer_html
    assert "参考代码：" in answer_html
    assert "break 结束整个循环" in answer_html
    assert "return sum(n for n in nums if n % 2 == 0)" in answer_html
    assert "答案：" in answer_html
    assert "简答题解析" in answer_html


def test_reference_questions_render_docx_and_pass_validation() -> None:
    snapshot = _reference_snapshot()
    question_view = build_export_view(snapshot, ExportKind.QUESTION, "2026-12-27")
    question_data = render_docx(question_view)
    validate_rendered_export(
        ExportKind.QUESTION, ExportFormat.DOCX, question_data, question_view
    )
    question_doc = Document(io.BytesIO(question_data))
    question_text = "\n".join(
        paragraph.text
        for table in question_doc.tables
        for row in table.rows
        for cell in row.cells
        for paragraph in cell.paragraphs
    )
    assert "参考答案：" not in question_text
    assert "参考要点：" not in question_text

    answer_view = build_export_view(snapshot, ExportKind.ANSWER, "2026-12-27")
    answer_data = render_docx(answer_view)
    validate_rendered_export(
        ExportKind.ANSWER, ExportFormat.DOCX, answer_data, answer_view
    )
    answer_doc = Document(io.BytesIO(answer_data))
    answer_paragraphs = [
        paragraph
        for table in answer_doc.tables
        for row in table.rows
        for cell in row.cells
        for paragraph in cell.paragraphs
    ]
    answer_text = "\n".join(paragraph.text for paragraph in answer_paragraphs)
    assert "参考要点：" in answer_text
    assert "参考答案：" in answer_text
    assert "参考代码：" in answer_text
    assert "1. break 结束整个循环" in answer_text
    assert "return sum(n for n in nums if n % 2 == 0)" in answer_text
    assert "答案：A" in answer_text
    assert any(
        any(run.font.name == "Consolas" for run in paragraph.runs)
        and "return sum" in paragraph.text
        for paragraph in answer_paragraphs
    )
