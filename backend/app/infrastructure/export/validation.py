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


_MD_ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|>~])")


def _markdown_plain_text(text: str) -> str:
    plain = text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    return _MD_ESCAPE.sub(r"\1", plain)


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
        for forbidden in ("答案：", "解析：", "考点：", "参考要点：", "参考代码："):
            if forbidden in compact:
                raise ExportRenderFailed("题目卷不得包含答案信息")
        return
    item_count = len(view.items)
    reference_items = [item for item in view.items if item.is_reference]
    reference_count = len(reference_items)
    short_reference_count = sum(
        1 for item in reference_items if not item.is_code_answer
    )
    code_reference_count = reference_count - short_reference_count
    objective_count = item_count - reference_count
    markers = (
        ("解析：", item_count),
        ("考点：", item_count),
        ("参考要点：", reference_count),
        ("参考答案：", short_reference_count),
        ("参考代码：", code_reference_count),
    )
    for label, required in markers:
        if required and compact.count(label) < required:
            raise ExportRenderFailed("答案卷信息不完整")
    if objective_count:
        # “参考答案：” contains “答案：” as a substring, so subtract it.
        objective_markers = compact.count("答案：") - compact.count("参考答案：")
        if objective_markers < objective_count:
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


def _validate_markdown(data: bytes, view: ExportView) -> None:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ExportRenderFailed("Markdown 文件编码无效") from error
    if not text.strip():
        raise ExportRenderFailed("导出文件为空")
    _validate_markers(_markdown_plain_text(text), view)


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
    if fmt is ExportFormat.DOCX:
        _validate_docx(data, view)
        return
    if fmt is ExportFormat.PDF:
        _validate_pdf(data, view)
        return
    if fmt is ExportFormat.MARKDOWN:
        _validate_markdown(data, view)
        return
    raise ExportRenderFailed("不支持的导出格式")
