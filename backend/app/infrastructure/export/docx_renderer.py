"""Word（docx）渲染器：按同一导出视图逐块构建可编辑文档。"""

from __future__ import annotations

import io

from docx import Document
from docx.document import Document as DocumentObject
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.table import _Cell
from docx.text.paragraph import Paragraph

from app.domain.export import ExportView, ExportViewItem

_ACCENT_GRAY = RGBColor(0x66, 0x66, 0x66)


def _set_cell_borders_none(cell: _Cell) -> None:
    properties = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in ("top", "left", "bottom", "right"):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:val"), "none")
        borders.append(element)
    properties.append(borders)


def _set_row_cant_split(row: object) -> None:
    tr_pr = row._tr.get_or_add_trPr()  # type: ignore[attr-defined]
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)


def _set_paragraph_shading(paragraph: Paragraph, fill: str = "F4F4F4") -> None:
    properties = paragraph._p.get_or_add_pPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:fill"), fill)
    properties.append(shading)


def _set_paragraph_bottom_border(paragraph: Paragraph) -> None:
    properties = paragraph._p.get_or_add_pPr()
    border_element = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "999999")
    border_element.append(bottom)
    properties.append(border_element)


def _add_field(paragraph: Paragraph, instruction: str) -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction_element = OxmlElement("w:instrText")
    instruction_element.set(qn("xml:space"), "preserve")
    instruction_element.text = instruction
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instruction_element)
    run._r.append(end)


def _add_footer(document: DocumentObject, notice: str) -> None:
    footer = document.sections[0].footer
    paragraph = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    first = paragraph.add_run(f"{notice} · 第 ")
    first.font.size = Pt(8.5)
    first.font.color.rgb = _ACCENT_GRAY
    _add_field(paragraph, "PAGE")
    second = paragraph.add_run(" 页 / 共 ")
    second.font.size = Pt(8.5)
    second.font.color.rgb = _ACCENT_GRAY
    _add_field(paragraph, "NUMPAGES")
    third = paragraph.add_run(" 页")
    third.font.size = Pt(8.5)
    third.font.color.rgb = _ACCENT_GRAY


def _style_base(document: DocumentObject) -> None:
    style = document.styles["Normal"]
    style.font.name = "Microsoft YaHei"
    style.font.size = Pt(10.5)
    fonts = style.element.rPr.rFonts
    fonts.set(qn("w:eastAsia"), "微软雅黑")
    for section in document.sections:
        section.top_margin = Cm(2.0)
        section.bottom_margin = Cm(2.0)
        section.left_margin = Cm(2.2)
        section.right_margin = Cm(2.2)


def _add_code_paragraph(cell: _Cell, content: str) -> None:
    lines = content.split("\n")
    for index, line in enumerate(lines):
        paragraph = cell.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        paragraph.paragraph_format.line_spacing = 1.15
        _set_paragraph_shading(paragraph)
        run = paragraph.add_run(line if line else " ")
        run.font.name = "Consolas"
        run.font.size = Pt(9.5)
        if index == len(lines) - 1:
            paragraph.paragraph_format.space_after = Pt(4)


