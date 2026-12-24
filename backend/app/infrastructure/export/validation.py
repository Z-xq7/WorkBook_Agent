"""导出文件产物校验。"""

from __future__ import annotations

import io
import re

import fitz
from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.domain.export import ExportFormat, ExportKind, ExportView


class ExportRenderFailed(RuntimeError):
    """渲染产物未通过安全或完整性校验。"""


def _docx_paragraphs(document: object) -> list[Paragraph]:
    paragraphs: list[Paragraph] = list(document.paragraphs)  # type: ignore[attr-defined]
    tables: list[Table] = list(document.tables)  # type: ignore[attr-defined]

    def collect(table: Table) -> None:
        for row in table.rows:
            for cell in row.cells:
                paragraphs.extend(cell.paragraphs)
                for nested in cell.tables:
                    collect(nested)

    for table in tables:
        collect(table)
    return paragraphs


def _docx_text(document: object) -> str:
    parts = [paragraph.text for paragraph in _docx_paragraphs(document)]
    section = document.sections[0]  # type: ignore[attr-defined]
    footer = section.footer
    parts.extend(paragraph.text for paragraph in footer.paragraphs)
    return "\n".join(parts)


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _validate_markers(text: str, view: ExportView) -> None:
    compact = _compact(text)
    if _compact(view.meta.title) not in compact:
        raise ExportRenderFailed("导出文件缺少标题")
    if _compact(view.meta.ai_notice) not in compact:
        raise ExportRenderFailed("导出文件缺少 AI 提示")
    for item in view.items:
        if f"第{item.index}题" not in compact:
            raise ExportRenderFailed("导出文件题号不完整")
    if view.meta.kind is ExportKind.QUESTION:
        for forbidden in ("答案：", "解析：", "考点："):
            if forbidden in compact:
                raise ExportRenderFailed("题目卷不得包含答案信息")
        return
    for label in ("答案：", "解析：", "考点："):
        if compact.count(label) < len(view.items):
            raise ExportRenderFailed("答案卷信息不完整")


def _validate_docx(data: bytes, view: ExportView) -> None:
    try:
        document = Document(io.BytesIO(data))
    except Exception as error:
        raise ExportRenderFailed("Word 文件无法打开") from error
    text = _docx_text(document)
    _validate_markers(text, view)

    item_count = len(view.items)
    cant_split_count = 0
    for table in document.tables:
        for row in table.rows:
            tr_pr = row._tr.trPr
            if tr_pr is not None and tr_pr.find(qn("w:cantSplit")) is not None:
                cant_split_count += 1
    if cant_split_count < item_count:
        raise ExportRenderFailed("Word 题目块未设置防截断")

    code_items = [item for item in view.items if item.is_code]
    if code_items:
        code_paragraphs = [
            paragraph
            for paragraph in _docx_paragraphs(document)
            if any(run.font.name == "Consolas" for run in paragraph.runs)
        ]
        if len(code_paragraphs) < len(code_items):
            raise ExportRenderFailed("Word 代码题未使用等宽字体")

    footer_xml = document.sections[0].footer.paragraphs[0]._p.xml
    if "PAGE" not in footer_xml or "NUMPAGES" not in footer_xml:
        raise ExportRenderFailed("Word 页脚缺少页码域")


def _validate_pdf(data: bytes, view: ExportView) -> None:
    try:
        document = fitz.open(stream=data, filetype="pdf")
    except Exception as error:
        raise ExportRenderFailed("PDF 文件无法打开") from error
    try:
        if document.page_count < 1:
            raise ExportRenderFailed("PDF 文件没有页面")
        text = "\n".join(page.get_text() for page in document)
    finally:
        document.close()
    _validate_markers(text, view)


def validate_rendered_export(
    kind: ExportKind,
    fmt: ExportFormat,
    data: bytes,
    view: ExportView,
) -> None:
    if view.meta.kind is not kind:
        raise ExportRenderFailed("导出视图类型不一致")
    if not data:
        raise ExportRenderFailed("导出文件为空")
    if fmt is ExportFormat.DOCX and kind in (ExportKind.QUESTION, ExportKind.ANSWER):
        _validate_docx(data, view)
        return
    if fmt is ExportFormat.PDF and kind in (ExportKind.QUESTION, ExportKind.ANSWER):
        _validate_pdf(data, view)
        return
    raise ExportRenderFailed("不支持的导出格式")