def _add_item(document: DocumentObject, view: ExportView, item: ExportViewItem) -> None:
    block = document.add_table(rows=1, cols=1)
    block.style = "Table Grid"
    _set_row_cant_split(block.rows[0])
    cell = block.rows[0].cells[0]
    _set_cell_borders_none(cell)

    heading = cell.paragraphs[0]
    heading.paragraph_format.space_after = Pt(2)
    heading.paragraph_format.keep_with_next = True
    title_run = heading.add_run(f"第 {item.index} 题")
    title_run.bold = True
    title_run.font.size = Pt(10.5)
    tags = f"  [{item.type_label} · {item.difficulty_label}]"
    if item.source_label:
        tags += f" · {item.source_label}"
    tag_run = heading.add_run(tags)
    tag_run.font.size = Pt(8.5)
    tag_run.font.color.rgb = _ACCENT_GRAY

    if item.is_code:
        _add_code_paragraph(cell, item.stem)
    else:
        stem = cell.add_paragraph()
        stem.paragraph_format.space_after = Pt(2)
        stem.paragraph_format.line_spacing = 1.4
        stem.add_run(item.stem)

    for option in item.options:
        option_paragraph = cell.add_paragraph()
        option_paragraph.paragraph_format.left_indent = Cm(0.8)
        option_paragraph.paragraph_format.space_after = Pt(0)
        option_paragraph.paragraph_format.line_spacing = 1.3
        option_paragraph.add_run(f"{option.key}. {option.text}")

    if view.meta.is_answer:
        if item.is_reference:
            points_label = cell.add_paragraph()
            points_label.paragraph_format.space_before = Pt(3)
            points_label.paragraph_format.space_after = Pt(0)
            points_run = points_label.add_run("参考要点：")
            points_run.bold = True
            points_run.font.size = Pt(10)
            for index, point in enumerate(item.reference_points, start=1):
                point_paragraph = cell.add_paragraph()
                point_paragraph.paragraph_format.left_indent = Cm(0.6)
                point_paragraph.paragraph_format.space_after = Pt(0)
                point_paragraph.add_run(f"{index}. {point}").font.size = Pt(10)
            answer_label_text = "参考代码：" if item.is_code_answer else "参考答案："
            if item.is_code_answer:
                code_label = cell.add_paragraph()
                code_label.paragraph_format.space_before = Pt(3)
                code_label.paragraph_format.space_after = Pt(0)
                code_run = code_label.add_run(answer_label_text)
                code_run.bold = True
                code_run.font.size = Pt(10)
                _add_code_paragraph(cell, item.reference_answer or "")
            else:
                answer = cell.add_paragraph()
                answer.paragraph_format.space_before = Pt(3)
                answer.paragraph_format.space_after = Pt(0)
                answer_label = answer.add_run(answer_label_text)
                answer_label.bold = True
                answer_label.font.size = Pt(10)
                answer.add_run(item.reference_answer or "").font.size = Pt(10)
        else:
            answer = cell.add_paragraph()
            answer.paragraph_format.space_before = Pt(3)
            answer.paragraph_format.space_after = Pt(0)
            answer_label = answer.add_run("答案：")
            answer_label.bold = True
            answer_label.font.size = Pt(10)
            answer.add_run(item.answer_text or "").font.size = Pt(10)

        analysis = cell.add_paragraph()
        analysis.paragraph_format.space_after = Pt(0)
        analysis_label = analysis.add_run("解析：")
        analysis_label.bold = True
        analysis_label.font.size = Pt(10)
        analysis.add_run(item.analysis or "").font.size = Pt(10)

        kp = cell.add_paragraph()
        kp.paragraph_format.space_after = Pt(2)
        kp_run = kp.add_run("考点：" + " / ".join(item.kp_codes))
        kp_run.font.size = Pt(8.5)
        kp_run.font.color.rgb = _ACCENT_GRAY
    else:
        space_count = 10 if item.is_code_answer else 6 if item.is_reference else 2
        for _ in range(space_count):
            space = cell.add_paragraph()
            space.paragraph_format.space_before = Pt(6)
            space.paragraph_format.space_after = Pt(0)
            space.add_run("　")
            _set_paragraph_bottom_border(space)


def render_docx(view: ExportView) -> bytes:
    document = Document()
    _style_base(document)
    _add_footer(document, view.meta.ai_notice)

    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_run = title.add_run(view.meta.title)
    title_run.font.size = Pt(16)
    title_run.bold = True

    subtitle = document.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle_text = (
        "答案卷（含答案与解析）" if view.meta.is_answer else "题目卷（请在作答区作答）"
    )
    subtitle_run = subtitle.add_run(
        f"{subtitle_text} · 共 {view.meta.item_count} 题"
    )
    subtitle_run.font.size = Pt(9.5)
    subtitle_run.font.color.rgb = RGBColor(0x55, 0x55, 0x55)

    header = document.add_table(rows=2, cols=3)
    header.style = "Table Grid"
    header.alignment = WD_TABLE_ALIGNMENT.CENTER
    first_row = header.rows[0].cells
    first_row[0].text = f"课程：{view.meta.subject_name}"
    first_row[1].text = "姓名：____________"
    first_row[2].text = f"日期：{view.meta.export_date}"
    second_row = header.rows[1].cells
    merged = second_row[0].merge(second_row[2])
    merged.text = (
        f"难度配比：{view.meta.difficulty_mix} · {view.meta.ai_notice}"
    )

    for item in view.items:
        _add_item(document, view, item)

    footer_note = document.add_paragraph()
    footer_note.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer_note.paragraph_format.space_before = Pt(12)
    note_run = footer_note.add_run(
        f"{view.meta.ai_notice} · 题目卷与答案卷题号严格对应"
    )
    note_run.font.size = Pt(8.5)
    note_run.font.color.rgb = _ACCENT_GRAY

    output = io.BytesIO()
    document.save(output)
    return output.getvalue()
